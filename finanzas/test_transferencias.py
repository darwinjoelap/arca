from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings

from core.models import RegistroAuditoria, Usuario
from organizaciones.models import Ejercicio
from organizaciones.services import crear_organizacion
from regiones.models import AccesoRegional, Region, TipoRegional
from reportes.services import libro_cuenta
from .models import Caja, Cuenta, EventoTransferencia, Movimiento, Transferencia
from .services import saldo_cuenta
from .transferencias import enviar, resolver

ENERO = date(2025, 1, 31)
FEBRERO = date(2025, 2, 1)
RUTA = "/libro/transferencias/"


class Datos:
    def setUp(self):
        self.r = Region.objects.create(nombre="Centro")
        self.a, self.b, self.c = [self.crear(n, r) for n, r in [
            ("Uno", self.r), ("Dos", self.r), ("Tres", Region.objects.create(nombre="Otra"))]]
        self.origen, self.destino, self.ajena = [Cuenta.objects.get(organizacion=m.organizacion)
                                                for m in [self.a, self.b, self.c]]
        self.uid = uuid4()
        self.datos = dict(cuenta=self.origen.pk, destino=self.b.organizacion_id, moneda="USD",
                          fecha=ENERO, uuid_cliente=self.uid, monto=Decimal("25"), referencia="Orden")
        self.jefe = Usuario.objects.create_user("regional")
        AccesoRegional.objects.create(region=self.r, usuario=self.jefe, responsable=True)
        self.client.force_login(self.jefe)

    def crear(self, nombre, region):
        org, m, _ = crear_organizacion(nombre=nombre, usuario_director=nombre, clave="prueba", region=region)
        m.user.debe_cambiar_clave = False
        m.user.save()
        caja = Caja.objects.create(organizacion=org, nombre="Principal")
        Cuenta.objects.create(organizacion=org, caja=caja, nombre="Banco", moneda="USD", saldo_inicial=100)
        Ejercicio.objects.create(organizacion=org, nombre="2025", fecha_inicio=date(2025, 1, 1),
                                 fecha_fin=date(2025, 12, 31))
        return m

    def informe(self, informe="transferencias", formato="", **kwargs):
        return self.client.get("/regional/analisis/" + formato, {"region": self.r.pk, "informe": informe,
            "desde": "2025-01-01", "hasta": "2025-01-31", **kwargs}, HTTP_HOST="arcadeo.app")

    def recibir(self):
        resolver(self.b, self.uid, "recibida", FEBRERO, self.destino.pk)


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class TransferenciasTests(Datos, TestCase):
    def test_asientos_y_libro(self):
        enviar(self.a, **self.datos)
        self.assertEqual(saldo_cuenta(self.origen), 75)
        self.assertEqual(saldo_cuenta(self.destino), 100)
        self.recibir()
        self.assertEqual(saldo_cuenta(self.destino, ENERO), 100)
        self.assertEqual(saldo_cuenta(self.destino), 125)
        self.assertEqual(libro_cuenta(self.origen, FEBRERO, FEBRERO).filas[0].celdas[-1], 75)
        self.assertEqual(libro_cuenta(self.destino, FEBRERO, FEBRERO).filas[-1].celdas[-1], 125)
        self.assertEqual(RegistroAuditoria.objects.filter(modelo="Transferencia").count(), 2)
        self.assertFalse(Movimiento.objects.exists())

    def test_cortes_y_consolidacion(self):
        enviar(self.a, **self.datos)
        self.assertEqual(self.informe("resumen").context["rep"].filas[-1].celdas[1:], [0, 0, 0, 175])
        self.recibir()
        self.assertEqual(self.informe().context["rep"].filas[-1].celdas[3:], [0, 25, 0, 0, 25])
        feb = self.informe(desde=FEBRERO, hasta=FEBRERO)
        self.assertEqual(feb.context["rep"].filas[-1].celdas[3:], [25, 0, 25, 0, 0])
        self.assertEqual(self.informe("resumen").context["rep"].filas[-1].celdas[1:], [0, 0, 0, 200])
        panel = self.client.get("/regional/", {"region": self.r.pk}, HTTP_HOST="arcadeo.app")
        self.assertEqual(panel.context["saldo"], 200)

    def test_flujos_congelados_separados_de_transferencias_y_saldos(self):
        from cambio.models import TasaCambio
        from .services import registrar_movimiento

        TasaCambio.objects.create(fecha=ENERO, valor=40, fuente="bcv")
        TasaCambio.objects.create(fecha=FEBRERO, valor=50, fuente="bcv")
        for actor, cuenta, tipo, monto in [(self.a, self.origen, "ingreso", 11), (self.b, self.destino, "egreso", 3)]:
            registrar_movimiento(Movimiento(organizacion=actor.organizacion, fecha=ENERO, cuenta=cuenta,
                                           tipo=tipo, monto=Decimal(monto), descripcion="Prueba"), membresia=actor)
        enviar(self.a, **self.datos)
        self.assertEqual(self.informe("resumen").context["rep"].filas[-1].celdas[1:], [11, 3, 8, 183])
        self.assertEqual(self.informe("resumen", moneda="VES").context["rep"].filas[-1].celdas[1:], [440, 120, 320, None])
        self.recibir()
        self.assertEqual(self.informe("resumen", hasta=FEBRERO).context["rep"].filas[-1].celdas[1:], [11, 3, 8, 208])
        self.assertEqual(self.informe("resumen", desde=FEBRERO, hasta=FEBRERO).context["rep"].filas[-1].celdas[1:],
                         [0, 0, 0, 208])

    def test_alerta_solo_para_la_casa_que_debe_resolver(self):
        enviar(self.a, **self.datos)
        a, b = self.a.organizacion_id, self.b.organizacion_id
        self.assertNotContains(self.informe("alertas", casa=a), "Recepción pendiente")
        self.assertContains(self.informe("alertas", casa=b), "Recepción pendiente")
        resolver(self.b, self.uid, "rechazada", ENERO, motivo="Error")
        self.assertNotContains(self.informe("alertas", casa=b), "Devolución pendiente")
        self.assertContains(self.informe("alertas", casa=a), "Devolución pendiente")

    def test_subconjuntos(self):
        enviar(self.a, **self.datos)
        self.recibir()
        a = self.informe(casa=self.a.organizacion_id, hasta=FEBRERO)
        self.assertContains(a, "Salida externa")
        self.assertEqual(a.context["rep"].filas[-1].celdas[3:], [0, 25, 0, 0, 0])
        b = self.informe(casa=self.b.organizacion_id, hasta=FEBRERO)
        self.assertContains(b, "Entrada externa")
        self.assertEqual(b.context["rep"].filas[-1].celdas[3:], [0, 0, 25, 0, 0])

    def test_rechazo_y_devolucion(self):
        enviar(self.a, **self.datos)
        self.assertContains(self.informe("alertas"), "Recepción pendiente")
        resolver(self.b, self.uid, "rechazada", ENERO, motivo="Error")
        self.assertContains(self.informe("alertas"), "Devolución pendiente")
        self.assertEqual(saldo_cuenta(self.origen), 75)
        with self.assertRaises(ValidationError):
            self.recibir()
        resolver(self.a, self.uid, "devuelta", FEBRERO, motivo="Comprobante")
        self.assertEqual(saldo_cuenta(self.origen), 100)
        self.assertEqual(self.informe(hasta=FEBRERO).context["rep"].filas[-1].celdas[3:], [0, 25, 0, 25, 0])

    def test_idempotencia(self):
        t = enviar(self.a, **self.datos)
        self.assertEqual(t, enviar(self.a, **self.datos))
        with self.assertRaises(ValidationError):
            enviar(self.a, **{**self.datos, "monto": 26})
        self.recibir()
        with self.assertRaises(ValidationError):
            self.recibir()
        self.assertEqual(EventoTransferencia.objects.count(), 2)

    def test_aislamiento_y_moneda(self):
        with self.assertRaises(PermissionDenied):
            enviar(self.a, **{**self.datos, "destino": self.c.organizacion_id})
        with self.assertRaises(ValidationError):
            enviar(self.a, **{**self.datos, "cuenta": self.destino.pk})
        enviar(self.a, **self.datos)
        with self.assertRaises(PermissionDenied):
            resolver(self.a, self.uid, "recibida", FEBRERO, self.origen.pk)
        self.destino.moneda = "VES"
        self.destino.save()
        with self.assertRaises(ValidationError):
            self.recibir()
        self.b.activa = False
        self.b.save()
        with self.assertRaises(PermissionDenied):
            self.recibir()

    def test_ves_e_inmutabilidad(self):
        for c in (self.origen, self.destino):
            c.moneda = "VES"
            c.save()
        t = enviar(self.a, **{**self.datos, "moneda": "VES"})
        self.assertEqual(self.informe(moneda="VES").context["rep"].filas[-1].celdas[-1], 25)
        self.assertTrue(self.informe(moneda="USD").context["rep"].vacio)
        self.recibir()
        self.origen.moneda = "USD"
        with self.assertRaises(ValidationError):
            self.origen.save()
        with self.assertRaises(ValidationError):
            t.save()
        with self.assertRaises(ValidationError):
            t.eventos.first().delete()

    def test_fechas_y_rechazo_sin_motivo(self):
        enviar(self.a, **self.datos)
        with self.assertRaises(ValidationError):
            resolver(self.b, self.uid, "rechazada", ENERO)
        with self.assertRaises(ValidationError):
            resolver(self.b, self.uid, "recibida", date(2025, 1, 1), self.destino.pk)
        self.assertEqual(saldo_cuenta(self.origen), 75)
        self.assertEqual(saldo_cuenta(self.destino), 100)

    def test_recibir_en_destino_despues_del_cierre_del_origen(self):
        enviar(self.a, **self.datos)
        Ejercicio.objects.filter(organizacion=self.a.organizacion).update(cerrado=True)
        previo = self.informe().context["rep"].filas[-1].celdas
        self.recibir()
        self.assertEqual(self.informe().context["rep"].filas[-1].celdas, previo)
        self.assertEqual(saldo_cuenta(self.origen, ENERO), 75)
        self.assertEqual(saldo_cuenta(self.destino, FEBRERO), 125)
        self.assertEqual(EventoTransferencia.objects.count(), 2)

    def test_cierre(self):
        enviar(self.a, **self.datos)
        Ejercicio.objects.filter(organizacion=self.b.organizacion).update(cerrado=True)
        with self.assertRaises(ValidationError):
            self.recibir()
        self.assertEqual(EventoTransferencia.objects.count(), 1)

    def test_historial_inactivo(self):
        enviar(self.a, **self.datos)
        self.a.organizacion.activa = False
        self.a.organizacion.save()
        self.assertNotContains(self.informe(), "Uno (inactiva)")
        self.assertContains(self.informe(estado="todas"), "Uno (inactiva)")
        self.assertEqual(self.informe(estado="inactiva", formato="pdf/").content[:4], b"%PDF")
        self.assertEqual(self.informe(estado="todas", formato="excel/").content[:2], b"PK")
        self.assertEqual(self.client.get(f"/regional/casas/{self.a.organizacion_id}/resumen/",
                                         HTTP_HOST="arcadeo.app").status_code, 403)

    def test_delegacion_historica(self):
        self.a.organizacion.activa = False
        self.a.organizacion.save()
        u = Usuario.objects.create_user("consulta")
        tipo = TipoRegional.objects.create(region=self.r, nombre="Informes",
            permisos=["observar", "estadisticas", "comparar", "finanzas", "reportes", "pdf"])
        acceso = AccesoRegional.objects.create(usuario=u, region=self.r, tipo=tipo)
        self.client.force_login(u)
        self.assertEqual(self.informe(estado="inactiva").status_code, 403)
        self.assertEqual(self.informe(estado="inactiva", formato="pdf/").status_code, 403)
        tipo.permisos.append("transferencias")
        tipo.save(update_fields=["permisos"])
        self.assertContains(self.informe(estado="inactiva"), "Uno (inactiva)")
        self.assertEqual(self.informe(estado="todas", formato="excel/").status_code, 403)
        acceso.activo = False
        acceso.save()
        self.assertEqual(self.informe(estado="todas", formato="pdf/").status_code, 403)

    def test_bandeja_y_reversion(self):
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(RUTA), "Registrar envío")
        self.client.post(RUTA, dict(accion="enviar", identificador=self.uid, fecha=ENERO, cuenta=self.origen.pk,
                                    destino=self.b.organizacion_id, monto="25", motivo="Orden"))
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get(RUTA), "Confirmar recepción")
        self.client.post(RUTA, dict(accion="recibida", identificador=self.uid, fecha=FEBRERO, cuenta=self.destino.pk))
        self.client.post(RUTA, dict(accion="revertir", identificador=self.uid, fecha=FEBRERO, motivo="Corrección"))
        inversa = Transferencia.objects.get(revierte__uuid_cliente=self.uid)
        resolver(self.a, inversa.uuid_cliente, "recibida", FEBRERO, self.origen.pk)
        self.assertEqual([saldo_cuenta(c) for c in (self.origen, self.destino)], [100, 100])


class CarreraTests(Datos, TransactionTestCase):
    def test_dos_confirmaciones(self):
        enviar(self.a, **self.datos)
        barrera = Barrier(2)

        def intentar(_):
            try:
                barrera.wait(timeout=10)
                self.recibir()
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(intentar, range(2))), 1)
        self.assertEqual(saldo_cuenta(self.destino), 125)
