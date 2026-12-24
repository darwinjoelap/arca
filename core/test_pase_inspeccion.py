"""Pruebas HTTPS con sesiones separadas, CSRF efectivo y canje concurrente."""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.sessions.models import Session
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from core.models import Usuario
from core.pase_inspeccion import CANJE, ORIGEN, PANEL, PASE, PRUEBA, VIDA_MFA
from finanzas.tests import CLAVE
from organizaciones.services import crear_organizacion
from regiones.mfa import codigo, llave
from regiones.middleware import ADMIN
from regiones.models import Factor

A = "arenales.arcadeo.app"
B = "trinitarias.arcadeo.app"


class Flujo:
    def setUp(self):
        self.u = Usuario.objects.create_superuser("operador", id=1, password=CLAVE, debe_cambiar_clave=False)
        # ID explícito, reservar el siguiente valor antes de generar directores.
        from django.db import connection
        with connection.cursor() as c:
            c.execute("SELECT setval(pg_get_serial_sequence('core_usuario','id'), 1)")
        self.semilla = b"x" * 20
        Factor.objects.create(usuario=self.u, cifrado=llave().encrypt(self.semilla))
        self.casa, self.director, _ = crear_organizacion(nombre="Arenales", usuario_director="dir", clave=CLAVE)
        crear_organizacion(nombre="Trinitarias", usuario_director="dir2", clave=CLAVE)
        self.central = Client(enforce_csrf_checks=True, HTTP_HOST=ADMIN)
        self.destino = Client(enforce_csrf_checks=True)
        self.central.get("/cuentas/login/", secure=True)
        r = self.post("/cuentas/login/", {"username": self.u.username, "password": CLAVE})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.central.get(PANEL, secure=True).url, "/cuentas/mfa/")
        r = self.post("/cuentas/mfa/", {"accion": "verificar",
                                      "codigo": codigo(self.semilla, int(time.time()) // 30)})
        self.assertRedirects(r, PANEL, fetch_redirect_response=False)

    def post(self, ruta, datos):
        return self.central.post(ruta, datos, secure=True, HTTP_ORIGIN=ORIGEN,
                                 HTTP_X_CSRFTOKEN=self.central.cookies["csrftoken"].value)

    def emitir(self, host=A):
        r = self.destino.get(CANJE, secure=True, HTTP_HOST=host, HTTP_ORIGIN=ORIGEN)
        self.assertEqual(r["Access-Control-Allow-Origin"], ORIGEN)
        self.assertTrue(r.cookies[PRUEBA]["httponly"])
        r = self.post(PANEL, {"destino": host, "reto": r.json()["reto"]})
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertNotIn("Location", r)
        return r.json()

    def canje(self, datos, host=A, cliente=None, origen=ORIGEN):
        return (cliente or self.destino).post(CANJE, datos, secure=True, HTTP_HOST=host, HTTP_ORIGIN=origen)

    def leer(self, host=A):
        return self.destino.get("/", secure=True, HTTP_HOST=host)


@override_settings(MANTENIMIENTO="cerrado", ALLOWED_HOSTS=[".arcadeo.app"])
class PaseTests(Flujo, TestCase):
    def test_dos_dominios_sin_compartir_login_y_solo_lectura(self):
        self.assertContains(self.central.get(PANEL, secure=True), "Consultar Arenales")
        for host, nombre in ((A, "Arenales"), (B, "Trinitarias")):
            self.destino = Client(enforce_csrf_checks=True)
            r = self.canje(self.emitir(host), host)
            self.assertEqual(r.status_code, 204)
            cookie = r.cookies[PASE]
            self.assertTrue(cookie["secure"] and cookie["httponly"])
            self.assertEqual((cookie["domain"], cookie["path"], cookie["samesite"]), ("", "/", "Strict"))
            self.assertNotIn("sessionid", self.destino.cookies)
            self.assertNotIn(PASE, self.central.cookies)
            self.assertContains(self.leer(host), nombre)
            self.assertEqual(self.leer(B if host == A else A).status_code, 503)
            self.assertEqual(self.central.get("/", secure=True, HTTP_HOST=host).status_code, 503)
            for path in ("/sync/api/movimiento/", "/libro/", "/cuentas/mfa/"):
                self.assertEqual(self.destino.post(path, secure=True, HTTP_HOST=host).status_code, 503)
            self.assertFalse(self.u.membresias.exists())

    def test_codigo_unico_vinculado_al_navegador_y_a_la_casa(self):
        datos = self.emitir()
        prueba = self.destino.cookies[PRUEBA].value
        self.assertEqual(self.canje(datos, B).status_code, 403)
        self.assertEqual(self.canje(datos, cliente=Client()).status_code, 403)
        self.assertEqual(self.canje(datos, origen="https://" + B).status_code, 403)
        otro = Client()
        otro.force_login(self.director.user)
        otro.cookies[PRUEBA] = prueba
        self.assertEqual(self.canje(datos, cliente=otro).status_code, 403)
        self.assertEqual(self.canje(datos).status_code, 204)
        self.destino.cookies[PRUEBA] = prueba
        self.assertEqual(self.canje(datos).status_code, 403)

    def test_vencimiento_codigo_y_pase(self):
        datos = self.emitir()
        filas = Session.objects.exclude(pk=self.central.session.session_key)
        self.assertEqual(filas.update(expire_date=timezone.now()-timedelta(seconds=1)), 1)
        self.assertEqual(self.canje(datos).status_code, 403)
        self.assertEqual(self.canje(self.emitir()).status_code, 204)
        filas.update(expire_date=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.leer().status_code, 503)

    def test_caducidad_mfa_antes_y_despues_del_canje(self):
        self.assertEqual(self.canje(self.emitir()).status_code, 204)
        datos = self.emitir()
        s = self.central.session
        s["mfa_admin_en"] = int(time.time()) - VIDA_MFA
        s.save()
        self.assertEqual(self.leer().status_code, 503)
        self.assertEqual(self.canje(datos).status_code, 403)
        self.assertEqual(self.post(PANEL, {"destino": A, "reto": "f"*40}).status_code, 403)

    def test_logout_revoca_autorizaciones_y_sesiones(self):
        self.assertEqual(self.canje(self.emitir()).status_code, 204)
        datos = self.emitir()
        self.post("/cuentas/logout/", {})
        self.assertEqual(self.leer().status_code, 503)
        self.assertEqual(self.canje(datos).status_code, 403)

    def test_configuracion_insegura_bloquea_emision_canje_y_lectura(self):
        self.assertEqual(self.canje(self.emitir()).status_code, 204)
        datos = self.emitir()
        for cambios in ({"SESSION_COOKIE_DOMAIN": ".arcadeo.app"},
                        {"CSRF_COOKIE_DOMAIN": ".arcadeo.app"}, {"MFA_KEYS": []}):
            with self.subTest(ajuste=next(iter(cambios))), self.settings(**cambios):
                self.assertEqual(self.central.get(PANEL, secure=True).status_code, 403)
                self.assertEqual(self.canje(datos).status_code, 403)
                self.assertEqual(self.leer().status_code, 503)

    def test_csrf_origen_https_destino_y_estado_de_casa(self):
        datos = {"destino": A, "reto": "a"*40}
        self.assertEqual(self.central.post(PANEL, datos, secure=True, HTTP_ORIGIN=ORIGEN).status_code, 403)
        self.assertEqual(self.destino.get(CANJE, HTTP_HOST=A, secure=True).status_code, 403)
        self.assertEqual(self.destino.get(CANJE, HTTP_HOST=A, HTTP_ORIGIN=ORIGEN).status_code, 503)
        for host in (ADMIN, "api.arcadeo.app", "a.b.arcadeo.app", A+":443", A+".externo.test"):
            self.assertEqual(self.post(PANEL, dict(datos, destino=host)).status_code, 403)
        self.assertEqual(self.canje(self.emitir()).status_code, 204)
        self.casa.activa = False
        self.casa.save(update_fields=["activa"])
        self.assertEqual(self.leer().status_code, 503)


@override_settings(MANTENIMIENTO="cerrado", ALLOWED_HOSTS=[".arcadeo.app"])
class CanjeSimultaneoTests(Flujo, TransactionTestCase):
    def test_un_solo_consumo(self):
        datos = self.emitir()
        prueba = self.destino.cookies[PRUEBA].value
        barrera = Barrier(2, timeout=10)

        def intentar():
            try:
                cliente = Client(enforce_csrf_checks=True)
                cliente.cookies[PRUEBA] = prueba
                barrera.wait()
                return self.canje(datos, cliente=cliente).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            resultados = [pool.submit(intentar) for _ in range(2)]
            self.assertEqual(sorted(f.result() for f in resultados), [204, 403])
