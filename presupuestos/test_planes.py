from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from core.models import Usuario
from finanzas.tests import LibroMixin
from regiones.models import Region, PartidaRegional, AccesoRegional, TipoRegional, VinculoConcepto
from .models import Plantilla, Presupuesto
from .services import estado_de_partida

HOST = {"HTTP_HOST": "arcadeo.app"}


@override_settings(ALLOWED_HOSTS=["testserver", ".arcadeo.app"])
class PlanTests(LibroMixin, TestCase):
    def setUp(self):
        self.r = Region.objects.create(nombre="Norte")
        self.org.region = self.r
        self.org.save()
        self.otro = Region.objects.create(nombre="Sur")
        self.jefe = Usuario.objects.create_user("jefe", password="prueba")
        AccesoRegional.objects.create(region=self.r, usuario=self.jefe, responsable=True)
        self.partida = PartidaRegional.objects.create(region=self.r, nombre="Compras", tipo="egreso", moneda="USD")
        VinculoConcepto.objects.create(concepto=self.c_egreso, partida=self.partida, desde=self.ejercicio.fecha_inicio)
        self.panel = reverse("plan_panel", args=[self.r.pk])
        self.client.force_login(self.jefe)

    def publicar(self, **extras):
        k = str(self.partida.pk)
        r = self.client.post(reverse("plan_nueva", args=[self.r.pk]), {
            "nombre": "Anual", "desde": self.ejercicio.fecha_inicio, "hasta": self.ejercicio.fecha_fin,
            "moneda": "USD", "todas": "on", "revision": 0, "motivo": "Inicial", "accion": "publicar",
            "usar_"+k: "on", "codigo_"+k: "E1", "ob_"+k: "on", "clave_actual": "prueba", **extras}, **HOST)
        self.assertEqual(r.status_code, 302)
        self.assertContains(self.client.get(r.url, **HOST), "Anual")
        self.entrar("dir_a")
        r = self.client.post(reverse("presupuestos:crear"), {
            "caja": self.caja.pk, "ejercicio": self.ejercicio.pk, "moneda": "USD"})
        self.assertEqual(r.status_code, 302)
        self.p = Presupuesto.objects.get()
        self.assertEqual(self.p.plantilla, Plantilla.objects.get())
        self.url = reverse("presupuestos:plan", args=[self.p.pk])
        self.revisar = reverse("plan_revision", args=[self.r.pk, self.p.pk])
        self.assertContains(self.client.get(self.url), "E1")

    def paso(self, accion, estado=302, **datos):
        local = accion in ("enviar", "guardar", "modificar")
        if local:
            self.entrar("dir_a")
        else:
            self.client.force_login(self.jefe)
        datos.setdefault("revision", self.p.revision)
        datos.update(accion=accion, motivo="Revisión")
        r = self.client.post(self.url if local else self.revisar, datos, **({} if local else HOST))
        self.assertEqual(r.status_code, estado)
        self.p.refresh_from_db()

    def linea(self, modo="fijo", monto="100"):
        k = str(self.c_egreso.pk)
        return {"usar_"+k: "on", "modo_"+k: modo, "monto_"+k: monto,
                f"mes_{k}_{self.hoy.year}-01": "10", f"mes_{k}_{self.hoy.year}-02": "20" if modo == "variable" else ""}

    def test_opcional_sin_importe_y_envio_exclusivo(self):
        extra = PartidaRegional.objects.create(region=self.r, nombre="Reserva", tipo="egreso", moneda="USD")
        k = str(extra.pk)
        self.publicar(**{"usar_"+k: "on", "codigo_"+k: "E2"})
        self.paso("guardar", **self.linea())
        self.entrar("tesorero")
        respuesta = self.client.post(self.url, {"accion": "enviar", "motivo": "Entrega", "revision": self.p.revision})
        self.assertEqual(respuesta.status_code, 403)
        self.paso("enviar")
        self.assertEqual(self.p.etapa, "enviado")

    def test_ciclo_y_modificacion(self):
        self.publicar()
        self.paso("enviar", 400)
        self.paso("guardar", **self.linea())
        self.paso("enviar")
        self.paso("devolver")
        self.paso("guardar", **self.linea("variable"))
        self.paso("enviar")
        self.paso("revisar")
        self.paso("aprobar", 400, clave_actual="mal")
        self.paso("aprobar", clave_actual="prueba")
        a = self.p.partidas.get()
        self.assertEqual(a.previsto(self.hoy.replace(month=2, day=1)), 20)
        self.assertEqual(a.previsto(self.hoy.replace(month=3, day=1)), 0)
        self.assertEqual(estado_de_partida(self.org, self.caja.pk, self.c_egreso.pk,
                                         self.hoy.replace(month=1, day=1))["presupuesto"], 10)
        self.paso("modificar")
        self.paso("guardar", **self.linea("extraordinario"))
        self.assertEqual(self.p.estado, "aprobado")
        self.assertEqual(self.p.partidas.get().calendario, a.calendario)
        self.paso("enviar")
        self.paso("revisar")
        self.paso("corregir", **self.linea("fijo", "210"))
        self.paso("aprobar", clave_actual="prueba")
        self.assertEqual(self.p.partidas.get().monto_mensual, 210)
        self.assertEqual(self.p.historial.filter(accion="aprobar").count(), 2)
        self.assertEqual(self.p.historial.filter(accion="enviar").last().datos[str(self.c_egreso.pk)]["monto"], "100.0000")
        self.assertContains(self.client.get(self.panel, **HOST), "Compras")
        for formato, marca in (("excel", b"PK"), ("pdf", b"%PDF")):
            r = self.client.get(self.panel, {"formato": formato}, **HOST)
            self.assertTrue(r.content.startswith(marca))

    def test_bloqueos(self):
        self.publicar()
        for operacion in ("aprobar", "reabrir", "eliminar"):
            self.assertEqual(self.client.post(reverse("presupuestos:"+operacion, args=[self.p.pk])).status_code, 403)
        self.paso("guardar", **self.linea())
        self.paso("guardar", 400, revision=0, **self.linea())
        self.entrar("dir_b")
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.ejercicio.cerrado = True
        self.ejercicio.save()
        self.paso("enviar", 400)

    def test_aislamiento_y_delegado(self):
        self.publicar()
        self.paso("guardar", **self.linea())
        self.paso("enviar")
        tipo = TipoRegional.objects.create(region=self.r, nombre="Consulta", permisos=["presupuestos", "pdf"])
        u = Usuario.objects.create_user("lector")
        AccesoRegional.objects.create(usuario=u, region=self.r, tipo=tipo)
        self.client.force_login(u)
        self.assertEqual(self.client.get(self.panel, **HOST).status_code, 200)
        self.assertEqual(self.client.get(self.panel+"?formato=pdf", **HOST).status_code, 403)
        self.assertEqual(self.client.get(reverse("plan_panel", args=[self.otro.pk]), **HOST).status_code, 403)
        self.assertEqual(self.client.post(self.revisar, {"revision": self.p.revision, "accion": "revisar",
                                                        "motivo": "No autorizado"}, **HOST).status_code, 403)

    def test_publicacion_versionada_con_estructura_congelada(self):
        self.publicar()
        anterior = self.p.plantilla
        self.client.force_login(self.jefe)
        url = reverse("plan_plantilla", args=[self.r.pk, anterior.pk])
        datos = {"revision": 1, "accion": "version", "motivo": "Nueva edición"}
        self.assertEqual(self.client.post(url, datos, **HOST).status_code, 302)
        nueva = Plantilla.objects.get(version=2)
        self.assertIsNone(nueva.publicada)
        self.assertEqual(nueva.lineas, anterior.lineas)
        self.assertEqual(self.client.post(url, dict(datos, accion="guardar"), **HOST).status_code, 400)
        self.assertEqual(self.client.post(url, dict(datos, accion="duplicar"), **HOST).status_code, 302)
        self.assertEqual(Plantilla.objects.count(), 3)
        self.p.refresh_from_db()
        self.assertEqual(self.p.plantilla_id, anterior.pk)

    def test_ejecucion_y_exportacion_numerica(self):
        from io import BytesIO
        from openpyxl import load_workbook
        self.publicar()
        self.mov("egreso", "15")
        self.paso("guardar", **self.linea("variable"))
        self.paso("enviar")
        self.paso("revisar")
        self.paso("aprobar", clave_actual="prueba")
        r = self.client.get(self.panel, **HOST)
        self.assertEqual(r.context["filas"][-1][-4:], [30, 30, 15, 15])
        excel = self.client.get(self.panel, {"formato": "excel"}, **HOST)
        hojas = load_workbook(BytesIO(excel.content), read_only=True).worksheets
        self.assertTrue(any(list(fila)[-4:] == [30, 30, 15, 15] for h in hojas for fila in h.values))
        self.assertEqual(self.client.get(self.panel, {"moneda": "VES"}, **HOST).context["filas"], [])
        self.assertEqual(self.client.get(self.panel, {"casa": [self.org.pk, self.org_b.pk]}, **HOST).status_code, 403)
        self.assertEqual(self.client.get(self.panel, {"casa": self.org_b.pk}, **HOST).status_code, 403)

    def test_sin_comparar_exige_una_casa_y_no_incluye_ejecucion(self):
        self.publicar()
        self.org_b.region = self.r
        self.org_b.save()
        tipo = TipoRegional.objects.create(region=self.r, nombre="Consulta", permisos=["presupuestos", "finanzas"])
        u = Usuario.objects.create_user("analista")
        AccesoRegional.objects.create(region=self.r, usuario=u, tipo=tipo)
        self.client.force_login(u)
        self.assertFalse(self.client.get(self.panel, **HOST).context["resumen"])
        self.assertEqual(self.client.get(self.panel, {"casa": [self.org.pk, self.org_b.pk]}, **HOST).status_code, 403)
        r = self.client.get(self.panel, {"casa": self.org.pk}, **HOST)
        self.assertEqual(len(r.context["resumen"]), 1)
        self.assertNotIn("Ejecutado", r.context["columnas"])

    def test_presupuesto_previo_y_permiso_independiente(self):
        self.p = Presupuesto.objects.create(organizacion=self.org, caja=self.caja,
                                           ejercicio=self.ejercicio, estado="aprobado")
        self.p.partidas.create(organizacion=self.org, concepto=self.c_egreso, monto_mensual=75)
        self.url = reverse("presupuestos:plan", args=[self.p.pk])
        self.revisar = reverse("plan_revision", args=[self.r.pk, self.p.pk])
        self.paso("modificar")
        self.paso("guardar", **self.linea())
        self.paso("enviar")
        self.paso("revisar")
        tipo = TipoRegional.objects.create(region=self.r, nombre="Aprobador",
                                          permisos=["presupuestos", "aprobar_plan"])
        u = Usuario.objects.create_user("aprobador", password="prueba")
        AccesoRegional.objects.create(usuario=u, region=self.r, tipo=tipo)
        self.client.force_login(u)
        datos = {"revision": self.p.revision, "accion": "aprobar", "motivo": "Cambio", "clave_actual": "prueba"}
        self.assertEqual(self.client.post(self.revisar, datos, **HOST).status_code, 403)
        self.assertEqual(self.p.partidas.get().monto_mensual, 75)
        tipo.permisos = ["presupuestos", "modificar_plan"]
        tipo.save()
        self.assertEqual(self.client.post(self.revisar, datos, **HOST).status_code, 302)
        self.assertEqual(self.p.partidas.get().monto_mensual, 100)

    def test_plantilla_selectiva_y_moneda(self):
        from .planes import asignar
        self.org_b.region = self.r
        self.org_b.save()
        k = str(self.partida.pk)
        url = reverse("plan_nueva", args=[self.r.pk])
        datos = {"nombre": "Selectiva", "desde": self.ejercicio.fecha_inicio, "hasta": self.ejercicio.fecha_fin,
                 "moneda": "VES", "revision": 0, "motivo": "Selección", "accion": "publicar",
                 "usar_"+k: "on", "codigo_"+k: "E1", "clave_actual": "prueba"}
        self.assertEqual(self.client.post(url, dict(datos, casas=[999999]), **HOST).status_code, 400)
        self.assertEqual(self.client.post(url, dict(datos, casas=[self.org.pk]), **HOST).status_code, 302)
        for casa, caja, ejercicio in [(self.org, self.caja, self.ejercicio),
                                      (self.org_b, self.caja_b, self.ejercicio_b)]:
            p = Presupuesto.objects.create(organizacion=casa, caja=caja, ejercicio=ejercicio, moneda="VES")
            asignar(p)
            self.assertEqual(bool(p.plantilla_id), casa == self.org)

    def test_invalidos_y_sin_duplicar_principal(self):
        from finanzas.models import Concepto
        hijo = Concepto.objects.create(organizacion=self.org, tipo="egreso", nombre="Detalle", padre=self.c_egreso)
        VinculoConcepto.objects.create(concepto=hijo, partida=self.partida, desde=self.ejercicio.fecha_inicio)
        self.publicar()
        self.paso("guardar", 400, **self.linea("fijo", "-1"))
        self.paso("guardar", 400, **dict(self.linea("extraordinario"),
                  **{f"mes_{self.c_egreso.pk}_{self.hoy.year}-03": "5"}))
        self.paso("guardar", 400, **dict(self.linea(), **{f"usar_{hijo.pk}": "on",
                  f"modo_{hijo.pk}": "fijo", f"monto_{hijo.pk}": "40"}))
        self.paso("enviar", 400)
        self.assertFalse(self.p.partidas.exists())

    def test_sin_region_variable_y_extraordinario(self):
        self.org.region = None
        self.org.save()
        p = Presupuesto.objects.create(organizacion=self.org, caja=self.caja, ejercicio=self.ejercicio)
        self.entrar("dir_a")
        for modo, esperado in (("variable", 20), ("extraordinario", 0)):
            r = self.client.post(reverse("presupuestos:editar", args=[p.pk]), self.linea(modo))
            self.assertEqual(r.status_code, 302)
            self.assertEqual(p.partidas.get().previsto(self.hoy.replace(month=2, day=1)), esperado)
        self.assertEqual(self.client.post(reverse("presupuestos:aprobar", args=[p.pk])).status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.estado, "aprobado")



class CarreraPlanTests(LibroMixin, TransactionTestCase):
    def test_dos_revisiones_solo_una_firma(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        from django.test import RequestFactory
        from .planes import transicion
        self.setUpTestData()
        region = Region.objects.create(nombre="R")
        self.org.region = region
        self.org.save()
        actor = Usuario.objects.create_user("revisor")
        AccesoRegional.objects.create(region=region, usuario=actor, responsable=True)
        p = Presupuesto.objects.create(organizacion=self.org, ejercicio=self.ejercicio,
                                       caja=self.caja, etapa="enviado")
        barrera = Barrier(2)

        def intento():
            request = RequestFactory().post("/", {"revision": 0, "accion": "revisar", "motivo": "Prueba"})
            request.user = actor
            try:
                barrera.wait(timeout=10)
                transicion(request, p.pk, region)
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = [pool.submit(intento) for _ in range(2)]
            self.assertEqual(sum(f.result(timeout=15) for f in resultados), 1)
        self.assertEqual(p.historial.count(), 1)
