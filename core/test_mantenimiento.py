import io
import json
import time
import uuid
from unittest.mock import patch

from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from finanzas.models import Movimiento
from finanzas.tests import CLAVE, LibroMixin
from personal.models import MovimientoPersonal
from regiones.mfa import codigo, llave
from regiones.models import AccesoTecnico

ADMIN = "admin.arcadeo.app"
ANTERIOR = "arca.up.railway.app"
API = "/sync/api/movimiento/"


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

    def test_cierre_sin_lectura_de_sesion_ni_escrituras_en_todos_los_origenes(self):
        self.client.force_login(self.director.user)
        with self.assertNumQueries(0):
            for host in (self.host, self.otro, ADMIN, ANTERIOR, "arcadeo.app"):
                for ruta in ("/", "/admin/", "/regional/", "/libro/", "/personal/", "/sw.js",
                             f"/manifest/{self.org.slug}.webmanifest", "/reportes/", "/plataforma/"):
                    self.pausa(self.client.get(ruta, HTTP_HOST=host))
                    self.pausa(self.client.post(ruta, {}, HTTP_HOST=host, HTTP_HX_REQUEST="true"))
                r = self.enviar(host)
                self.pausa(r)
                self.assertEqual(r.json()["codigo"], "mantenimiento")
                self.assertNotIn("resultado", r.json())
        self.assertFalse(Movimiento.objects.exists())
        self.assertFalse(MovimientoPersonal.objects.exists())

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
