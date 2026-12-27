"""Regresiones para el límite entre ejercicios económicos."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal as D
from threading import Barrier
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from cambio.models import TasaCambio
from core.models import RegistroAuditoria, Usuario
from organizaciones.models import Ejercicio, Membresia, TipoMiembro
from presupuestos.models import PartidaPresupuestaria, Presupuesto
from regiones.models import AccesoRegional, Region
from reportes import services as informes

from . import ajustes, services
from .models import AjusteCierre, Anticipo, Arqueo, Cuenta, Movimiento, Traslado
from .tests import CLAVE, LibroMixin


class DatosCierre(LibroMixin):
    def setUp(self):
        super().setUp()
        ayer = date(self.hoy.year - 1, 12, 31)
        self.anterior = Ejercicio.objects.create(organizacion=self.org, nombre="Anterior",
            fecha_inicio=ayer.replace(month=1, day=1), fecha_fin=ayer)
        self.tasa_previa = TasaCambio.objects.create(fecha=ayer, valor=D("80"), fuente="bcv")
        self.ingreso = self.mov("ingreso", monto="200", fecha=ayer)
        self.anticipo = services.entregar_anticipo(
            organizacion=self.org, cuenta=self.usd, monto=D("100"), fecha=ayer, motivo="Compra",
            miembro=None, tercero="Prueba", membresia=self.director)
        self.entrega = self.anticipo.entrega
        self.ayer = ayer

    def cerrar(self):
        self.anterior.cerrado = True
        self.anterior.save(update_fields=["cerrado"])


class CierreTests(DatosCierre, TestCase):
    def test_no_reescribir_asiento_ni_ejercicio_por_consultas_masivas(self):
        self.cerrar()
        qs = Movimiento.objects.filter(pk=self.ingreso.pk)
        periodo = Ejercicio.objects.filter(pk=self.anterior.pk)
        for cambio in [lambda: qs.update(monto=1), lambda: qs.update(concepto=None),
                       lambda: qs.update(ejercicio=self.ejercicio, fecha=self.hoy), qs.delete,
                       lambda: periodo.update(cerrado=False), lambda: periodo.update(nombre="Otro"),
                       lambda: Cuenta.objects.filter(pk=self.usd.pk).update(saldo_inicial=999),
                       lambda: Cuenta.objects.filter(pk=self.usd.pk).update(moneda="VES"),
                       lambda: Anticipo.objects.filter(pk=self.anticipo.pk).update(estado="rendido"),
                       lambda: self.anticipo.gastos.add(self.ingreso)]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                cambio()
        self.assertEqual(services.saldo_cuenta(self.usd, self.ayer), 150)

    def test_estado_y_equivalentes_congelados_incluso_si_se_corrige_la_tasa(self):
        self.org.requiere_aprobacion_egresos = True
        self.org.save()
        pendiente = self.mov(membresia=self.comprador, fecha=self.ayer)
        self.cerrar()
        self.tasa_previa.valor = D("81")
        self.tasa_previa.save()
        self.entrar("dir_a")
        self.client.post(reverse("finanzas:movimiento_aprobar", args=[pendiente.pk]))
        self.client.post(reverse("finanzas:movimiento_anular", args=[self.ingreso.pk]), {"motivo": "Prueba"})
        pendiente.refresh_from_db()
        self.ingreso.refresh_from_db()
        self.assertEqual((pendiente.estado, pendiente.tasa_aplicada, pendiente.monto_ves), ("registrado", 80, 800))
        self.assertEqual(self.ingreso.estado, "confirmado")
        with self.assertRaises(ValidationError):
            self.ingreso.transicionar("anulado", self.director.user, "Prueba")

    def test_no_cambiar_saldo_acumulado_desde_otro_ejercicio_anterior_abierto(self):
        self.ejercicio.cerrado = True
        self.ejercicio.activo = False
        self.ejercicio.save()
        with self.assertRaises(ValidationError):
            self.mov(fecha=self.ayer)
        with self.assertRaises(ValidationError):
            self.ingreso.transicionar("anulado", self.director.user, "Corrección")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movimiento.objects.filter(pk=self.ingreso.pk).update(monto=1)
        self.assertEqual(services.saldo_cuenta(self.usd, self.ejercicio.fecha_fin), 150)

    def test_no_anula_entrega_al_rendir_ni_al_cancelar(self):
        self.cerrar()
        with self.assertRaises(ValidationError):
            services.rendir_anticipo(self.anticipo, fecha=self.hoy, lineas=[(self.c_egreso, "", D("80"))],
                                     membresia=self.director)
        with self.assertRaises(ValidationError):
            services.anular_anticipo(self.anticipo, usuario=self.director.user, motivo="Prueba")
        self.assertEqual(Movimiento.objects.count(), 2)
        self.assertEqual(services.saldo_cuenta(self.usd), 150)

    def test_arqueo_traslado_presupuesto_y_partidas(self):
        arqueo = services.registrar_arqueo(organizacion=self.org, cuenta=self.usd, contado=D("149"),
                                          fecha=self.ayer, nota="", usuario=self.director.user)
        traslado, _ = services.registrar_traslado(Traslado(
            organizacion=self.org, cuenta_origen=self.usd, cuenta_destino=self.ves,
            fecha=self.ayer, monto_origen=D("1")), usuario=self.director.user)
        p = Presupuesto.objects.create(organizacion=self.org, caja=self.caja, ejercicio=self.anterior)
        partida = PartidaPresupuestaria.objects.create(organizacion=self.org, presupuesto=p,
                                                       concepto=self.c_egreso, monto_mensual=100)
        self.cerrar()
        with self.assertRaises(ValidationError):
            services.ajustar_arqueo(arqueo, membresia=self.director)
        with self.assertRaises(ValidationError):
            traslado.anular(self.director.user, "Cambiar")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PartidaPresupuestaria.objects.filter(pk=partida.pk).update(monto_mensual=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Presupuesto.objects.filter(pk=p.pk).update(estado="aprobado")
        self.assertFalse(Arqueo.objects.filter(ajuste__isnull=False).exists())


class Flujo(DatosCierre):
    def setUp(self):
        super().setUp()
        self.gasto_ves = self.mov(monto="400", fecha=self.ayer, cuenta=self.ves)
        self.cerrar()
        self.r = Region.objects.create(nombre="Venezuela")
        self.org.region = self.r
        self.org.save(update_fields=["region"])
        self.aux = Usuario.objects.create_user("auxiliar", password=CLAVE, organizacion_cuenta=self.org)
        self.segundo = Membresia.objects.create(organizacion=self.org, user=self.aux,
            es_administrador=True, tipo=TipoMiembro.objects.get(organizacion=self.org, compartido__codigo="secretario"))
        self.client.force_login(self.director.user)
        self.revision = Client()
        self.revision.force_login(self.aux)

    def url(self, m):
        return reverse("finanzas:ajustes_cierre", args=[m.pk])

    def datos(self, clase, monto, **extra):
        return dict(fecha=self.hoy.isoformat(), uuid_cliente=str(uuid4()), comprobante=str(uuid4()),
                    clase=clase, monto=str(monto), motivo="Revisión de comprobante", clave_actual=CLAVE, **extra)

    def solicitar(self, clase, monto, m=None, **extra):
        datos = self.datos(clase, monto, **extra)
        r = self.client.post(self.url(m or self.entrega), datos)
        self.assertEqual(r.status_code, 302)
        return AjusteCierre.objects.get(uuid_cliente=datos["uuid_cliente"])

    def resolver(self, a, cliente=None, accion="aprobar"):
        return (cliente or self.revision).post(self.url(a.original), {
            "accion": accion, "confirmar": "on", "observacion": "Comprobado", "solicitud": a.pk, "clave_actual": CLAVE})

    def aprobar(self, a):
        r = self.resolver(a)
        self.assertEqual(r.status_code, 302)
        a.refresh_from_db()
        self.assertEqual(a.estado, "aprobado")
        return a


@override_settings(ALLOWED_HOSTS=["testserver", ".arcadeo.app"])
class ParcialAlCerrarTests(Flujo, TestCase):
    def cerrar(self):
        services.rendir_anticipo(self.anticipo, fecha=self.ayer, lineas=[(self.c_egreso, "", D(30))],
                                 membresia=self.director)
        super().cerrar()

    def test_ajustes_respetan_la_parte_ya_justificada(self):
        antes = informes.estado_ingresos_egresos(self.org, self.ayer, self.ayer, None, "USD")
        self.assertEqual(ajustes.pendientes(organizacion=self.org).get().pendiente_actual, 70)
        self.aprobar(self.solicitar("justificar", 50, concepto=self.c_egreso.pk))
        self.assertEqual(ajustes.pendientes(organizacion=self.org).get().pendiente_actual, 20)
        r = self.client.post(self.url(self.entrega), self.datos("reintegrar", 21))
        self.assertContains(r, "autorización específica")
        reintegro = self.aprobar(self.solicitar("reintegrar", 20))
        self.assertEqual(reintegro.diferencia_cambio, 400)
        self.assertEqual(services.saldo_cuenta(self.usd), 170)
        self.assertEqual(services.saldo_cuenta(self.usd, self.ayer), 150)
        self.assertEqual(antes, informes.estado_ingresos_egresos(self.org, self.ayer, self.ayer, None, "USD"))
        self.assertFalse(ajustes.pendientes(organizacion=self.org).exists())


@override_settings(ALLOWED_HOSTS=["testserver", ".arcadeo.app"])
class AjustesTests(Flujo, TestCase):
    def test_parciales_y_reintegro_real_con_cambio(self):
        cuenta = self.usd
        antes = informes.estado_ingresos_egresos(self.org, self.ayer, self.ayer, None, "VES")
        self.assertEqual(services.saldo_cuenta(cuenta), 150)
        for monto, pendiente in [(30, 70), (50, 20)]:
            a = self.aprobar(self.solicitar("justificar", monto, concepto=self.c_egreso.pk))
            self.assertEqual((a.neto, a.tasa_aplicada, a.monto_ves), (0, 80, monto * 80))
            self.assertEqual(ajustes.pendientes(organizacion=self.org).get().pendiente_actual, pendiente)
            self.assertEqual(services.saldo_cuenta(cuenta), 150)
        retiro = self.solicitar("reintegrar", 20)
        self.assertEqual(services.saldo_cuenta(cuenta), 150)
        self.assertContains(self.client.get(reverse("finanzas:anticipo_detalle", args=[self.anticipo.pk])),
                            "Pendiente actual")
        self.aprobar(retiro)
        self.assertEqual((retiro.neto, retiro.monto_ves, retiro.diferencia_cambio), (20, 2000, 400))
        self.assertFalse(ajustes.pendientes(organizacion=self.org).exists())
        self.assertEqual(ajustes.pendientes(organizacion=self.org).count(), 0)
        self.assertEqual(ajustes.situacion(Anticipo.objects.all(), self.ayer).get().pendiente_actual, 100)
        self.anticipo.refresh_from_db()
        self.assertEqual(self.anticipo.estado, "pendiente")
        self.assertEqual(self.anticipo.entrega.estado, "confirmado")
        self.assertEqual(services.saldo_cuenta(cuenta, self.ayer), 150)
        self.assertEqual(services.saldo_cuenta(cuenta), 170)
        arqueo = services.registrar_arqueo(organizacion=self.org, cuenta=cuenta, contado=D("170"),
                                          fecha=self.hoy, nota="", usuario=self.director.user)
        self.assertTrue(arqueo.cuadra)
        self.assertEqual(informes.libro_cuenta(cuenta, self.hoy, self.hoy).filas[-1].celdas[-1], 170)
        manana = self.hoy + timedelta(days=1)
        self.assertEqual(informes.libro_cuenta(cuenta, manana, manana).filas[0].celdas[-1], 170)
        self.assertEqual(antes, informes.estado_ingresos_egresos(self.org, self.ayer, self.ayer, None, "VES"))
        self.assertEqual(informes.flujo_mensual(self.org, self.ejercicio, None, "USD").filas[-1].celdas[1:4],
                         [0, 0, 0])
        self.assertFalse(Movimiento.objects.filter(ejercicio=self.ejercicio).exists())
        self.assertEqual(RegistroAuditoria.objects.filter(modelo="AjusteCierre").count(), 6)

    def test_reclasificacion_presupuesto_y_compensacion(self):
        destino = self.c_ingreso.__class__.objects.create(organizacion=self.org, tipo="ingreso", nombre="Otro")
        p = Presupuesto.objects.create(organizacion=self.org, ejercicio=self.ejercicio, caja=self.caja,
                                       estado="aprobado")
        PartidaPresupuestaria.objects.create(organizacion=self.org, presupuesto=p, concepto=destino, monto_mensual=10)
        mes = self.hoy.replace(day=1)
        antes = informes.presupuesto_vs_real(p, mes).filas
        a = self.aprobar(self.solicitar("reclasificar", 200, self.ingreso, concepto=destino.pk))
        self.assertEqual((a.neto, a.monto_ves), (0, 16000))
        self.assertEqual(services.saldo_cuenta(self.usd), 150)
        self.assertEqual(informes.presupuesto_vs_real(p, mes).filas, antes)
        self.ingreso.refresh_from_db()
        self.assertEqual(self.ingreso.concepto, self.c_ingreso)

    def test_compensar_asiento_erroneo_sin_anular_el_original(self):
        a = self.aprobar(self.solicitar("anular", 200, self.ingreso))
        self.assertEqual((a.neto, a.monto_usd, a.monto_ves), (-200, 200, 16000))
        self.assertEqual(services.saldo_cuenta(self.usd, self.ayer), 150)
        self.assertEqual(services.saldo_cuenta(self.usd), -50)
        self.assertEqual(self.ingreso.estado, "confirmado")
        self.assertEqual(self.resolver(a).status_code, 200)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AjusteCierre.objects.filter(pk=a.pk).update(neto=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AjusteCierre.objects.filter(pk=a.pk).delete()

    def test_correcciones_de_importe_en_ambas_monedas(self):
        ingreso = self.aprobar(self.solicitar("reducir", 20, self.ingreso))
        gasto = self.aprobar(self.solicitar("aumentar", 80, self.gasto_ves))
        self.assertEqual((ingreso.neto, ingreso.monto_ves, ingreso.tasa_aplicada), (-20, 1600, 80))
        self.assertEqual((gasto.neto, gasto.monto_usd, gasto.tasa_aplicada), (-80, 1, 80))
        self.assertEqual(services.saldo_cuenta(self.usd), 130)
        self.assertEqual(services.saldo_cuenta(self.ves, self.ayer), -400)
        self.assertEqual(services.saldo_cuenta(self.ves), -480)
        self.client.post(self.url(self.gasto_ves), self.datos("anular", 400))
        self.assertEqual(AjusteCierre.objects.count(), 2)
        self.ejercicio.cerrado = True
        self.ejercicio.activo = False
        self.ejercicio.save()
        self.assertEqual(services.saldo_cuenta(self.ves, self.hoy), -480)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AjusteCierre.objects.filter(pk=gasto.pk).update(fecha=self.ayer)

    def test_suspender_secretario_no_vacia_su_cargo(self):
        self.segundo.activa = False
        self.segundo.save(update_fields=["activa"])
        solicitud = self.solicitar("reintegrar", 20)
        self.assertEqual(self.resolver(solicitud, self.client).status_code, 403)
        self.assertEqual(ajustes.pendientes(organizacion=self.org).get().pendiente_actual, 100)
        self.assertEqual(services.saldo_cuenta(self.usd), 150)
        self.assertEqual(AjusteCierre.objects.get().estado, "pendiente")

    def test_idempotencia_y_rechazo_de_excesos(self):
        datos = self.datos("reintegrar", 40)
        for _ in range(2):
            self.assertEqual(self.client.post(self.url(self.entrega), datos).status_code, 302)
        for cambios in [{"monto": "22"}, {"uuid_cliente": str(uuid4())}]:
            self.assertEqual(self.client.post(self.url(self.entrega), {**datos, **cambios}).status_code, 200)
        self.aprobar(AjusteCierre.objects.get())
        r = self.client.post(self.url(self.entrega), self.datos("reintegrar", 61))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(AjusteCierre.objects.count(), 1)
        self.assertEqual(services.saldo_cuenta(self.usd), 190)

    def test_aislamiento_reautenticacion_y_revocacion(self):
        url = self.url(self.ingreso)
        for m in (self.residente, self.tesorero, self.director_b):
            c = Client()
            c.force_login(m.user)
            self.assertIn(c.get(url).status_code, (403, 404))
        self.client.post(url, {**self.datos("reducir", 8), "clave_actual": "incorrecta"})
        self.client.post(url, self.datos("reclasificar", 8, concepto=self.concepto_b.pk))
        self.assertFalse(AjusteCierre.objects.exists())
        a = self.solicitar("reducir", 8, self.ingreso)
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        self.segundo.activa = False
        self.segundo.save(update_fields=["activa"])
        self.assertNotEqual(self.resolver(a).status_code, 200)
        self.assertFalse(ajustes.aprobados().exists())

    def test_fecha_cerrada_mientras_se_espera_revision_y_rechazo_documental(self):
        a = self.solicitar("reintegrar", 20)
        self.ejercicio.cerrado = True
        self.ejercicio.activo = False
        self.ejercicio.save()
        self.assertEqual(self.resolver(a).status_code, 200)
        self.assertEqual(self.resolver(a, accion="rechazar").status_code, 302)
        a.refresh_from_db()
        self.assertEqual((a.estado, a.neto), ("rechazado", 0))
        self.assertEqual(services.saldo_cuenta(self.usd), 150)

    @override_settings(APROBAR_AJUSTES_CIERRE=False)
    def test_sin_politica_habilitada_no_se_aplica(self):
        self.assertEqual(self.resolver(self.solicitar("reintegrar", 20)).status_code, 200)
        self.assertFalse(ajustes.aprobados().exists())

    def test_estado_regional_exportaciones_y_permisos(self):
        from io import BytesIO
        from openpyxl import load_workbook

        self.aprobar(self.solicitar("reintegrar", 20))
        titular = Usuario.objects.create_user("titular")
        AccesoRegional.objects.create(region=self.r, usuario=titular, responsable=True)
        c = Client()
        c.force_login(titular)
        host = {"HTTP_HOST": "arcadeo.app"}
        datos = dict(region=self.r.pk, desde=self.hoy, hasta=self.hoy, moneda="USD", informe="resumen")
        r = c.get("/regional/analisis/", datos, **host)
        self.assertEqual(r.context["rep"].filas[-1].celdas[1:], [0, 0, 0, 170])
        datos["informe"] = "anticipos"
        self.assertEqual(c.get("/regional/analisis/", datos, **host).context["rep"].filas[0].celdas[-1], 80)
        datos["informe"] = "ajustes"
        for cliente, ruta, q, headers in [
            (c, "/regional/analisis/", datos, host),
            (self.client, reverse("reportes:reporte", args=["ajustes"]), dict(desde=self.hoy, hasta=self.hoy), {}),
        ]:
            for fmt in ["pdf", "excel"]:
                if cliente is c:
                    resp = cliente.get(ruta + fmt + "/", q, **headers)
                else:
                    resp = cliente.get(ruta, {**q, "formato": "pdf" if fmt == "pdf" else "xlsx"})
                self.assertEqual(resp.status_code, 200)
                if fmt == "pdf":
                    self.assertTrue(resp.content.startswith(b"%PDF"))
                else:
                    filas = list(load_workbook(BytesIO(resp.content)).active.values)
                    self.assertTrue(any(20 in fila and "Reintegro recibido" in fila and "Doble autorización" in fila
                                        for fila in filas))


class FirmasTests(Flujo, TestCase):
    def cambiar_cargo(self, miembro, codigo):
        miembro.tipo = TipoMiembro.objects.get(organizacion=self.org, compartido__codigo=codigo)
        miembro.es_administrador = miembro.tipo.compartido.administrativo
        miembro.save()

    def solo(self):
        self.cambiar_cargo(self.segundo, "residente")

    def test_director_unico_confirmacion_reautenticacion_y_bitacora(self):
        self.solo()
        a = self.solicitar("reintegrar", 20)
        self.assertContains(self.client.get(self.url(self.entrega)), "Dirección única")
        datos = dict(accion="aprobar", observacion="Verificado", solicitud=a.pk, clave_actual=CLAVE)
        for cambio in [{}, {"confirmar": "no"}, {"confirmar": "on", "clave_actual": "incorrecta"}, {"confirmar": "on", "observacion": ""}]:
            self.assertEqual(self.client.post(self.url(self.entrega), {**datos, **cambio}).status_code, 200)
            self.assertFalse(ajustes.aprobados().exists())
        self.assertEqual(self.resolver(a, self.client).status_code, 302)
        a.refresh_from_db()
        self.assertEqual((a.modo, a.revisor_id), ("individual", a.solicitante_id))
        self.assertEqual(self.resolver(a, self.client).status_code, 200)
        self.assertEqual(services.saldo_cuenta(self.usd), 170)
        eventos = RegistroAuditoria.objects.filter(modelo="AjusteCierre", objeto_id=a.pk)
        self.assertEqual(eventos.count(), 2)
        self.assertTrue(eventos.filter(descripcion__contains="Dirección única").exists())

    def test_sin_bitacora_no_hay_aprobacion(self):
        from unittest.mock import patch

        self.solo()
        a = self.solicitar("reintegrar", 20)
        with patch("finanzas.ajustes._registrar", side_effect=IntegrityError):
            self.assertEqual(self.resolver(a, self.client).status_code, 200)
        self.assertFalse(ajustes.aprobados().exists())
        self.assertEqual(services.saldo_cuenta(self.usd), 150)

    def test_cambio_de_estructura_posterior_y_reenvio(self):
        self.solo()
        a = self.solicitar("reintegrar", 20)
        self.cambiar_cargo(self.segundo, "subdirector")
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        self.solo()
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        b = self.solicitar("reintegrar", 20)
        self.assertEqual(self.resolver(b, self.client).status_code, 403)
        self.assertFalse(ajustes.aprobados().exists())

    def test_retirar_cargo_no_reduce_las_firmas(self):
        a = self.solicitar("reintegrar", 20)
        self.solo()
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        self.assertNotIn(self.resolver(a).status_code, [200, 302])
        self.assertFalse(ajustes.aprobados().exists())

    def test_cuenta_suspendida_y_permiso_personal_revocado_no_son_vacante(self):
        self.aux.is_active = False
        self.aux.save(update_fields=["is_active"])
        self.segundo.consulta_personal_ajena = False
        self.segundo.save()
        a = self.solicitar("justificar", 25, concepto=self.c_egreso.pk)
        self.assertFalse(a.firma["individual"])
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        self.assertFalse(ajustes.aprobados().exists())

    def test_dos_auxiliares_no_sustituyen_direccion_y_firma_revocada(self):
        sub = Usuario.objects.create_user("otra", password=CLAVE, organizacion_cuenta=self.org)
        Membresia.objects.create(organizacion=self.org, user=sub, es_administrador=True,
            tipo=TipoMiembro.objects.get(organizacion=self.org, compartido__codigo="subdirector"))
        tercero = Client()
        tercero.force_login(sub)
        datos = self.datos("reintegrar", 20)
        self.assertEqual(self.revision.post(self.url(self.entrega), datos).status_code, 302)
        a = AjusteCierre.objects.get()
        self.assertEqual(self.resolver(a, tercero).status_code, 403)
        self.assertEqual(self.resolver(a).status_code, 403)
        self.aux.version_sesion += 1
        self.aux.save(update_fields=["version_sesion"])
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        self.assertFalse(ajustes.aprobados().exists())
        b = self.solicitar("reintegrar", 20)
        self.assertEqual(self.resolver(b, tercero).status_code, 302)
        b.refresh_from_db()
        self.assertEqual((b.modo, b.revisor), ("doble", sub))
        self.assertTrue(RegistroAuditoria.objects.filter(modelo="AjusteCierre", objeto_id=b.pk,
            usuario=sub, descripcion__contains="Doble autorización").exists())

    def test_director_puede_revisar_firma_vigente_de_secretaria(self):
        self.assertEqual(self.revision.post(self.url(self.entrega), self.datos("reintegrar", 20)).status_code, 302)
        a = AjusteCierre.objects.get()
        self.assertEqual(self.resolver(a, self.client).status_code, 302)
        a.refresh_from_db()
        self.assertEqual((a.modo, a.solicitante, a.revisor), ("doble", self.aux, self.director.user))

    def test_rectificar_justificacion_y_completar_sin_exceso(self):
        a = self.aprobar(self.solicitar("justificar", 80, concepto=self.c_egreso.pk))
        self.aprobar(self.solicitar("justificar", 10, concepto=self.c_egreso.pk))
        r = self.aprobar(self.solicitar("rectificar", 80, rectifica=a.pk))
        self.assertEqual((r.rectifica, r.neto, r.monto_ves), (a, 0, 6400))
        self.assertEqual(ajustes.pendientes(organizacion=self.org).get().pendiente_actual, 90)
        for clase, monto, kw in [("justificar", 91, {"concepto": self.c_egreso.pk}),
                                 ("rectificar", 80, {"rectifica": a.pk}),
                                 ("rectificar", 80, {"rectifica": r.pk})]:
            self.assertEqual(self.client.post(self.url(self.entrega), self.datos(clase, monto, **kw)).status_code, 200)
        self.assertEqual(AjusteCierre.objects.count(), 3)
        self.aprobar(self.solicitar("justificar", 90, concepto=self.c_egreso.pk))
        self.assertFalse(ajustes.pendientes().exists())
        self.assertEqual(services.saldo_cuenta(self.usd), 150)

    def test_rectificar_diferencia_y_no_inventar_devolucion(self):
        a = self.aprobar(self.solicitar("reducir", 8, self.ingreso))
        pago = self.aprobar(self.solicitar("reintegrar", 20))
        for original, vinculo, monto in [(self.entrega, pago, 20), (self.entrega, a, 8), (self.ingreso, a, 2)]:
            datos = self.datos("rectificar", monto, rectifica=vinculo.pk)
            self.assertEqual(self.client.post(self.url(original), datos).status_code, 200)
        self.assertEqual(AjusteCierre.objects.count(), 2)
        r = self.aprobar(self.solicitar("rectificar", 8, self.ingreso, rectifica=a.pk))
        self.assertEqual((r.neto, r.monto_usd, r.monto_ves), (8, 8, 640))
        self.assertEqual(services.saldo_cuenta(self.usd), 170)
        self.assertEqual(services.saldo_cuenta(self.usd, self.ayer), 150)
        self.assertEqual(ajustes.aprobados().get(pk=a.pk).neto, -8)

    def test_presupuesto_separa_cobros_y_correcciones_aunque_el_neto_sea_cero(self):
        plan = Presupuesto.objects.create(organizacion=self.org, ejercicio=self.ejercicio, caja=self.caja,
                                          estado="aprobado")
        mes = self.hoy.replace(day=1)
        antes = informes.presupuesto_vs_real(plan, mes)
        self.aprobar(self.solicitar("reintegrar", 20))
        self.aprobar(self.solicitar("reducir", 20, self.ingreso))
        comparativo = informes.presupuesto_vs_real(plan, mes)
        self.assertEqual(antes.filas, comparativo.filas)
        self.assertIn("reintegros 20.0000", " ".join(comparativo.notas))
        self.assertIn("efecto neto +0.0000", " ".join(comparativo.notas))
        self.assertEqual(services.saldo_cuenta(self.usd), 150)

    def test_cambio_de_cargo_invalida_la_firma_aunque_vuelva_al_cargo(self):
        datos = self.datos("reintegrar", 20)
        self.assertEqual(self.revision.post(self.url(self.entrega), datos).status_code, 302)
        a = AjusteCierre.objects.get()
        self.cambiar_cargo(self.segundo, "subdirector")
        self.cambiar_cargo(self.segundo, "secretario")
        self.assertEqual(self.resolver(a, self.client).status_code, 403)
        self.assertFalse(ajustes.aprobados().exists())

    def test_no_forzar_firma_ni_vinculo_por_update(self):
        a = self.solicitar("reintegrar", 20)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AjusteCierre.objects.filter(pk=a.pk).update(firma={"individual": True})
        with self.assertRaises(IntegrityError), transaction.atomic():
            from django.utils import timezone
            AjusteCierre.objects.filter(pk=a.pk).update(modo="individual", estado="aprobado", observacion="Prueba",
                revisor=self.director.user, revisado=timezone.now())
        self.assertFalse(ajustes.aprobados().exists())


class ReintegroVesTests(Flujo, TestCase):
    def cerrar(self):
        self.mov("ingreso", monto="1200", cuenta=self.ves, fecha=self.ayer)
        self.entrega_ves = services.entregar_anticipo(
            organizacion=self.org, cuenta=self.ves, monto=D("800"), fecha=self.ayer, motivo="Gasto",
            miembro=None, tercero="Prueba", membresia=self.director).entrega
        super().cerrar()

    def test_tasa_efectiva_y_diferencia_en_usd_separada(self):
        original = self.entrega_ves
        self.assertEqual(services.saldo_cuenta(self.ves, self.ayer), 0)
        a = self.aprobar(self.solicitar("reintegrar", 160, original))
        self.assertEqual((a.monto_ves, a.monto_usd, a.diferencia_cambio), (160, D("1.6"), D("-0.4")))
        b = self.aprobar(self.solicitar("justificar", 640, original, concepto=self.c_egreso.pk))
        self.assertEqual((b.neto, b.monto_usd, b.tasa_aplicada), (0, 8, 80))
        self.assertEqual(services.saldo_cuenta(self.ves), 160)
        self.assertEqual(services.saldo_cuenta(self.ves, self.ayer), 0)
        self.assertEqual(original.monto_usd, a.monto_usd - a.diferencia_cambio + b.monto_usd)
        self.assertFalse(ajustes.pendientes(cuenta=self.ves).exists())


class CuentaPersonalCerradaTests(DatosCierre, TestCase):
    def test_proteger_ambas_fechas_y_separar_los_libros(self):
        from personal.models import MovimientoPersonal
        from personal.services import registrar_personal, saldo

        def gasto(fecha):
            return registrar_personal(MovimientoPersonal(organizacion=self.org, membresia=self.residente,
                tipo="egreso", fecha=fecha, monto=D("10"), moneda="USD", descripcion="Compra"))

        m = gasto(self.ayer)
        self.cerrar()
        antes = saldo(self.residente)
        with self.assertRaises(ValidationError):
            gasto(self.ayer)
        with self.assertRaises(ValidationError):
            m.delete()
        m.fecha = self.hoy
        with self.assertRaises(ValidationError):
            m.save()
        for accion in [lambda: MovimientoPersonal.objects.filter(pk=m.pk).update(fecha=self.hoy),
                       lambda: MovimientoPersonal.objects.filter(pk=m.pk).delete()]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                accion()
        self.assertEqual(saldo(self.residente), antes)
        nuevo = gasto(self.hoy)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MovimientoPersonal.objects.filter(pk=nuevo.pk).update(fecha=self.ayer)
        self.assertEqual(services.saldo_cuenta(self.usd), 150)
        self.assertFalse(AjusteCierre.objects.exists())


class ConcurrenciaCierreTests(Flujo, TransactionTestCase):
    def setUp(self):
        self.setUpTestData()
        super().setUp()

    def test_doble_envio_de_confirmacion_individual(self):
        self.segundo.tipo = TipoMiembro.objects.get(organizacion=self.org, compartido__codigo="residente")
        self.segundo.es_administrador = False
        self.segundo.save()
        a = self.solicitar("reintegrar", 20)
        inicio = Barrier(2, timeout=12)

        def confirmar(_):
            try:
                c = Client()
                c.force_login(self.director.user)
                inicio.wait()
                return self.resolver(a, c).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(confirmar, range(2)), [302, 200])
        self.assertEqual(ajustes.aprobados().count(), 1)
        self.assertEqual(services.saldo_cuenta(self.usd), 170)
        self.assertEqual(RegistroAuditoria.objects.filter(modelo="AjusteCierre").count(), 2)

    def test_dos_solicitudes_no_liquidan_dos_veces(self):
        filas = [self.solicitar("reintegrar", 100) for _ in range(2)]
        inicio = Barrier(2, timeout=12)

        def ejecutar(a):
            try:
                c = Client()
                c.force_login(self.aux)
                inicio.wait()
                return self.resolver(a, c).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(ejecutar, filas), [302, 200])
        self.assertEqual(ajustes.aprobados().count(), 1)
        self.assertEqual(services.saldo_cuenta(self.usd), 250)
