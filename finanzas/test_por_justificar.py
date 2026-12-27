from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D
from io import BytesIO
from threading import Barrier
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from openpyxl import load_workbook

from cambio.models import TasaCambio
from reportes import services as informes
from . import ajustes, services
from .models import Anticipo, Movimiento
from .tests import LibroMixin


class Fondos(LibroMixin):
    def entregar(self, cuenta=None, fecha=None, **extra):
        return services.entregar_anticipo(organizacion=self.org, cuenta=cuenta or self.usd,
            miembro=self.comprador, tercero="", motivo="Viaje", monto=D(100),
            fecha=fecha or self.hoy, membresia=self.director, **extra)

    def aplicar(self, a, gasto=0, recibido=0, **extra):
        return services.rendir_anticipo(a, fecha=self.hoy, membresia=self.director,
            lineas=[(self.c_egreso, "Comida", D(gasto))] if gasto else [],
            recibido=D(recibido), version=extra.pop("version", a.version_fondos), **extra)


class PorJustificarTests(Fondos, TestCase):
    def setUp(self):
        self.mov("ingreso", "150")

    def test_caja_gasto_pendiente_recepcion_y_reportes(self):
        a = self.entregar()
        def comprobar(caja, gasto, saldo):
            self.assertEqual(services.saldo_cuenta(self.usd), caja)
            self.assertEqual(ajustes.situacion(Anticipo.objects.all()).get().pendiente_actual, saldo)
            self.assertEqual(informes.libro_cuenta(self.usd, self.hoy, self.hoy).filas[-1].celdas[-1], caja)
            totales = services.totales_periodo(self.org, self.hoy, self.hoy)
            self.assertEqual((totales["ingreso"]["usd"], totales["egreso"]["usd"]), (150, gasto))
        comprobar(100, 0, 100)
        self.aplicar(a, 30)
        a = self.aplicar(a, 50, devolver=True)
        comprobar(100, 80, 20)
        self.entrar("dir_a")
        url = reverse("reportes:reporte", args=["estado"])
        datos = dict(desde=self.hoy, hasta=self.hoy, moneda="USD")
        self.assertContains(self.client.get(url, datos), "Devolución pendiente de recepción")
        libro = load_workbook(BytesIO(self.client.get(url, dict(datos, formato="xlsx")).content))
        self.assertTrue(any(20 in fila and "Devolución pendiente de recepción" in fila for fila in libro.active.values))
        self.assertTrue(self.client.get(url, dict(datos, formato="pdf")).content.startswith(b"%PDF"))
        self.aplicar(a, recibido=7)
        comprobar(107, 80, 13)
        self.aplicar(a, recibido=13)
        comprobar(120, 80, 0)
        self.assertEqual(a.aplicaciones.count(), 4)

    def test_cambio_y_equivalentes(self):
        ayer = self.hoy - timedelta(days=1)
        self.ejercicio.fecha_inicio = min(ayer, self.ejercicio.fecha_inicio)
        self.ejercicio.save()
        TasaCambio.objects.create(fecha=ayer, valor=D(80), fuente="bcv")
        self.mov("ingreso", "100", cuenta=self.ves)
        for cuenta, campo, base, diferencia in [(self.usd, "monto_ves", D(6400), D(400)),
                                                 (self.ves, "monto_usd", D(1), D("-0.05"))]:
            a = self.entregar(cuenta, ayer)
            self.aplicar(a, 80)
            self.aplicar(a, recibido=20)
            self.assertEqual(getattr(a.gastos.get(), campo), base)
            self.assertEqual(a.aplicaciones.get(tipo="ingreso").diferencia_fondos, diferencia)
            self.assertEqual(a.entrega.tasa_aplicada, 80)

    def test_miembro_lectura_limitada_y_confirmacion(self):
        a = self.entregar()
        url = reverse("finanzas:anticipo_detalle", args=[a.pk])
        operar = reverse("finanzas:anticipo_rendir", args=[a.pk])
        self.entrar("comprador")
        self.assertContains(self.client.get(url), "Pendiente actual")
        self.assertNotContains(self.client.get(url), operar)
        self.assertEqual(self.client.post(operar, {}).status_code, 403)
        for usuario in ("residente", "dir_b"):
            self.entrar(usuario)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertNotContains(self.client.get(reverse("finanzas:anticipo_lista")), "Viaje")
        self.entrar("dir_a")
        self.assertContains(self.client.get(operar), "Confirmar devolución")
        self.assertContains(self.client.post(operar, {"fecha": self.hoy, "version": a.version_fondos,
            "recibido": 20}), "confirme su recepción")
        self.assertFalse(a.aplicaciones.exists())

    def test_doble_envio_exceso_y_anulacion(self):
        clave = uuid4()
        a = self.entregar(uuid_cliente=clave)
        with self.assertRaises(ValidationError):
            self.entregar(uuid_cliente=clave)
        v = a.version_fondos
        self.aplicar(a, 20)
        for kw in (dict(gasto=20, version=v), dict(recibido=81), dict(gasto=81)):
            with self.assertRaises(ValidationError):
                self.aplicar(a, **kw)
        with self.assertRaises(ValidationError):
            a.gastos.get().transicionar("anulado", self.director.user, "Error")
        self.aplicar(a, 80)
        self.assertFalse(ajustes.pendientes(organizacion=self.org).exists())
        self.assertEqual(services.saldo_cuenta(self.usd), 100)

    def test_anular_no_sustituye_una_devolucion(self):
        a = self.entregar()
        self.entrar("dir_a")
        self.client.post(reverse("finanzas:anticipo_anular", args=[a.pk]), {"motivo": "Devolución"})
        with self.assertRaises(ValidationError):
            a.entrega.transicionar("anulado", self.director.user, "Anulación directa")
        self.assertEqual(services.saldo_cuenta(self.usd), 100)
        self.aplicar(a, recibido=100)
        self.assertEqual(services.saldo_cuenta(self.usd), 200)
        self.assertEqual(services.totales_periodo(self.org, self.hoy, self.hoy)["ingreso"]["usd"], 150)

    def test_entrega_anterior_y_liquidacion_heredada(self):
        a = self.entregar()
        Movimiento.objects.filter(pk=a.entrega_id).update(operacion_fondos="")
        self.aplicar(a, 100)
        self.assertEqual(services.totales_periodo(self.org, self.hoy, self.hoy)["egreso"]["usd"], 100)
        self.assertEqual(services.saldo_cuenta(self.usd), 100)


class ConcurrenciaFondos(Fondos, TransactionTestCase):
    def test_recepcion_simultanea(self):
        self.setUpTestData()
        self.mov("ingreso", "150")
        a = self.entregar()
        v = a.version_fondos
        inicio = Barrier(2, timeout=10)

        def recibir(_):
            try:
                inicio.wait()
                self.aplicar(a, recibido=20, version=v)
                return True
            except ValidationError as exc:
                if "cambió" not in str(exc):
                    raise
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(recibir, range(2))), 1)
        self.assertEqual(services.saldo_cuenta(self.usd), 120)
