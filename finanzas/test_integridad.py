"""Regresión de idempotencia y solicitudes que conservan una lectura anterior."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from . import services
from .models import Anticipo, Arqueo, Movimiento
from .tests import LibroMixin


class IntegridadTests(LibroMixin, TestCase):
    def test_ajuste_unico_aunque_haya_dos_lecturas(self):
        arqueo = services.registrar_arqueo(organizacion=self.org, cuenta=self.usd, contado=Decimal("48"),
                                         fecha=self.hoy, nota="", usuario=self.director.user)
        anterior = Arqueo.objects.get(pk=arqueo.pk)
        services.ajustar_arqueo(arqueo, membresia=self.director)
        with self.assertRaises(ValidationError):
            services.ajustar_arqueo(anterior, membresia=self.director)
        self.assertEqual(services.saldo_cuenta(self.usd), 48)

    def test_una_aprobacion_antigua_no_reactiva_un_egreso_anulado(self):
        self.org.requiere_aprobacion_egresos = True
        self.org.save()
        egreso = self.mov(membresia=self.comprador)
        previo = Movimiento.objects.get(pk=egreso.pk)
        egreso.transicionar("anulado", self.director.user, motivo="Corrección")
        with self.assertRaises(ValidationError):
            previo.transicionar("confirmado", self.director.user)
        self.assertEqual(services.saldo_cuenta(self.usd), 50)

    def test_anulacion_no_reemplaza_rendicion(self):
        a = services.entregar_anticipo(organizacion=self.org, cuenta=self.usd, monto=Decimal("10"),
                                      fecha=self.hoy, motivo="Compra", miembro=None, tercero="Entrega",
                                      membresia=self.director)
        previo = Anticipo.objects.select_related("entrega").get(pk=a.pk)
        services.rendir_anticipo(a, fecha=self.hoy, lineas=[(self.c_egreso, "", Decimal("7"))],
                                membresia=self.director)
        with self.assertRaises(ValidationError):
            services.anular_anticipo(previo, usuario=self.director.user, motivo="Corrección")
        a.refresh_from_db()
        self.assertEqual((a.estado, services.saldo_cuenta(self.usd)), (Anticipo.Estado.PENDIENTE, 40))

    def test_un_traslado_o_arqueo_fija_caja_y_moneda(self):
        from .forms import CuentaForm
        from .models import Caja, Cuenta, Traslado

        cambio = Traslado(organizacion=self.org, fecha=self.hoy, cuenta_origen=self.usd,
                          cuenta_destino=self.ves, monto_origen=Decimal("5"))
        services.registrar_traslado(cambio, usuario=self.director.user)
        efectivo = Cuenta.objects.create(organizacion=self.org, caja=self.caja, nombre="Otra", moneda="USD")
        services.registrar_arqueo(organizacion=self.org, cuenta=efectivo, contado=Decimal("0"),
                                  fecha=self.hoy, nota="", usuario=self.director.user)
        caja = Caja.objects.create(organizacion=self.org, nombre="Otra caja")
        for cuenta in (self.usd, self.ves, efectivo):
            with self.subTest(cuenta=cuenta.pk):
                form = CuentaForm(instance=cuenta, organizacion=self.org)
                self.assertTrue(form.fields["moneda"].disabled and form.fields["caja"].disabled)
                cuenta.caja = caja
                with self.assertRaises(ValidationError):
                    cuenta.save()
                cuenta.refresh_from_db()
                cuenta.moneda = "USD" if cuenta.moneda == "VES" else "VES"
                with self.assertRaises(ValidationError):
                    cuenta.full_clean()
                with self.assertRaises(ValidationError):
                    cuenta.save()

    def test_cuenta_modificada_despues_de_validar_el_formulario(self):
        from .models import Cuenta

        Cuenta.objects.filter(pk=self.usd.pk).update(moneda="VES")
        with self.assertRaises(ValidationError):
            self.mov(cuenta=self.usd)
        self.assertFalse(Movimiento.objects.exists())

    def test_reactivar_membresia_no_reabre_sesion_anterior(self):
        equipo = Client()
        equipo.force_login(self.tesorero.user)
        url = reverse("finanzas:egreso_registrar")
        self.assertEqual(equipo.get(url).status_code, 200)
        self.entrar("dir_a")
        for _ in range(2):
            r = self.client.post(reverse("organizaciones:miembro_toggle_activa", args=[self.tesorero.pk]))
            self.assertEqual(r.status_code, 302)
        self.tesorero.refresh_from_db()
        self.assertTrue(self.tesorero.activa)
        self.assertFalse(equipo.get(url).wsgi_request.user.is_authenticated)


class ConcurrenciaLibroTests(LibroMixin, TransactionTestCase):
    def setUp(self):
        self.setUpTestData()

    def test_dos_anticipos_no_disponen_del_mismo_saldo(self):
        inicio = Barrier(2, timeout=10)

        def entregar(_):
            try:
                inicio.wait()
                services.entregar_anticipo(organizacion=self.org, cuenta=self.usd, monto=Decimal("40"),
                                           fecha=self.hoy, motivo="Compra", miembro=None, tercero="Ejemplo",
                                           membresia=self.director)
                return True
            except ValidationError as error:
                if "saldo suficiente" not in str(error):
                    raise
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as hilos:
            self.assertEqual(sum(hilos.map(entregar, range(2))), 1)
        self.assertEqual((Anticipo.objects.count(), services.saldo_cuenta(self.usd)), (1, 10))

    def test_mismo_uuid_simultaneo(self):
        inicio = Barrier(4, timeout=10)
        clave = uuid4()

        def registrar(_):
            try:
                inicio.wait()
                return self.mov(uuid_cliente=clave).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as hilos:
            ids = list(hilos.map(registrar, range(4)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual((Movimiento.objects.count(), services.saldo_cuenta(self.usd)), (1, 40))
