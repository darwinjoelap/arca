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
                               "nombre": "Nuevo", "clave_actual": "prueba", "revision": 0,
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
        respuesta = self.client.post(url, {"usuario": "regional2", "activo": "on", "nombre": "Titular",
                                         "clave_actual": "prueba", "revision": 0, "anterior": 0}, **ADMIN)
        self.assertIn("no-store", respuesta["Cache-Control"])
        acceso = AccesoRegional.objects.get(region=self.s, responsable=True)
        self.assertContains(respuesta, "Hola, Titular.")
        self.assertContains(respuesta, "Acceso: https://arcadeo.app/")
        self.assertContains(respuesta, "Compartir por WhatsApp")
        self.assertContains(respuesta, self.s.titulo_responsable)
        self.client.force_login(acceso.usuario)
        self.assertEqual(self.client.get(self.url(self.c), **CENTRO).url, "/cuentas/password_change/")
        self.assertEqual(self.client.get("/cuentas/password_reset/", **CENTRO).status_code, 404)

    def test_tipo_sin_capacidad_de_delegar(self):
        url = f"/regional/{self.r.pk}/tipos/"
        self.client.post(url, {"nombre": "Lectura", "clave_actual": "prueba", "permisos": ["observar", "delegar"]}, **CENTRO)
        self.assertFalse(TipoRegional.objects.filter(nombre="Lectura").exists())
        self.client.post(url, {"nombre": "Lectura", "clave_actual": "prueba", "permisos": ["observar"]}, **CENTRO)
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
            crear_organizacion(nombre=f"Casa {i}", region=self.r, usuario_director=f"local{i}", clave="prueba")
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
                         {"tipo": self.tipo.pk, "responsable": "on", "is_superuser": "on",
                          "nombre": "Lector", "clave_actual": "prueba", "revision": 0}, **CENTRO)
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

    def datos_analisis(self):
        from cambio.models import TasaCambio
        from finanzas.models import Cuenta
        tasa = TasaCambio.objects.create(fecha=date(2025, 1, 1), valor=10, fuente="manual")
        for casa, monto, tipo in [(self.a, 10, "egreso"), (self.b, 30, "ingreso")]:
            caja = Caja.objects.create(organizacion=casa, nombre="Principal")
            cuenta = Cuenta.objects.create(organizacion=casa, caja=caja, nombre="Banco", moneda="USD",
                                           saldo_inicial=100)
            ej = Ejercicio.objects.create(organizacion=casa, nombre="2025", fecha_inicio=date(2025, 1, 1),
                                          fecha_fin=date(2025, 12, 31))
            for n in (1, 2, 3):
                Movimiento.objects.create(organizacion=casa, caja=caja, cuenta=cuenta, ejercicio=ej, tasa=tasa,
                    concepto=self.concepto if casa == self.a else None, descripcion="Prueba", numero_vale=n, monto=monto,
                    fecha=date(2025, n, 1), tipo=tipo, registrado_por=self.director.user)
            if casa == self.a:
                plan = Presupuesto.objects.create(organizacion=casa, caja=caja, ejercicio=ej, moneda="USD",
                                                  estado="aprobado", aprobado_por=self.director.user)
                PartidaPresupuestaria.objects.create(organizacion=casa, presupuesto=plan,
                                                      concepto=self.concepto, monto_mensual=8)
        vincular(self.director, self.concepto.pk, self.partida.pk, date(2025, 2, 1))

    def consultar(self, salida="", **kwargs):
        datos = {"region": self.r.pk, "periodo": "trimestre", "desde": "2025-01-01", **kwargs}
        return self.client.get("/regional/analisis/" + salida, datos, **CENTRO)

    def test_consolidado_y_subconjuntos(self):
        self.datos_analisis()
        r = self.consultar(casa=[self.a.pk, self.b.pk, self.a.pk])
        self.assertEqual(r.context["rep"].filas[-1].celdas[1:], [90, 30, 60, 260])
        self.assertEqual(self.consultar(casa=self.a.pk, moneda="VES").context["rep"].filas[-1].celdas[2], 300)
        self.assertEqual(len(self.consultar(informe="mensual").context["rep"].filas), 6)

    def test_conciliacion_regional(self):
        self.datos_analisis()
        for filtro, monto in [(0, 10), (self.partida.pk, 20)]:
            r = self.consultar(partida=filtro, concepto=self.concepto.pk, informe="ejecucion")
            self.assertEqual(r.context["rep"].filas[0].celdas[3:6], [monto*8/10, monto, monto*2/10])
        self.assertContains(self.consultar(informe="alertas"), "Exceso de gasto")

    def test_periodos_regionales(self):
        self.datos_analisis()
        for modo, total in [("mes", 10), ("anio", 30), ("rango", 20)]:
            r = self.consultar(periodo=modo, hasta="2025-02-28")
            self.assertEqual(r.context["rep"].filas[-1].celdas[2], total)
        self.assertEqual(self.consultar(periodo="ejercicio", ejercicio="2025-01-01/2025-12-31").status_code, 200)
        self.assertEqual(self.consultar(periodo="ejercicio", ejercicio="2024-01-01/2025-12-31").status_code, 400)

    def test_aislamiento_consolidado(self):
        for kw in ({"region": self.s.pk}, {"casa": [self.a.pk, self.c.pk]}, {"concepto": 999999}):
            self.assertEqual(self.consultar(**kw).status_code, 403)
        self.client.force_login(self.lector)
        self.tipo.permisos = ["observar", "finanzas", "estadisticas", "comparar", "reportes", "pdf"]
        self.tipo.save()
        self.assertEqual(self.consultar("pdf/").status_code, 200)
        self.assertEqual(self.consultar("excel/").status_code, 403)
        for informe in ["ejecucion", "movimientos", "alertas", "anticipos"]:
            self.assertEqual(self.consultar(informe=informe).status_code, 403)
        self.acceso.activo = False
        self.acceso.save()
        self.assertEqual(self.consultar("pdf/").status_code, 403)

    def test_inactiva_consolidado(self):
        self.datos_analisis()
        self.b.activa = False
        self.b.save()
        self.assertEqual(self.consultar().context["rep"].filas[-1].celdas[1], 0)
        self.assertEqual(self.consultar(casa=self.b.pk).status_code, 403)
        self.client.force_login(self.admin)
        r = self.client.get("/regional/analisis/", {"region": self.r.pk, "estado": "todas",
            "desde": "2025-01-01", "hasta": "2025-03-31"}, **ADMIN)
        self.assertEqual(r.context["rep"].filas[-1].celdas[1:], [90, 30, 60, 70])

    def test_descargas_consolidadas(self):
        from io import BytesIO
        from openpyxl import load_workbook
        self.datos_analisis()
        self.a.nombre = "=1+1"
        self.a.save()
        libro = load_workbook(BytesIO(self.consultar("excel/").content))
        self.assertFalse(any(c.data_type == "f" for fila in libro.active for c in fila))
        self.assertEqual(libro.active["D8"].value, 60)
        self.assertTrue(self.consultar("pdf/", informe="ejecucion").content.startswith(b"%PDF"))

    def test_alertas_catalogo_y_anticipo(self):
        from finanzas.models import Anticipo
        self.datos_analisis()
        m = Movimiento.objects.filter(organizacion=self.a).first()
        Anticipo.objects.create(organizacion=self.a, cuenta=m.cuenta, monto=m.monto, entrega=m, tercero="Persona de prueba",
                                entregado_por=self.director.user, motivo="Prueba")
        r = self.consultar(informe="alertas")
        self.assertContains(r, "Sin asociación al cierre")
        self.assertContains(r, "Anticipos pendientes")
        self.assertContains(r, "Análisis financiero")
        self.assertEqual(len(self.consultar(informe="anticipos").context["rep"].filas), 1)
        self.assertTrue(self.consultar("pdf/", informe="anticipos").content.startswith(b"%PDF"))
        self.assertTrue(self.consultar("excel/", informe="anticipos").content.startswith(b"PK"))

    def test_cambio_intermensual_y_detalle(self):
        self.datos_analisis()
        r = self.consultar(informe="comparacion")
        self.assertEqual(len(r.context["rep"].filas), 4)
        self.assertEqual(r.context["rep"].filas[0].celdas[-1], 0)
        r = self.consultar(informe="movimientos", partida=self.partida.pk)
        self.assertEqual(len(r.context["rep"].filas), 2)
        self.assertEqual(self.client.post("/regional/analisis/", **CENTRO).status_code, 405)

    def test_cambio_intramensual_no_prorratea(self):
        self.datos_analisis()
        otra = PartidaRegional.objects.create(region=self.r, nombre="Otra", tipo="egreso", moneda="USD")
        vincular(self.director, self.concepto.pk, otra.pk, date(2025, 3, 15))
        r = self.consultar(informe="ejecucion", casa=self.a.pk)
        self.assertContains(r, "Cambio intramensual")
        self.assertEqual(r.context["rep"].filas[-1].celdas[3:], [24, 30, None, None])

    def test_coste_consulta_regional(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.datos_analisis()
        self.consultar()
        with CaptureQueriesContext(connection) as una:
            self.consultar(casa=self.a.pk)
        with CaptureQueriesContext(connection) as varias:
            self.consultar()
        self.assertLessEqual(len(varias), len(una))

    def test_denegar_formato_y_host(self):
        self.client.force_login(self.lector)
        self.tipo.permisos = ["observar", "finanzas", "estadisticas", "comparar", "reportes", "excel"]
        self.tipo.save()
        self.assertEqual(self.consultar("pdf/").status_code, 403)
        self.assertEqual(self.consultar("excel/").status_code, 200)
        self.assertEqual(self.client.get("/regional/analisis/", {"region": self.r.pk}, **ADMIN).status_code, 403)
        for permiso in ("comparar", "estadisticas", "observar", "finanzas", "reportes"):
            self.tipo.permisos.remove(permiso)
            self.tipo.save()
            self.assertEqual(self.consultar("excel/").status_code, 403)
            self.tipo.permisos.append(permiso)

    def test_intervalos_libres_y_grafico(self):
        self.datos_analisis()
        filtros = dict(informe="intervalos", otro_desde="2025-01-01", otro_hasta="2025-01-31")
        r = self.consultar(**filtros)
        self.assertEqual(r.context["rep"].filas[-1].celdas[1:], [30, 10, 20, 90, 30, 60, 40])
        self.assertTrue(self.consultar("pdf/", **filtros).content.startswith(b"%PDF"))
        self.assertContains(self.consultar(informe="mensual"), "2025-01")
        self.assertEqual(self.consultar(otro_desde="2025-02-01", otro_hasta="2025-01-01").status_code, 400)
