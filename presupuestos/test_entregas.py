from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from django.db import connections
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from core.models import Usuario
from finanzas.models import Caja, Concepto, Cuenta, Movimiento
from finanzas.tests import LibroMixin
from regiones.models import AccesoRegional, PartidaRegional, Region, TipoRegional, VinculoConcepto
from .entregas import completar
from .models import Entrega, Plantilla, Presupuesto
from .planes import guardar_plantilla

REG = {"HTTP_HOST": "arcadeo.app"}


class DatosEntrega(LibroMixin):
    def preparar(self):
        self.region = Region.objects.create(nombre="Región de prueba")
        self.jefe = Usuario.objects.create_user("responsable", password="prueba")
        AccesoRegional.objects.create(region=self.region, usuario=self.jefe, responsable=True)
        for casa in (self.org, self.org_b):
            casa.region = self.region
            casa.save()
        self.partida = PartidaRegional.objects.create(region=self.region, nombre="Alimentación",
                                                       tipo="egreso", moneda="USD")
        self.asociar(self.c_egreso)
        k = str(self.partida.pk)
        self.datos = {"accion": "publicar", "motivo": "Ejercicio", "clave_actual": "prueba",
                      "nombre": "Plan anual", "revision": 0, "desde": self.ejercicio.fecha_inicio,
                      "hasta": self.ejercicio.fecha_fin, "moneda": "USD", "todas": "on",
                      "usar_"+k: "on", "ob_"+k: "on", "codigo_"+k: "E01", "ref_"+k: "550"}
        self.url = reverse("plan_nueva", args=[self.region.pk])

    def asociar(self, concepto):
        VinculoConcepto.objects.create(concepto=concepto, partida=self.partida, desde=self.ejercicio.fecha_inicio)

    def publicar(self, **extra):
        self.client.force_login(self.jefe)
        self.assertEqual(self.client.post(self.url, {**self.datos, **extra}, **REG).status_code, 302)
        return Plantilla.objects.latest("pk")


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class EntregasTests(DatosEntrega, TestCase):
    def setUp(self):
        self.preparar()

    def test_seleccion_y_repeticion_sin_movimientos(self):
        self.mov("egreso", "15")
        antes = [list(modelo.objects.order_by("pk").values()) for modelo in (Cuenta, Movimiento)]
        t = self.publicar(todas="", casas=[self.org.pk])
        entrega = Entrega.objects.get()
        self.assertEqual(entrega.organizacion, self.org)
        p = entrega.presupuesto
        self.assertEqual(p.plantilla, t)
        self.assertEqual(p.propuesta[str(self.c_egreso.pk)]["monto"], "550.0000")
        self.assertEqual(p.estado, "borrador")
        self.assertFalse(p.partidas.exists())
        self.assertEqual(p.historial.get().actor, self.jefe)
        self.assertEqual(self.client.post(self.url, self.datos, **REG).status_code, 400)
        self.assertEqual(Presupuesto.objects.count(), 1)
        self.assertEqual(Entrega.objects.count(), 1)
        self.assertEqual(antes, [list(modelo.objects.order_by("pk").values()) for modelo in (Cuenta, Movimiento)])
        self.entrar("dir_b")
        self.assertNotContains(self.client.get(reverse("presupuestos:lista")), "Plan anual")
        self.assertEqual(self.client.post(reverse("presupuestos:recibir", args=[entrega.pk])).status_code, 404)

    def test_faltante_asociacion_y_seguimiento(self):
        t = self.publicar()
        e = t.entregas.get(organizacion=self.org_b)
        self.assertTrue(e.falta_asociacion)
        self.assertContains(self.client.get(reverse("plan_panel", args=[self.region.pk]), **REG),
                            "Asociar conceptos a E01")
        self.entrar("dir_b")
        lista = self.client.get(reverse("presupuestos:lista"))
        self.assertContains(lista, "Completar entrega")
        self.assertContains(lista, "/organizacion/catalogo/")
        self.asociar(self.concepto_b)
        url = reverse("presupuestos:recibir", args=[e.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(self.client.post(url).status_code, 302)
        e.refresh_from_db()
        self.assertEqual(e.estado, "creada")
        self.assertEqual(e.presupuesto.historial.get().actor, self.director_b.user)
        self.assertEqual(e.presupuesto.propuesta[str(self.concepto_b.pk)]["monto"], "550.0000")
        self.assertEqual(t.entregas.count(), 2)

    def test_multiples_cajas_y_ejercicio_faltante(self):
        otra = Caja.objects.create(organizacion=self.org, nombre="Auxiliar")
        self.ejercicio.delete()
        t = self.publicar()
        e = t.entregas.get(organizacion=self.org)
        url = reverse("presupuestos:recibir", args=[e.pk])
        self.entrar("tesorero")
        self.assertEqual(self.client.post(url, {"caja": otra.pk}).status_code, 403)
        self.entrar("dir_a")
        r = self.client.get(reverse("presupuestos:lista"))
        self.assertContains(r, "Caja de destino")
        self.assertContains(r, "Crear el ejercicio")
        self.client.post(url, {"caja": self.caja_b.pk})
        e.refresh_from_db()
        self.assertIsNone(e.caja_id)
        self.client.post(url, {"caja": otra.pk})
        e.refresh_from_db()
        self.assertEqual(e.caja_id, otra.pk)
        self.assertIsNone(e.presupuesto_id)
        self.ejercicio.save()
        self.client.post(url)
        e.refresh_from_db()
        self.assertEqual(e.presupuesto.caja, otra)
        self.assertFalse(e.falta_ejercicio)

    def test_cierre_e_inactivas(self):
        self.org_b.suspendida_region = True
        self.org_b.save()
        self.ejercicio.cerrado = True
        self.ejercicio.save()
        t = self.publicar()
        e = t.entregas.get()
        self.assertEqual(e.organizacion, self.org)
        self.assertIn("cerrado", e.detalle)
        self.entrar("dir_a")
        self.client.post(reverse("presupuestos:recibir", args=[e.pk]))
        self.assertFalse(Presupuesto.objects.exists())

    def test_preservar_existente_y_version(self):
        previo = Presupuesto.objects.create(organizacion=self.org, caja=self.caja, ejercicio=self.ejercicio,
                                            estado="aprobado", nota="Original")
        datos = Presupuesto.objects.values().get()
        t = self.publicar()
        self.assertEqual(t.entregas.get(organizacion=self.org).estado, "existente")
        self.assertEqual(Presupuesto.objects.values().get(pk=previo.pk), datos)
        self.assertFalse(previo.historial.exists())

    def test_version_no_pisa_borrador_ni_reactiva_pendientes(self):
        t = self.publicar()
        p = Presupuesto.objects.get()
        url = reverse("plan_plantilla", args=[self.region.pk, t.pk])
        self.client.post(url, {"accion": "version", "revision": 1, "motivo": "Actualizar"}, **REG)
        nueva = Plantilla.objects.get(version=2)
        url = reverse("plan_plantilla", args=[self.region.pk, nueva.pk])
        self.assertEqual(self.client.post(url, dict(self.datos, revision=1), **REG).status_code, 302)
        p.refresh_from_db()
        self.assertEqual((p.plantilla_id, p.revision), (t.pk, 1))
        self.assertEqual(nueva.entregas.get(organizacion=self.org).estado, "existente")
        anterior = t.entregas.get(organizacion=self.org_b)
        self.assertEqual(anterior.estado, "superada")
        self.asociar(self.concepto_b)
        self.entrar("dir_b")
        self.client.post(reverse("presupuestos:recibir", args=[anterior.pk]))
        self.assertEqual(Presupuesto.objects.count(), 1)

    def test_desglose_sin_copiar_referencia(self):
        for nombre in ("Mercado", "Panadería"):
            self.asociar(Concepto.objects.create(organizacion=self.org, tipo="egreso", nombre=nombre,
                                                 padre=self.c_egreso))
        self.publicar()
        p = Presupuesto.objects.get()
        self.assertNotIn(str(self.c_egreso.pk), p.propuesta)
        self.assertEqual(sum(Decimal(x["monto"]) for x in p.propuesta.values()), 550)
        self.entrar("dir_a")
        self.assertContains(self.client.get(reverse("presupuestos:plan", args=[p.pk])), "Panadería")

    def test_lector_sin_comparar_y_otra_region(self):
        self.publicar()
        tipo = TipoRegional.objects.create(region=self.region, nombre="Lectura", permisos=["presupuestos"])
        lector = Usuario.objects.create_user("observador")
        AccesoRegional.objects.create(region=self.region, usuario=lector, tipo=tipo)
        self.client.force_login(lector)
        url = reverse("plan_panel", args=[self.region.pk])
        self.assertNotContains(self.client.get(url, **REG), "Asociar conceptos")
        self.assertEqual(self.client.post(self.url, self.datos, **REG).status_code, 403)
        self.org_b.region = Region.objects.create(nombre="Externa")
        self.org_b.save()
        self.entrar("dir_b")
        self.assertNotContains(self.client.get(reverse("presupuestos:lista")), "Plan anual")
        self.assertEqual(self.client.post(reverse("presupuestos:recibir", args=[
            Entrega.objects.get(organizacion=self.org_b).pk])).status_code, 404)


    def test_agrupador_obligatorio_referencia_opcional_y_desglose(self):
        padre = PartidaRegional.objects.create(region=self.region, nombre="Gastos", tipo="egreso")
        otra = PartidaRegional.objects.create(region=self.region, nombre="Servicios", tipo="egreso")
        concepto = Concepto.objects.create(organizacion=self.org, tipo="egreso", nombre="Agua")
        VinculoConcepto.objects.create(concepto=concepto, partida=otra, desde=self.ejercicio.fecha_inicio)
        a, b, k = map(str, (padre.pk, otra.pk, self.partida.pk))
        self.publicar(**{"usar_"+a: "on", "codigo_"+a: "E", "ob_"+a: "on", "superior_"+k: "E",
                         "usar_"+b: "on", "codigo_"+b: "E02", "ref_"+b: "91"})
        p = Presupuesto.objects.get()
        self.assertEqual(list(p.propuesta), [str(self.c_egreso.pk)])
        self.entrar("dir_a")
        r = self.client.get(reverse("presupuestos:plan", args=[p.pk]))
        self.assertContains(r, 'value="91.0000" name="monto_')
        self.assertNotContains(r, "Enviar propuesta guardada")
        self.assertFalse(p.partidas.exists())

    def test_pendiente_no_se_salta_mediante_alta_manual(self):
        self.publicar()
        self.entrar("dir_b")
        r = self.client.post(reverse("presupuestos:crear"),
                             {"caja": self.caja_b.pk, "ejercicio": self.ejercicio_b.pk, "moneda": "USD"})
        self.assertRedirects(r, reverse("presupuestos:lista"))
        self.assertFalse(Presupuesto.objects.filter(organizacion=self.org_b).exists())

    def test_sin_caja_y_reintento_auditado(self):
        self.caja.activa = False
        self.caja.save()
        t = self.publicar()
        entrega = t.entregas.get(organizacion=self.org)
        self.entrar("dir_a")
        self.assertContains(self.client.get(reverse("presupuestos:lista")), "Configurar una caja")
        url = reverse("presupuestos:recibir", args=[entrega.pk])
        self.client.post(url)
        entrega.refresh_from_db()
        self.assertEqual(len(entrega.eventos), 1)
        self.caja.activa = True
        self.caja.save()
        self.client.post(url)
        entrega.refresh_from_db()
        self.assertEqual([e["actor"] for e in entrega.eventos], [self.jefe.pk, self.director.user_id])
        self.assertEqual(entrega.presupuesto.caja, self.caja)

    def test_error_no_deja_publicacion_parcial(self):
        from unittest.mock import patch
        from .entregas import resolver

        def interrumpir(e, actor):
            if e.organizacion_id == self.org_b.pk:
                raise RuntimeError("Interrupción simulada")
            resolver(e, actor)

        solicitud = RequestFactory().post("/", self.datos)
        solicitud.user = self.jefe
        with patch("presupuestos.entregas.resolver", side_effect=interrumpir), self.assertRaises(RuntimeError):
            guardar_plantilla(solicitud, self.region, None)
        self.assertFalse(Plantilla.objects.exists() or Entrega.objects.exists() or Presupuesto.objects.exists())


class ConcurrentesTests(DatosEntrega, TransactionTestCase):
    def test_publicar_a_la_vez(self):
        from django.core.exceptions import ValidationError
        self.setUpTestData()
        self.preparar()
        barrera = Barrier(2)

        def intento():
            request = RequestFactory().post("/", self.datos)
            request.user = self.jefe
            try:
                barrera.wait(timeout=10)
                guardar_plantilla(request, self.region, None)
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = [pool.submit(intento) for _ in range(2)]
            self.assertEqual(sum(f.result(timeout=20) for f in resultados), 1)
        self.assertEqual(Plantilla.objects.count(), 1)
        self.assertEqual(Entrega.objects.count(), 2)
        self.assertEqual(Presupuesto.objects.count(), 1)

    def test_dos_solicitudes_misma_entrega(self):
        self.setUpTestData()
        self.preparar()
        solicitud = RequestFactory().post("/", self.datos)
        solicitud.user = self.jefe
        t = guardar_plantilla(solicitud, self.region, None)
        e = t.entregas.get(organizacion=self.org_b)
        self.asociar(self.concepto_b)
        barrera = Barrier(2)

        def intento():
            request = RequestFactory().post("/")
            request.organizacion, request.membresia = self.org_b, self.director_b
            request.user = self.director_b.user
            try:
                barrera.wait(timeout=10)
                return completar(request, e.pk).presupuesto_id
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = [pool.submit(intento) for _ in range(2)]
            ids = {f.result(timeout=20) for f in resultados}
        self.assertEqual(len(ids), 1)
        self.assertEqual(Presupuesto.objects.get(organizacion=self.org_b).historial.count(), 1)
