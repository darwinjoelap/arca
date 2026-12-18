from datetime import date

from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings

from core.models import RegistroAuditoria, Usuario
from finanzas.models import Caja, Concepto, Movimiento
from organizaciones.models import Ejercicio, Organizacion
from organizaciones.services import crear_organizacion, validar_enlace
from presupuestos.models import PartidaPresupuestaria, Presupuesto
from .models import AccesoRegional, AccesoTecnico, PartidaRegional, Region, TipoRegional, VinculoConcepto
from .services import comparar, vincular

CENTRO = {"HTTP_HOST": "arcadeo.app"}
ADMIN = {"HTTP_HOST": "admin.arcadeo.app"}
CASA = {"HTTP_HOST": "primera.arcadeo.app"}


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class JerarquiaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.r = Region.objects.create(nombre="Norte")
        cls.s = Region.objects.create(nombre="Sur")
        cls.a, cls.director, _ = crear_organizacion(
            nombre="Primera", usuario_director="local", clave="prueba", region=cls.r)
        cls.director.user.debe_cambiar_clave = False
        cls.director.user.save()
        cls.b = Organizacion.objects.create(nombre="Segunda", slug="segunda", region=cls.r)
        cls.c = Organizacion.objects.create(nombre="Tercera", slug="tercera", region=cls.s)
        cls.jefe = Usuario.objects.create_user("responsable", password="prueba")
        cls.admin = Usuario.objects.create_superuser("soporte", password="prueba")
        cls.lector = Usuario.objects.create_user("lector", password="prueba")
        cls.tipo = TipoRegional.objects.create(region=cls.r, nombre="Consulta", permisos=["observar", "movimientos"])
        cls.acceso = AccesoRegional.objects.create(usuario=cls.lector, region=cls.r, tipo=cls.tipo)
        AccesoRegional.objects.create(usuario=cls.jefe, region=cls.r, responsable=True)
        cls.concepto = Concepto.objects.create(organizacion=cls.a, nombre="Material", tipo="egreso")
        cls.partida = PartidaRegional.objects.create(region=cls.r, nombre="Material", tipo="egreso", moneda="USD")

    def setUp(self):
        self.client.force_login(self.jefe)

    def url(self, casa, seccion="movimientos"):
        return f"/regional/casas/{casa.pk}/{seccion}/"

    def test_alcance(self):
        for casa, estado in [(self.a, 200), (self.b, 200), (self.c, 403)]:
            self.assertEqual(self.client.get(self.url(casa), **CENTRO).status_code, estado)

    def test_sin_region(self):
        self.a.region = None
        self.a.save()
        self.assertEqual(self.client.get(self.url(self.a), **CENTRO).status_code, 403)

    def test_consultas(self):
        for nombre in ("cuentas", "presupuestos", "partidas", "inventario", "personales", "arqueos", "cuotas", "anticipos"):
            self.assertEqual(self.client.get(self.url(self.a, nombre), **CENTRO).status_code, 200)

    def test_solo_lectura(self):
        for metodo in ("post", "put", "delete", "patch"):
            self.assertEqual(getattr(self.client, metodo)(self.url(self.a), **CENTRO).status_code, 405)
        self.assertEqual(self.client.post("/sync/movimiento/", **CENTRO).status_code, 404)
        self.assertEqual(self.client.get("/", **CASA).status_code, 403)

    def test_delegacion_y_revocacion(self):
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.url(self.a), **CENTRO).status_code, 200)
        self.assertEqual(self.client.get(self.url(self.a, "personales"), **CENTRO).status_code, 403)
        self.tipo.permisos = ["observar"]
        self.tipo.save()
        self.assertEqual(self.client.get(self.url(self.a), **CENTRO).status_code, 403)
        self.acceso.activo = False
        self.acceso.save()
        self.assertEqual(self.client.get("/regional/", **CENTRO).status_code, 403)

    def test_no_elevar(self):
        self.client.force_login(self.lector)
        for recurso in ("responsables", "tipos", "usuarios", "catalogo"):
            self.assertEqual(self.client.post(f"/regional/{self.r.pk}/{recurso}/", **CENTRO).status_code, 403)

    def test_alta_regional(self):
        url = f"/regional/{self.r.pk}/usuarios/"
        self.client.post(url, {"usuario": "nuevo", "tipo": self.tipo.pk, "activo": "on",
                               "is_superuser": "on", "responsable": "on", "region": self.s.pk}, **CENTRO)
        acceso = AccesoRegional.objects.get(usuario__username="nuevo")
        self.assertFalse(acceso.responsable or acceso.usuario.is_superuser)
        self.assertTrue(acceso.usuario.debe_cambiar_clave)
        self.assertEqual(acceso.region, self.r)
        self.assertEqual(self.client.post(f"/regional/{self.s.pk}/usuarios/", **CENTRO).status_code, 403)

    def test_tipo_ajeno(self):
        otro = TipoRegional.objects.create(region=self.s, nombre="Otro")
        self.client.post(f"/regional/{self.r.pk}/usuarios/{self.acceso.pk}/", {"tipo": otro.pk}, **CENTRO)
        self.acceso.refresh_from_db()
        self.assertEqual(self.acceso.tipo, self.tipo)

    def test_catalogo(self):
        url = f"/regional/{self.r.pk}/catalogo/"
        datos = {"nombre": "Servicios", "tipo": "egreso", "moneda": "USD", "casas": [self.c.pk], "activa": "on"}
        self.client.post(url, datos, **CENTRO)
        self.assertFalse(PartidaRegional.objects.filter(nombre="Servicios").exists())
        datos["casas"] = [self.a.pk]
        self.client.post(url, datos, **CENTRO)
        self.assertTrue(PartidaRegional.objects.filter(nombre="Servicios", casas=self.a).exists())

    def test_adopcion_local(self):
        self.client.force_login(self.director.user)
        url = f"/organizacion/catalogo/{self.concepto.pk}/{self.partida.pk}/"
        self.assertEqual(self.client.post(url, **CASA).status_code, 204)
        self.assertEqual(self.client.post(url, **CASA).status_code, 400)
        self.assertEqual(VinculoConcepto.objects.count(), 1)
        self.assertEqual(Concepto.objects.count(), 1)
        self.assertFalse(PartidaPresupuestaria.objects.exists())

    def test_catalogo_restringido(self):
        self.partida.todas = False
        self.partida.save()
        self.partida.casas.add(self.b)
        with self.assertRaises(ValidationError):
            vincular(self.director, self.concepto.pk, self.partida.pk)
        self.partida.activa = False
        self.partida.save()
        self.assertFalse(VinculoConcepto.objects.exists())

    def test_comparacion(self):
        hoy = date.today()
        self.assertEqual(len(comparar(self.jefe, self.r.pk, [self.a.pk, self.a.pk], hoy, hoy, "USD")), 1)
        with self.assertRaises(PermissionDenied):
            comparar(self.jefe, self.r.pk, [self.c.pk], hoy, hoy, "USD")

    def test_informes(self):
        for formato in ("excel", "pdf"):
            url = self.url(self.a, "informe/" + formato) + "?desde=2026-01-01&hasta=2026-02-01"
            self.client.force_login(self.jefe)
            self.assertEqual(self.client.get(url, **CENTRO).status_code, 200)
            self.client.force_login(self.lector)
            self.assertEqual(self.client.get(url, **CENTRO).status_code, 403)

    def test_soporte(self):
        self.client.force_login(self.admin)
        antes = RegistroAuditoria.objects.count()
        self.assertEqual(self.client.get(self.url(self.c), **ADMIN).status_code, 200)
        self.assertEqual(self.client.post(self.url(self.c), **ADMIN).status_code, 405)
        self.assertEqual(AccesoTecnico.objects.get().casa_id, self.c.pk)
        self.assertEqual(RegistroAuditoria.objects.count(), antes)
        self.assertFalse(RegistroAuditoria.objects.filter(organizacion=self.c).exists())
        for modelo in (Movimiento, Presupuesto, RegistroAuditoria):
            self.assertFalse(admin.site.is_registered(modelo))

    def test_subdominio(self):
        self.client.logout()
        self.assertEqual(self.client.get("/", **CASA).url, "/primera/")
        self.assertEqual(self.client.get("/segunda/", **CASA).status_code, 404)
        self.assertEqual(self.client.get("/manifest/segunda.webmanifest", **CASA).status_code, 404)
        self.assertEqual(self.client.get("/manifest/primera.webmanifest", **CASA).status_code, 200)
        self.assertEqual(self.client.post("/primera/", {"username": "local", "password": "prueba"}, **CASA).status_code, 302)
        self.assertEqual(self.client.get("/", **CASA).status_code, 200)
        self.assertEqual(self.client.get("/", HTTP_HOST="segunda.arcadeo.app").status_code, 403)
        sesion = self.client.session
        sesion["organizacion_id"] = self.c.pk
        sesion.save()
        self.assertEqual(self.client.get("/", **CASA).status_code, 403)

    def test_reservados(self):
        for slug in ("admin", "api", "www", "regional"):
            with self.assertRaises(ValidationError):
                validar_enlace(slug)
        for host in ("otra.arcadeo.app", "www.arcadeo.app", "a.b.arcadeo.app"):
            self.assertEqual(self.client.get("/", HTTP_HOST=host).status_code, 404)

    def test_suspension(self):
        self.a.activa = False
        self.a.save()
        self.assertEqual(self.client.get(self.url(self.a), **CENTRO).status_code, 403)
        self.assertEqual(self.client.get("/", **CASA).status_code, 403)

    def test_login_separado(self):
        self.client.logout()
        for host, nombre in ((ADMIN, "responsable"), (CENTRO, "soporte")):
            r = self.client.post("/cuentas/login/", {"username": nombre, "password": "prueba"}, **host)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("_auth_user_id", self.client.session)
        self.client.post("/cuentas/login/", {"username": "responsable", "password": "prueba"}, **CENTRO)
        self.assertContains(self.client.get("/regional/", **CENTRO), "Supervisión regional")
        self.assertEqual(self.client.get("/regional/", **ADMIN).status_code, 403)
        self.assertEqual(self.client.get("/admin/", **CENTRO).status_code, 404)

    def test_responsable_y_clave_temporal(self):
        self.client.force_login(self.admin)
        url = f"/regional/{self.s.pk}/responsables/"
        respuesta = self.client.post(url, {"usuario": "regional2", "activo": "on"}, **ADMIN)
        self.assertIn("no-store", respuesta["Cache-Control"])
        acceso = AccesoRegional.objects.get(region=self.s, responsable=True)
        self.client.force_login(acceso.usuario)
        self.assertEqual(self.client.get(self.url(self.c), **CENTRO).url, "/cuentas/password_change/")
        self.assertEqual(self.client.get("/cuentas/password_reset/", **CENTRO).status_code, 404)

    def test_tipo_sin_capacidad_de_delegar(self):
        url = f"/regional/{self.r.pk}/tipos/"
        self.client.post(url, {"nombre": "Lectura", "permisos": ["observar", "delegar"]}, **CENTRO)
        self.assertFalse(TipoRegional.objects.filter(nombre="Lectura").exists())
        self.client.post(url, {"nombre": "Lectura", "permisos": ["observar"]}, **CENTRO)
        self.assertEqual(TipoRegional.objects.get(nombre="Lectura").permisos, ["observar"])

    def test_catalogo_no_permite_reasignar_historico(self):
        from django.http import Http404
        self.partida.activa = False
        self.partida.save()
        with self.assertRaises(Http404):
            vincular(self.director, self.concepto.pk, self.partida.pk)
        self.assertFalse(VinculoConcepto.objects.exists())

    def test_exportacion_ajena_y_formula(self):
        from io import BytesIO
        from openpyxl import load_workbook
        self.a.nombre = "=1+2"
        self.a.save()
        sufijo = "?desde=2026-01-01&hasta=2026-01-10"
        for formato in ("pdf", "excel"):
            self.assertEqual(self.client.get(self.url(self.c, "informe/" + formato) + sufijo, **CENTRO).status_code, 403)
        respuesta = self.client.get(self.url(self.a, "informe/excel") + sufijo, **CENTRO)
        celda = load_workbook(BytesIO(respuesta.content)).active["A1"]
        self.assertEqual((celda.value, celda.data_type), ("=1+2", "s"))

    def test_admin_sin_modelos_operativos(self):
        self.client.force_login(self.admin)
        for ruta in ("finanzas/movimiento", "presupuestos/presupuesto", "core/registroauditoria",
                     "organizaciones/membresia", "organizaciones/ejercicio"):
            self.assertEqual(self.client.get("/admin/" + ruta + "/", **ADMIN).status_code, 404)
        self.assertContains(self.client.get("/regional/", **ADMIN), "Administración general")

    def test_revocar_membresia_local(self):
        self.client.force_login(self.director.user)
        self.director.activa = False
        self.director.save()
        self.assertEqual(self.client.get("/", **CASA).status_code, 403)

    def test_presupuesto_aprobado_intacto(self):
        caja = Caja.objects.create(organizacion=self.a, nombre="Principal")
        ejercicio = Ejercicio.objects.create(organizacion=self.a, nombre="2026",
                                             fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31))
        presupuesto = Presupuesto.objects.create(organizacion=self.a, caja=caja, ejercicio=ejercicio,
                                                  estado="aprobado", aprobado_por=self.director.user)
        linea = PartidaPresupuestaria.objects.create(organizacion=self.a, presupuesto=presupuesto,
                                                    concepto=self.concepto, monto_mensual=91)
        antes = PartidaPresupuestaria.objects.values().get(pk=linea.pk)
        vincular(self.director, self.concepto.pk, self.partida.pk)
        self.partida.referencia = 250
        self.partida.activa = False
        self.partida.save()
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.estado, "aprobado")
        self.assertEqual(PartidaPresupuestaria.objects.values().get(pk=linea.pk), antes)
        self.assertEqual(VinculoConcepto.objects.get().partida_id, self.partida.pk)

    def test_directorio_y_filtros(self):
        respuesta = self.client.get("/regional/", **CENTRO)
        self.assertContains(respuesta, "Directorio de casas")
        self.assertContains(respuesta, "Primera")
        self.assertContains(respuesta, "Segunda")
        self.assertNotContains(respuesta, "Tercera")
        self.assertEqual(respuesta.context["usuarios"], 1)
        self.assertNotContains(self.client.get("/regional/?q=prim", **CENTRO), "Segunda")
        self.assertEqual(self.client.get(f"/regional/?region={self.s.pk}", **CENTRO).status_code, 404)
        self.assertEqual(self.client.get("/regional/?moneda=XXX", **CENTRO).status_code, 400)

    def test_paginacion_y_estado(self):
        self.b.activa = False
        self.b.save()
        for i in range(10):
            Organizacion.objects.create(nombre=f"Nueva {i}", slug=f"nueva-{i}", region=self.r)
        r = self.client.get("/regional/?estado=activa&orden=desc", **CENTRO)
        self.assertEqual(len(r.context["pagina"]), 9)
        self.assertContains(r, "estado=activa&amp;orden=desc&amp;pagina=2")
        r = self.client.get("/regional/?estado=inactiva", **CENTRO)
        self.assertContains(r, "Segunda")
        self.assertNotContains(r, "Ver casa")

    def test_directorio_consultas_acotadas(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as pocas:
            self.client.get("/regional/", **CENTRO)
        for i in range(6):
            crear_organizacion(nombre=f"Casa {i}", region=self.r, usuario_director="local", clave="prueba")
        with CaptureQueriesContext(connection) as muchas:
            self.client.get("/regional/", **CENTRO)
        self.assertLessEqual(len(muchas), len(pocas) + 1)

    def test_menu_delegado(self):
        self.client.force_login(self.lector)
        r = self.client.get(self.url(self.a, "resumen"), **CENTRO)
        self.assertContains(r, "Movimientos")
        for texto in ("Cuentas personales", "Presupuestos", "Reportes", "Equipo", "Catálogo"):
            self.assertNotContains(r, texto)
        self.assertEqual(self.client.get(self.url(self.a, "reportes"), **CENTRO).status_code, 403)
        self.tipo.permisos = ["finanzas"]
        self.tipo.save()
        self.assertNotContains(self.client.get("/regional/", **CENTRO), "Primera")
        self.assertEqual(self.client.get(self.url(self.a, "resumen"), **CENTRO).status_code, 403)

    def test_soporte_personales_privados(self):
        self.client.force_login(self.admin)
        antes = RegistroAuditoria.objects.count()
        url = self.url(self.c, "personales")
        self.assertContains(self.client.get(url, **ADMIN), "Modo observador")
        self.assertEqual(self.client.post(url, **ADMIN).status_code, 405)
        self.assertEqual(RegistroAuditoria.objects.count(), antes)
        self.assertTrue(AccesoTecnico.objects.filter(actor_id=self.admin.pk, casa_id=self.c.pk,
                                                    accion__contains="personales").exists())

    def test_objetos_de_otra_casa(self):
        self.assertEqual(self.client.get(self.url(self.b) + f"?concepto={self.concepto.pk}", **CENTRO).status_code, 404)
        self.assertEqual(self.client.get(self.url(self.a) + "?ejercicio=999", **CENTRO).status_code, 404)
        self.assertEqual(self.client.get(self.url(self.a) + "?desde=2026-05-01&hasta=2026-01-01", **CENTRO).status_code, 400)

    def test_formulario_usuarios_y_tipo(self):
        url = f"/regional/{self.r.pk}/tipos/{self.tipo.pk}/"
        r = self.client.get(url, **CENTRO)
        self.assertContains(r, "Abrir casas en modo de lectura")
        self.assertContains(r, 'value="observar" checked')
        self.client.post(f"/regional/{self.r.pk}/usuarios/{self.acceso.pk}/",
                         {"tipo": self.tipo.pk, "responsable": "on", "is_superuser": "on"}, **CENTRO)
        self.acceso.refresh_from_db()
        self.assertFalse(self.acceso.activo or self.acceso.responsable or self.acceso.usuario.is_superuser)

    def test_adopcion_concepto_nuevo(self):
        self.client.force_login(self.director.user)
        url = "/organizacion/catalogo/"
        self.assertContains(self.client.get(url, **CASA), "Material")
        datos = {"partida": self.partida.pk, "nuevo": "Papelería", "desde": "2023-03-01"}
        self.assertEqual(self.client.post(url, datos, **CASA).status_code, 302)
        v = VinculoConcepto.objects.get()
        self.assertEqual(v.desde, date(2023, 3, 1))
        self.assertEqual(v.concepto.organizacion, self.a)
        self.assertEqual(v.concepto.tipo, "egreso")
        self.assertContains(self.client.post(url, datos, **CASA), "Ya existe")
        self.assertEqual(VinculoConcepto.objects.count(), 1)
        self.assertFalse(PartidaPresupuestaria.objects.exists())
        self.client.force_login(self.jefe)
        self.assertContains(self.client.get(f"/regional/{self.r.pk}/catalogo/", **CENTRO), "Primera")

    def test_adopcion_rechaza_ajenos(self):
        otra = PartidaRegional.objects.create(region=self.s, tipo="egreso", nombre="Otra", moneda="USD")
        self.client.force_login(self.director.user)
        self.client.post("/organizacion/catalogo/", {"partida": otra.pk, "nuevo": "Ajeno", "desde": "2025-01-01"}, **CASA)
        self.assertFalse(Concepto.objects.filter(nombre="Ajeno").exists())
        self.assertFalse(VinculoConcepto.objects.exists())

    def test_vigencias_y_clasificacion(self):
        from cambio.models import TasaCambio
        from finanzas.models import Cuenta
        from .services import clasificar
        caja = Caja.objects.create(organizacion=self.a, nombre="Principal")
        cuenta = Cuenta.objects.create(organizacion=self.a, caja=caja, nombre="Banco", moneda="USD")
        ej = Ejercicio.objects.create(organizacion=self.a, nombre="2025", fecha_inicio=date(2025,1,1), fecha_fin=date(2025,12,31))
        tasa = TasaCambio.objects.create(fecha=date(2025,1,1), valor=10, fuente="manual")
        for n in (1, 2, 3):
            Movimiento.objects.create(organizacion=self.a, caja=caja, cuenta=cuenta, ejercicio=ej, tasa=tasa,
                                      concepto=self.concepto, numero_vale=n, monto=tasa.valor, fecha=date(2025,n,1),
                                      tipo="egreso", registrado_por=self.director.user)
        antes = list(Movimiento.objects.order_by("pk").values())
        otra = PartidaRegional.objects.create(region=self.r, nombre="Segunda", tipo="egreso", moneda="USD")
        vincular(self.director, self.concepto.pk, otra.pk, date(2025,3,1))
        vincular(self.director, self.concepto.pk, self.partida.pk, date(2025,2,1))
        for fecha in (date(2025,2,1), date(2025,2,15)):
            with self.assertRaises(ValidationError):
                vincular(self.director, self.concepto.pk, self.partida.pk, fecha)
        clasificados = clasificar(Movimiento.objects.all(), self.a).order_by("fecha")
        self.assertEqual(list(clasificados.values_list("partida_regional", flat=True)), [None, self.partida.pk, otra.pk])
        self.assertEqual(list(Movimiento.objects.order_by("pk").values()), antes)
        r = self.client.get("/regional/?desde=2025-01-01&hasta=2025-03-01&moneda=VES", **CENTRO)
        self.assertEqual(r.context["egresos"], 300)
        self.assertIsNone(r.context.get("saldo"))
        self.assertEqual(self.client.get("/regional/", **CENTRO).context["saldo"], -30)

    def test_reportes_y_permisos_por_formato(self):
        self.tipo.permisos = ["observar", "finanzas", "reportes", "pdf"]
        self.tipo.save()
        self.client.force_login(self.lector)
        r = self.client.get(self.url(self.a, "reportes"), **CENTRO)
        self.assertContains(r, "Descargar PDF")
        self.assertNotContains(r, "Descargar Excel")
        self.assertEqual(self.client.get(self.url(self.a, "informe/excel"), **CENTRO).status_code, 403)

    def test_consulta_personal_por_miembro(self):
        self.client.force_login(self.admin)
        url = self.url(self.a, "personales") + f"?miembro={self.director.pk}"
        self.assertContains(self.client.get(url, **ADMIN), "Saldo personal actual")
        otro = self.url(self.b, "personales") + f"?miembro={self.director.pk}"
        self.assertEqual(self.client.get(otro, **ADMIN).status_code, 404)

    def test_asociacion_director_sin_editar_presupuesto(self):
        self.client.force_login(self.director.user)
        r = self.client.post("/organizacion/catalogo/", {"partida": self.partida.pk,
                             "concepto": self.concepto.pk, "desde": "2022-03-01"}, **CASA)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(VinculoConcepto.objects.get().desde, date(2022, 3, 1))
        self.assertEqual(Concepto.objects.count(), 1)
        self.assertFalse(Presupuesto.objects.exists())

    def test_catalogo_sin_delegacion_administrativa(self):
        self.tipo.permisos = ["catalogo"]
        self.tipo.save()
        self.client.force_login(self.lector)
        ruta = f"/regional/{self.r.pk}/catalogo/"
        self.assertContains(self.client.get(ruta, **CENTRO), "Catálogo de partidas")
        self.assertEqual(self.client.get(self.url(self.a), **CENTRO).status_code, 403)
        self.assertEqual(self.client.get(f"/regional/{self.r.pk}/usuarios/", **CENTRO).status_code, 403)
