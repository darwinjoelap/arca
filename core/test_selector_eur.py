from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from cambio.models import ReferenciaEuro
from finanzas.models import Caja, Cuenta, Movimiento
from finanzas.tests import LibroMixin


class SelectorEuroTests(LibroMixin, TestCase):
    def setUp(self):
        self.entrar("dir_a")
        self.url = reverse("inicio")

    def test_tres_modos_y_cajas_sin_alterar_el_libro(self):
        self.tasa.valor = Decimal("300")
        self.tasa.save()
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=350)
        otra = Caja.objects.create(organizacion=self.org, nombre="Otra")
        Cuenta.objects.create(organizacion=self.org, caja=otra, nombre="Adicional", moneda="USD")
        self.mov("ingreso", "60")
        self.mov("egreso", "10")
        antes = list(Movimiento.objects.values())
        r = self.client.get(self.url)
        self.assertContains(r, 'data-usd="$ 100,00" data-ves="Bs. 30.000,00" data-eur="Bs. 35.000,00"', count=3)
        self.assertContains(r, 'data-eur="Bs. 21.000,00"', count=2)
        self.assertContains(r, 'data-eur="Bs. 3.500,00"', count=2)
        self.assertContains(r, "BCV EUR/VES · " + self.hoy.strftime("%d/%m/%Y"))
        self.assertEqual(antes, list(Movimiento.objects.values()))

    def test_sin_referencia_futura_o_invalida(self):
        for fecha, valor in [(None, None), (self.hoy + timedelta(days=1), 400), (self.hoy, 0)]:
            if fecha:
                ReferenciaEuro.objects.create(fecha=fecha, valor=valor)
            r = self.client.get(self.url)
            self.assertContains(r, 'disabled>Ver en Bs. tasa EUR')
            self.assertContains(r, "Tasa EUR no disponible")
            self.assertNotContains(r, 'data-eur="Bs.')

    def test_ultima_vigente_y_precision(self):
        ayer = self.hoy - timedelta(days=1)
        ReferenciaEuro.objects.create(fecha=ayer, valor=350)
        ReferenciaEuro.objects.create(fecha=self.hoy + timedelta(days=1), valor=400)
        self.mov("ingreso", "0.15", cuenta=self.ves)
        r = self.client.get(self.url)
        self.assertContains(r, 'data-eur="Bs. 0,53"')
        self.assertContains(r, "BCV EUR/VES · " + ayer.strftime("%d/%m/%Y"))
        self.assertContains(r, "no es de hoy")

    def test_sin_permiso_no_hay_selector(self):
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=350)
        self.entrar("residente")
        self.assertNotContains(self.client.get(self.url), "Ver en Bs. tasa EUR")
