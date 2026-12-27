from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from cambio.models import ReferenciaEuro, TasaCambio
from finanzas.services import tasa_para
from finanzas.models import Caja, Cuenta, Movimiento
from finanzas.tests import LibroMixin


class SelectorEuroTests(LibroMixin, TestCase):
    def setUp(self):
        self.entrar("dir_a")
        self.url = reverse("inicio")

    def euro(self):
        self.org.referencia_bcv = "EUR"
        self.org.save(update_fields=["referencia_bcv"])
        return self.client.get(self.url)

    def test_configuracion_local_y_barra_por_casa(self):
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=350)
        url = reverse("organizaciones:organizacion_editar")
        datos = {"nombre": self.org.nombre, "moneda_base": "USD", "referencia_bcv": "EUR",
                 "organizacion": self.org_b.pk}
        self.assertContains(self.client.get(url), "Euro BCV")
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.org.refresh_from_db()
        self.org_b.refresh_from_db()
        self.assertEqual((self.org.referencia_bcv, self.org_b.referencia_bcv), ("EUR", "USD"))
        for pagina in (self.url, url, reverse("finanzas:movimiento_lista")):
            r = self.client.get(pagina)
            self.assertContains(r, "BCV EUR · Bs. 350,0000")
            self.assertNotContains(r, "BCV USD")
            self.assertNotContains(r, "data-ver-tasa")
        self.entrar("dir_b")
        self.assertContains(self.client.get(self.url), "BCV USD · Bs. 100,0000")

    def test_no_admite_cambios_sin_permiso_ni_divisa_invalida(self):
        url = reverse("organizaciones:organizacion_editar")
        datos = {"nombre": self.org.nombre, "moneda_base": "USD", "referencia_bcv": "XYZ"}
        self.assertIn("referencia_bcv", self.client.post(url, datos).context["form"].errors)
        self.entrar("residente")
        self.assertEqual(self.client.post(url, dict(datos, referencia_bcv="EUR")).status_code, 403)
        self.org.refresh_from_db()
        self.assertEqual(self.org.referencia_bcv, "USD")
        self.assertContains(self.client.get(self.url), "BCV USD")

    def test_selectores_y_cajas_sin_alterar_el_libro(self):
        self.tasa.valor = Decimal("300")
        self.tasa.save()
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=350)
        otra = Caja.objects.create(organizacion=self.org, nombre="Otra")
        Cuenta.objects.create(organizacion=self.org, caja=otra, nombre="Adicional", moneda="USD")
        self.mov("ingreso", "60")
        self.mov("egreso", "10")
        antes = list(Movimiento.objects.values())
        r = self.client.get(self.url)
        self.assertContains(r, 'data-usd="$ 100,00" data-ves="Bs. 30.000,00"', count=3)
        r = self.euro()
        self.assertContains(r, 'data-usd="$ 100,00" data-ves="Bs. 35.000,00"', count=3)
        self.assertContains(r, 'data-ves="Bs. 21.000,00"', count=2)
        self.assertContains(r, 'data-ves="Bs. 3.500,00"', count=2)
        self.assertContains(r, self.hoy.strftime("%d/%m/%Y"))
        self.assertEqual(antes, list(Movimiento.objects.values()))

    def test_fondos_mixtos_general_y_por_caja(self):
        self.usd.saldo_inicial = Decimal("100")
        self.usd.save()
        self.ves.saldo_inicial = Decimal("100000")
        self.ves.save()
        self.tasa.valor = Decimal("949.2226")
        self.tasa.save()
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=Decimal("1012.8300"))
        otra = Caja.objects.create(organizacion=self.org, nombre="Otra")
        Cuenta.objects.create(organizacion=self.org, caja=otra, nombre="Adicional", moneda="USD")
        r = self.client.get(self.url)
        self.assertContains(r, 'data-usd="$ 205,35" data-ves="Bs. 194.922,26"', count=3)
        self.assertContains(r, "949,2226")
        r = self.euro()
        self.assertContains(r, 'data-usd="$ 198,73" data-ves="Bs. 201.283,00"', count=3)
        self.assertContains(r, "1.012,8300")

    def test_mes_mixto_respeta_equivalentes_y_valora_originales(self):
        self.mov("ingreso", "100")
        self.mov("ingreso", "100000", cuenta=self.ves)
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=Decimal("1012.8300"))
        r = self.client.get(self.url)
        self.assertContains(r, 'data-usd="$ 1.100,00" data-ves="Bs. 110.000,00"')
        self.assertContains(self.euro(), 'data-usd="$ 198,73" data-ves="Bs. 201.283,00"')

    def test_sin_referencia_o_invalida(self):
        self.euro()
        for fecha, valor in [(None, None), (self.hoy, 0)]:
            if fecha:
                ReferenciaEuro.objects.create(fecha=fecha, valor=valor)
            r = self.client.get(self.url)
            self.assertFalse(r.context["saldos"]["convertible"])
            self.assertContains(r, "Tasa EUR no disponible")
            self.assertNotContains(r, "BCV USD")

    def test_ultima_vigente_y_precision(self):
        ayer = self.hoy - timedelta(days=1)
        ReferenciaEuro.objects.create(fecha=ayer, valor=350)
        self.mov("ingreso", "0.15", cuenta=self.ves)
        r = self.euro()
        self.assertContains(r, 'data-ves="Bs. 0,15"')
        self.assertContains(r, ayer.strftime("%d/%m/%Y"))
        self.assertContains(r, "Desactualizada")

    def test_hoy_prevalece_y_solo_se_anticipa_la_moneda_que_falta(self):
        manana = self.hoy + timedelta(days=1)
        TasaCambio.objects.create(fecha=manana, valor=300, fuente="bcv")
        ReferenciaEuro.objects.create(fecha=self.hoy - timedelta(days=1), valor=200)
        ReferenciaEuro.objects.create(fecha=manana + timedelta(days=1), valor=500)
        ReferenciaEuro.objects.create(fecha=manana, valor=350)
        r = self.euro()
        self.assertContains(r, 'data-usd="$ 50,00" data-ves="Bs. 17.500,00"')
        self.assertContains(r, "Próxima")
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=250)
        r = self.euro()
        self.assertContains(r, 'data-usd="$ 50,00" data-ves="Bs. 12.500,00"')
        self.assertNotContains(r, "Próxima")

    def test_dolar_proximo_solo_para_saldos(self):
        TasaCambio.objects.filter(pk=self.tasa.pk).update(fecha=self.hoy - timedelta(days=1))
        TasaCambio.objects.create(fecha=self.hoy + timedelta(days=2), valor=300, fuente="bcv")
        self.mov("ingreso", "50")
        r = self.client.get(self.url)
        self.assertContains(r, 'data-usd="$ 100,00" data-ves="Bs. 30.000,00"')
        self.assertContains(r, 'data-usd="$ 50,00" data-ves="Bs. 5.000,00"')
        self.assertContains(r, "Próxima")
        self.assertEqual(tasa_para(self.hoy, self.org)[0].valor, 100)
        self.assertEqual(Movimiento.objects.get().monto_ves, 5000)

    def test_sin_permiso_no_hay_selector(self):
        ReferenciaEuro.objects.create(fecha=self.hoy, valor=350)
        self.entrar("residente")
        self.assertNotContains(self.client.get(self.url), "Moneda de visualización")
