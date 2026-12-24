import io
import json
import time
import uuid
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.inspeccion import RUTAS
from core.pase_inspeccion import CANJE, ORIGEN, PANEL
from core.models import Usuario
from finanzas.models import Arqueo, Movimiento
from finanzas.tests import CLAVE, LibroMixin
from personal.models import MovimientoPersonal
from regiones.mfa import codigo, llave
from regiones.models import AccesoRegional, AccesoTecnico, Factor, Region

ADMIN = "admin.arcadeo.app"
ANTERIOR = "arca.up.railway.app"
API = "/sync/api/movimiento/"


class ClienteCasa(Client):
    def request(self, **request):
        request["wsgi.url_scheme"] = "https"
        return super().request(**request)


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", ANTERIOR, "healthcheck.railway.app"],
                   MANTENIMIENTO="cerrado", VERIFICADORES=[], PILOTO=[])
class MantenimientoTests(LibroMixin, TestCase):
    def setUp(self):
        self.host = self.org.slug + ".arcadeo.app"
        self.otro = self.org_b.slug + ".arcadeo.app"
        self.piloto = [f"{self.org.slug}:{self.director.user_id}"]
        self.datos = dict(self.datos_form(), tipo="egreso", _offline=True,
                          _usuario=str(self.director.user_id), _organizacion=str(self.org.pk))

    def enviar(self, host):
        return self.client.post(API, data=json.dumps(self.datos), content_type="application/json", HTTP_HOST=host)

    def pausa(self, r):
        self.assertEqual(r.status_code, 503)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertIn("Retry-After", r)
        self.assertNotIn("Location", r)

    def test_cierre_sin_consultar_sesion_fuera_del_perimetro_de_inspeccion(self):
        self.client.force_login(self.director.user)
        for host in (self.host, self.otro):
            for ruta in ("/", "/libro/", "/personal/", "/reportes/"):
                self.pausa(self.client.get(ruta, HTTP_HOST=host))
        with self.assertNumQueries(0):
            for host in (self.host, self.otro, ADMIN, ANTERIOR, "arcadeo.app"):
                for ruta in ("/", "/admin/", "/regional/", "/libro/", "/personal/", "/sw.js",
                             f"/manifest/{self.org.slug}.webmanifest", "/reportes/", "/plataforma/"):
                    if host not in (self.host, self.otro) or ruta not in ("/", "/libro/", "/personal/", "/reportes/"):
                        self.pausa(self.client.get(ruta, HTTP_HOST=host))
                    self.pausa(self.client.post(ruta, {}, HTTP_HOST=host, HTTP_HX_REQUEST="true"))
                r = self.enviar(host)
                self.pausa(r)
                self.assertEqual(r.json()["codigo"], "mantenimiento")
                self.assertNotIn("resultado", r.json())
        self.assertFalse(Movimiento.objects.exists())
        self.assertFalse(MovimientoPersonal.objects.exists())

    def operador(self):
        # Las secuencias no se reinician entre TestCase.
        return Usuario.objects.get_or_create(pk=1, defaults={
            "username": "inspector", "is_superuser": True, "is_staff": True,
            "debe_cambiar_clave": False})[0]

    def autenticar(self, operador, host=None):
        Factor.objects.get_or_create(usuario=operador, defaults={"cifrado": llave().encrypt(b"a" * 20)})
        self.central = Client()
        self.central.force_login(operador)
        session = self.central.session
        session["segundo_factor"] = [operador.pk, operador.version_sesion]
        session["mfa_admin_en"] = int(time.time())
        session.save()
        if operador.pk != 1:
            self.pausa(self.central.get(PANEL, secure=True, HTTP_HOST=ADMIN))
            self.client = self.central
            return
        self.client = self.canjear(host or self.host)

    def canjear(self, host):
        destino = ClienteCasa()
        headers = dict(HTTP_HOST=host, HTTP_ORIGIN=ORIGEN)
        reto = destino.get(CANJE, **headers).json()["reto"]
        r = self.central.post(PANEL, {"destino": host, "reto": reto}, secure=True,
                              HTTP_HOST=ADMIN, HTTP_ORIGIN=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(destino.post(CANJE, r.json(), **headers).status_code, 204)
        return destino

    def test_inspeccion_superadmin_mfa_es_solo_lectura_y_por_casa(self):
        operador = self.operador()
        self.assertEqual(operador.pk, 1)
        self.assertTrue(operador.is_superuser and operador.is_active)
        operador.debe_cambiar_clave = False
        operador.save(update_fields=["debe_cambiar_clave"])
        for casa, slug in ((self.org, "arenales"), (self.org_b, "trinitarias")):
            casa.slug = slug
            casa.save(update_fields=["slug"])
            host = casa.slug + ".arcadeo.app"
            self.autenticar(operador, host)
            self.assertEqual(self.client.get("/", HTTP_HOST=host).status_code, 200)
            self.assertEqual(self.client.get("/libro/", HTTP_HOST=host).status_code, 200)
            cuenta = casa.membresias.get(es_dueno=True)
            response = self.client.get(f"/personal/miembros/{cuenta.pk}/", HTTP_HOST=host)
            self.assertContains(response, cuenta.nombre)
            self.assertTrue(AccesoTecnico.objects.filter(actor_id=1, casa_id=casa.pk,
                            accion__contains="personal:cuenta_de_miembro").exists())
            antes = (Movimiento.objects.count(), MovimientoPersonal.objects.count())
            for method in ("post", "put", "patch", "delete"):
                self.assertEqual(getattr(self.client, method)("/libro/", {}, HTTP_HOST=host).status_code, 503)
            self.pausa(self.client.post(API, data=json.dumps(self.datos), content_type="application/json", HTTP_HOST=host))
            self.assertEqual((Movimiento.objects.count(), MovimientoPersonal.objects.count()), antes)

    def test_excepcion_exige_factor_y_usuario_exacto(self):
        operador = self.operador()
        self.client.force_login(operador)
        self.pausa(self.client.get("/", HTTP_HOST=self.host))
        self.autenticar(operador)
        session = self.central.session
        session["segundo_factor"] = [1, operador.version_sesion + 1]
        session.save()
        self.pausa(self.client.get("/", HTTP_HOST=self.host))
        self.autenticar(operador)
        Factor.objects.filter(usuario=operador).delete()
        self.pausa(self.client.get("/", HTTP_HOST=self.host))
        self.autenticar(operador)
        Usuario.objects.filter(pk=1).update(version_sesion=operador.version_sesion + 1)
        self.pausa(self.client.get("/", HTTP_HOST=self.host))

    def test_otros_perfiles_con_factor_y_revocacion(self):
        operador = self.operador()
        otro = Usuario.objects.create_superuser("otro", password=CLAVE, debe_cambiar_clave=False)
        delegado = Usuario.objects.create_user("regional", password=CLAVE, debe_cambiar_clave=False)
        AccesoRegional.objects.create(region=Region.objects.create(nombre="Prueba"), usuario=delegado,
                                      responsable=True)
        for u in (otro, delegado, self.director.user, self.residente.user):
            self.autenticar(u)
            self.pausa(self.client.get("/libro/", HTTP_HOST=self.host))
        self.autenticar(operador)
        for cambios in ({"is_superuser": False}, {"is_superuser": True, "is_active": False}):
            Usuario.objects.filter(pk=1).update(**cambios)
            self.pausa(self.client.get("/", HTTP_HOST=self.host))

    def test_mfa_verificado_por_el_servicio_y_revocado_en_sesion(self):
        operador = self.operador()
        semilla = b"s" * 20
        Factor.objects.create(usuario=operador, cifrado=llave().encrypt(semilla))
        self.client.force_login(operador)
        self.pausa(self.client.get("/", HTTP_HOST=self.host))
        with self.settings(MANTENIMIENTO="verificacion", VERIFICADORES=["1"]):
            r = self.client.post("/cuentas/mfa/", {"accion": "verificar",
                                 "codigo": codigo(semilla, int(time.time()) // 30)}, HTTP_HOST=ADMIN, secure=True)
            self.assertEqual(r.status_code, 302)
        self.central = self.client
        self.client = self.canjear(self.host)
        self.assertEqual(self.client.get("/", HTTP_HOST=self.host).status_code, 200)
        self.pausa(Client().get("/", HTTP_HOST=self.host))
        Usuario.objects.filter(pk=1).update(is_active=False)
        self.pausa(self.client.get("/", HTTP_HOST=self.host))

    def test_transferencia_solo_expone_historial_de_las_casas_participantes(self):
        from decimal import Decimal
        from finanzas.transferencias import enviar, resolver
        from organizaciones.services import crear_organizacion

        region = Region.objects.create(nombre="Región de prueba")
        for casa in (self.org, self.org_b):
            casa.region = region
            casa.save(update_fields=["region"])
        tercera, _, _ = crear_organizacion(nombre="Tercera", usuario_director="dir_c", clave=CLAVE)
        uid = uuid.uuid4()
        enviar(self.director, destino=self.org_b.pk, cuenta=self.usd.pk, moneda="USD", monto=Decimal("8"),
               referencia="Prueba de tránsito", fecha=self.hoy, uuid_cliente=uid)
        resolver(self.director_b, uid, "recibida", self.hoy, self.cuenta_b.pk)
        self.autenticar(self.operador())
        otro = self.canjear(self.otro)
        fuera = self.canjear(tercera.slug + ".arcadeo.app")
        antes = self.foto()
        for cliente, host in ((self.client, self.host), (otro, self.otro)):
            r = cliente.get("/libro/transferencias/", HTTP_HOST=host)
            self.assertContains(r, "Prueba de tránsito", count=2)
            self.assertContains(r, "recibida")
        self.assertNotContains(fuera.get("/libro/transferencias/", HTTP_HOST=tercera.slug + ".arcadeo.app"),
                               "Prueba de tránsito")
        self.assertEqual(antes, self.foto())

    def test_rutas_operativas_y_selectores_ajenos(self):
        self.autenticar(self.operador())
        m = self.mov(cuenta=self.cuenta_b, concepto=self.concepto_b, org=self.org_b, membresia=self.director_b)
        for ruta in (f"/personal/miembros/{self.director_b.pk}/", f"/libro/movimientos/{m.pk}/",
                     "/libro/?organizacion=2", "/personal/?miembro=2", "/reportes/?formato=excel"):
            for metodo in ("get", "head"):
                r = getattr(self.client, metodo)(ruta, HTTP_HOST=self.host, HTTP_HX_REQUEST="true")
                self.assertEqual(r.status_code, 404, ruta)
        for host in (ADMIN, ANTERIOR, "arcadeo.app", "api.arcadeo.app", "a.b.arcadeo.app"):
            self.pausa(self.client.get("/libro/", HTTP_HOST=host))
        for ruta in ("/libro/ingreso/nuevo/", "/libro/anticipos/1/rendir/", "/libro/arqueos/1/ajustar/",
                     "/libro/movimientos/1/aprobar/", "/organizacion/seleccionar/", "/cuentas/mfa/",
                     "/admin/", "/regional/", "/sw.js", "/presupuestos/1/aprobar/", API):
            for metodo in ("get", "head", "post", "put", "patch", "delete", "options"):
                self.pausa(getattr(self.client, metodo)(ruta, HTTP_HOST=self.host, HTTP_X_REQUESTED_WITH="XMLHttpRequest"))
        self.assertNotIn("organizacion_id", self.client.session)

    def foto(self):
        with connection.cursor() as cur:
            tablas = connection.introspection.table_names(cur)
            datos = {}
            for t in tablas:
                if t != AccesoTecnico._meta.db_table:
                    cur.execute(f"SELECT to_jsonb(f)::text FROM {connection.ops.quote_name(t)} f ORDER BY 1")
                    datos[t] = cur.fetchall()
            return datos

    def test_todas_las_lecturas_solo_insertan_auditoria(self):
        from decimal import Decimal
        from personal.services import asignar
        from presupuestos.models import Presupuesto
        from finanzas.services import entregar_anticipo, rendir_anticipo, saldo_cuenta
        from personal.services import saldo

        self.mov("ingreso", "100")
        m = self.mov()
        asignar(destino=self.residente, cuenta=self.usd, monto=Decimal("12"), fecha=self.hoy,
                concepto=self.c_egreso, nota="Entrega", actor=self.director)
        p = Presupuesto.objects.create(organizacion=self.org, caja=self.caja, ejercicio=self.ejercicio, moneda="USD")
        a = Arqueo.objects.create(organizacion=self.org, cuenta=self.usd, saldo_sistema=128, contado=128,
                                  realizado_por=self.director.user)
        anticipo = entregar_anticipo(organizacion=self.org, cuenta=self.usd, miembro=self.residente,
                                     monto=m.monto, fecha=self.hoy, motivo="Prueba", tercero="", membresia=self.director)
        rendir_anticipo(anticipo, fecha=self.hoy, lineas=[(self.c_egreso, "Prueba", Decimal("8"))],
                        membresia=self.director)
        detalles = {"finanzas:movimiento_detalle": m, "personal:cuenta_de_miembro": self.residente,
                    "finanzas:arqueo_detalle": a, "finanzas:anticipo_detalle": anticipo,
                    "presupuestos:detalle": p, "reportes:presupuesto": p}
        self.autenticar(self.operador())
        antes = self.foto()
        saldos = saldo_cuenta(self.usd), saldo(self.residente)
        with CaptureQueriesContext(connection) as consultas:
            for nombre in RUTAS:
                with self.subTest(nombre=nombre):
                    ruta = reverse(nombre, args=[detalles[nombre].pk] if nombre in detalles else [])
                    r = self.client.get(ruta, HTTP_HOST=self.host, HTTP_HX_REQUEST="true")
                    self.assertContains(r, "Inspección administrativa: acceso de solo lectura. Las operaciones de esta casa permanecen suspendidas")
                    self.assertNotContains(r, "offline-sync")
                    self.assertNotContains(r, 'method="post"')
                    self.assertIn("no-store", r["Cache-Control"])
                    self.assertIsNone(r.wsgi_request.membresia)
                    if nombre == "finanzas:caja_lista":
                        self.assertContains(r, self.usd.nombre)
                        self.assertContains(r, str(int(saldos[0])))
                    if nombre == "finanzas:movimiento_detalle":
                        self.assertContains(r, self.c_egreso.nombre)
                    if nombre == "personal:cuenta_de_miembro":
                        self.assertContains(r, self.residente.nombre)
                        self.assertContains(r, "12")
                    self.assertEqual(self.client.head(ruta, HTTP_HOST=self.host).status_code, 200)
                    for metodo in ("post", "put", "patch", "delete"):
                        self.pausa(getattr(self.client, metodo)(ruta, HTTP_HOST=self.host, HTTP_HX_REQUEST="true"))
        escrituras = [q["sql"] for q in consultas if q["sql"].startswith(("INSERT", "UPDATE", "DELETE"))]
        self.assertEqual(len(escrituras), 2 * len(RUTAS))
        self.assertTrue(all(s.startswith('INSERT INTO "regiones_accesotecnico"') for s in escrituras))
        self.assertEqual(saldos, (saldo_cuenta(self.usd), saldo(self.residente)))
        self.assertEqual(antes, self.foto())

    def test_salud_exacta_y_solo_lectura(self):
        self.client.force_login(self.root)
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get("/salud/", HTTP_HOST="healthcheck.railway.app").content, b"ok")
            self.assertEqual(self.client.head("/salud/", HTTP_HOST=ADMIN).status_code, 200)
            self.pausa(self.client.post("/salud/", HTTP_HOST=ADMIN))
            self.pausa(self.client.get("/salud/postgresql/otra/", HTTP_HOST=ADMIN))
            self.pausa(self.client.get("/salud/postgresql/", HTTP_HOST=self.host))
            self.pausa(self.client.post("/salud/postgresql/", HTTP_HOST=ADMIN))
        self.assertEqual(self.client.get("/salud/postgresql/", HTTP_HOST=ADMIN).status_code, 204)

    def test_modo_invalido_y_listas_vacias_cierran(self):
        self.client.force_login(self.root)
        for modo in ("", "error", "verificacion", "piloto"):
            with self.settings(MANTENIMIENTO=modo):
                self.pausa(self.client.get("/plataforma/", HTTP_HOST=ADMIN, HTTP_X_REAL_IP="127.0.0.1"))

    def test_operador_requiere_mfa_y_solo_accede_a_paneles_de_consulta(self):
        with self.settings(MANTENIMIENTO="verificacion", VERIFICADORES=[str(self.root.pk)],
                           MFA_OBLIGATORIO=False, PILOTO=self.piloto):
            r = self.client.post("/cuentas/login/", {"username": self.root.username, "password": CLAVE},
                                 HTTP_HOST=ADMIN)
            self.assertEqual(r.status_code, 302)
            monitor = "/regional/monitor/"
            mfa = "/cuentas/mfa/"
            self.assertEqual(self.client.get(monitor, HTTP_HOST=ADMIN).url, mfa)
            self.client.post(mfa, {"accion": "iniciar", "clave_actual": CLAVE}, HTTP_HOST=ADMIN)
            semilla = llave().decrypt(self.client.session["alta_mfa"][1].encode())
            self.client.post(mfa, {"accion": "activar", "codigo": codigo(semilla, int(time.time()) // 30)},
                             HTTP_HOST=ADMIN)
            for ruta in (monitor, "/plataforma/", "/regional/"):
                self.assertEqual(self.client.get(ruta, HTTP_HOST=ADMIN).status_code, 200)
                self.pausa(self.client.post(ruta, HTTP_HOST=ADMIN))
            self.assertTrue(AccesoTecnico.objects.filter(actor_id=self.root.pk).exists())
            self.pausa(self.client.get("/admin/", HTTP_HOST=ADMIN))
            self.pausa(self.client.get(monitor, HTTP_HOST=ANTERIOR))
            self.pausa(self.client.get(monitor, HTTP_HOST="arcadeo.app"))
            self.client.force_login(self.director.user)
            self.pausa(self.enviar(self.host))
        self.pausa(self.client.get(monitor, HTTP_HOST=ADMIN))

    @override_settings(MANTENIMIENTO="piloto")
    def test_login_piloto_no_admite_usuarios_ajenos_y_conserva_csrf(self):
        ruta = f"/{self.org.slug}/"
        with self.settings(PILOTO=self.piloto):
            for host in (self.otro, ANTERIOR):
                self.pausa(self.client.post(ruta, HTTP_HOST=host))
            self.client.post(ruta, {"username": "tesorero", "password": CLAVE}, HTTP_HOST=self.host)
            self.assertNotIn("_auth_user_id", self.client.session)
            r = self.client.post(ruta, {"username": "dir_a", "password": CLAVE}, HTTP_HOST=self.host)
            self.assertEqual(r.status_code, 302)
            self.assertEqual(self.client.get("/", HTTP_HOST=self.host).status_code, 200)
            estricto = Client(enforce_csrf_checks=True)
            estricto.force_login(self.director.user)
            self.assertEqual(estricto.post(API, HTTP_HOST=self.host).status_code, 403)
            self.assertFalse(Movimiento.objects.exists())

    @override_settings(MANTENIMIENTO="piloto")
    def test_piloto_revocable_por_usuario_casa_y_vigencia(self):
        self.client.force_login(self.director.user)
        with self.settings(PILOTO=self.piloto):
            self.pausa(self.enviar(self.otro))
            self.pausa(self.enviar(ANTERIOR))
            self.assertEqual(self.enviar(self.host).status_code, 201)
            self.datos["uuid_cliente"] = str(uuid.uuid4())
            self.director.activa = False
            self.director.save(update_fields=["activa"])
            self.pausa(self.enviar(self.host))
        self.assertEqual(Movimiento.objects.count(), 1)

    @override_settings(MANTENIMIENTO="piloto")
    def test_retirar_permitido_en_sesion_y_no_ampliar_permisos(self):
        self.client.force_login(self.residente.user)
        with self.settings(PILOTO=[f"{self.org.slug}:{self.residente.user_id}"]):
            self.datos["_usuario"] = str(self.residente.user_id)
            self.assertEqual(self.enviar(self.host).status_code, 403)
        self.pausa(self.enviar(self.host))
        self.assertFalse(Movimiento.objects.exists())

    def test_pendiente_del_dominio_anterior_se_reintenta_sin_duplicar(self):
        self.client.force_login(self.director.user)
        self.pausa(self.enviar(ANTERIOR))
        with self.settings(MANTENIMIENTO="abierto"):
            self.assertEqual(self.enviar(ANTERIOR).json()["resultado"], "creado")
            self.assertEqual(self.enviar(ANTERIOR).json()["resultado"], "ya_existia")
        self.assertEqual(Movimiento.objects.count(), 1)

    @patch("cambio.bcv.actualizar")
    def test_cron_pausado_tambien_en_piloto(self, actualizar):
        for modo in ("cerrado", "verificacion", "piloto", "invalido"):
            with self.settings(MANTENIMIENTO=modo):
                salida = io.StringIO()
                call_command("tareas_programadas", stdout=salida)
                self.assertIn("suspendida", salida.getvalue())
        actualizar.assert_not_called()
