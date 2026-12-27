import json
from datetime import timedelta
from unittest.mock import patch
import time

from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from cambio.models import TasaCambio
from core.models import Usuario
from finanzas.models import Movimiento, Transferencia, CuotaMiembro, Concepto
from organizaciones.models import TipoMiembro, Membresia
from organizaciones.services import crear_organizacion
from personal.models import MovimientoPersonal
from personal.services import saldo
from .mfa import codigo, llave
from .miembros import trasladar
from .models import AccesoRegional, Factor, Region, Respaldo, TrasladoMiembro
from .monitor import evidencia_valida, baja_permitida
from .seguridad import cliente

ADMIN = {"HTTP_HOST": "admin.arcadeo.app"}
REG = {"HTTP_HOST": "arcadeo.app"}
MFA = "/cuentas/mfa/"


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class SeguridadTests(TestCase):
    def setUp(self):
        self.u = Usuario.objects.create_superuser("general", password="prueba")
        self.client.force_login(self.u)

    def inscribir(self):
        r = self.client.post(MFA, {"accion": "iniciar", "clave_actual": "prueba"}, **ADMIN)
        self.assertTrue(r.context["qr"])
        self.semilla = llave().decrypt(self.client.session["alta_mfa"][1].encode())
        self.paso = int(time.time()) // 30
        self.valor = codigo(self.semilla, self.paso)
        r = self.client.post(MFA, {"accion": "activar", "codigo": self.valor}, **ADMIN)
        self.assertIn("no-store", r["Cache-Control"])
        self.reserva = r.context["reservas"][0]
        f = Factor.objects.get()
        self.assertNotIn(self.reserva, f.reservas)
        self.assertNotIn(self.semilla, bytes(f.cifrado))

    def test_vector_totp(self):
        self.assertEqual(codigo(b"12345678901234567890", 1), "287082")

    def test_mfa_replay(self):
        self.inscribir()
        self.u.refresh_from_db()
        otro = Client()
        otro.force_login(self.u)
        self.assertEqual(otro.get("/admin/", **ADMIN).url, MFA)
        self.assertEqual(otro.get("/regional/monitor/", **ADMIN).url, MFA)
        self.assertEqual(otro.post(MFA, {"accion": "verificar", "codigo": self.valor}, **ADMIN).status_code, 200)
        self.assertEqual(otro.get("/admin/", **ADMIN).url, MFA)
        r = otro.post(MFA, {"accion": "verificar", "codigo": codigo(self.semilla, self.paso+1)}, **ADMIN)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(otro.get("/regional/monitor/", **ADMIN).status_code, 200)

    def test_reserva_una_vez_revoca_sesiones(self):
        self.inscribir()
        self.u.refresh_from_db()
        c = Client()
        c.force_login(self.u)
        datos = {"accion": "verificar", "codigo": self.reserva}
        self.assertEqual(c.post(MFA, datos, **ADMIN).status_code, 302)
        self.assertEqual(len(Factor.objects.get().reservas), 7)
        self.assertEqual(self.client.get("/regional/monitor/", **ADMIN).status_code, 302)
        self.u.refresh_from_db()
        self.client.force_login(self.u)
        self.assertEqual(self.client.post(MFA, datos, **ADMIN).status_code, 200)
        self.assertEqual(self.client.get("/regional/monitor/", **ADMIN).url, MFA)

    @override_settings(MFA_OBLIGATORIO=True)
    def test_migracion_mfa(self):
        self.assertEqual(self.client.get("/regional/", **ADMIN).url, MFA)
        self.inscribir()
        self.assertEqual(self.client.get("/regional/", **ADMIN).status_code, 200)

    def test_responsable(self):
        u = Usuario.objects.create_user("jefe", password="prueba")
        AccesoRegional.objects.create(region=Region.objects.create(nombre="R"), usuario=u, responsable=True)
        self.client.force_login(u)
        self.assertEqual(self.client.get(MFA, **REG).status_code, 200)
        self.assertEqual(self.client.get("/regional/monitor/", **REG).status_code, 403)

    def test_monitor(self):
        self.assertContains(self.client.get("/regional/monitor/", **ADMIN), "No verificada")
        self.assertEqual(self.client.get("/salud/postgresql/", **ADMIN).status_code, 204)
        with patch("regiones.monitor.connection.cursor", side_effect=OperationalError):
            r = Client().get("/salud/postgresql/", **ADMIN)
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.content, b"")

    def test_evidencia(self):
        ahora = timezone.now()
        c = Respaldo.objects.create(identificador="ejemplo", fecha=ahora, expira=ahora+timedelta(days=10),
            verificada=ahora, sha256="a"*64, procedimiento="ensayo", restaurado=False)
        self.assertFalse(evidencia_valida(c))
        c.restaurado = True
        c.save()
        self.assertTrue(evidencia_valida(c))
        self.assertFalse(baja_permitida())
        c.fecha -= timedelta(days=2)
        self.assertFalse(evidencia_valida(c))

    def test_exitos_no_consumen_cuota(self):
        for _ in range(14):
            c = Client()
            r = c.post("/cuentas/login/", {"username": "general", "password": "prueba"}, **ADMIN)
            self.assertEqual(r.status_code, 302)


    def test_correo_o_nombre_desconocido_mismo_error(self):
        for nombre in ["general", "desconocido"]:
            r = Client().post("/cuentas/login/", {"username": nombre, "password": "incorrecta"}, **ADMIN)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.context["form"].non_field_errors())

    def test_limite_de_segundo_factor(self):
        self.inscribir()
        self.u.refresh_from_db()
        otro = Client()
        otro.force_login(self.u)
        for _ in range(8):
            self.assertEqual(otro.post(MFA, {"accion": "verificar", "codigo": "mal"}, **ADMIN).status_code, 200)
        self.assertEqual(otro.post(MFA, {"accion": "verificar", "codigo": "mal"}, **ADMIN).status_code, 429)

    def test_proxy(self):
        peticion = RequestFactory().get("/", REMOTE_ADDR="192.0.2.10",
            HTTP_X_REAL_IP="192.0.2.100", HTTP_X_FORWARDED_FOR="203.0.113.17")
        self.assertEqual(cliente(peticion), "192.0.2.10")
        with override_settings(PROXIES_CONFIABLES=["192.0.2.10/32"]):
            self.assertEqual(cliente(peticion), "192.0.2.100")


class DatosCambio:
    def setUp(self):
        self.r = Region.objects.create(nombre="Centro")
        self.u = Usuario.objects.create_user("jefe", password="prueba")
        AccesoRegional.objects.create(usuario=self.u, region=self.r, responsable=True)
        self.a, self.b = [crear_organizacion(nombre=n, region=self.r, usuario_director="director"+n,
                          clave="prueba")[0] for n in ("Primera", "Segunda")]
        self.perfil = TipoMiembro.objects.create(organizacion=self.b, nombre="Miembro")
        self.m = Membresia.objects.create(organizacion=self.a, user=Usuario.objects.create_user("saliente"),
            tipo=TipoMiembro.objects.create(organizacion=self.a, nombre="Miembro"))
        hoy = timezone.localdate()
        self.tasa = TasaCambio.objects.create(fecha=hoy, valor=10, fuente="manual")
        self.mov = MovimientoPersonal.objects.create(organizacion=self.a, membresia=self.m,
            tipo="ingreso", monto=20, moneda="USD", tasa=self.tasa, descripcion="Inicio", fecha=hoy)
        ves, usd = saldo(self.m)
        self.datos = dict(fecha=hoy, miembro=self.m, perfil=self.perfil, confirmar=True, clave_actual="prueba",
            conciliado=True, motivo="Cambio", destino_fondos="Documentado", modalidad="trasladar",
            ves=str(ves), usd=str(usd))

    def mover(self, **extra):
        from .miembros import revision_cola
        m = extra.get("miembro", self.m)
        revision = signing.dumps(revision_cola(self.u, m, self.b), salt="arca.traslado.cola")
        return trasladar(self.u, self.r, self.a, self.b, {**self.datos, "revision": revision, **extra})

@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class CambioTests(DatosCambio, TestCase):
    def test_conciliacion(self):
        nuevo, _ = self.mover()
        self.m.refresh_from_db()
        self.assertFalse(self.m.activa)
        self.assertTrue(self.m.user.is_active)
        self.assertEqual(self.m.user_id, nuevo.user_id)
        self.assertFalse(nuevo.user.debe_cambiar_clave)
        self.assertEqual(saldo(self.m), (0, 0))
        self.assertEqual(saldo(nuevo), (200, 20))
        self.assertEqual(MovimientoPersonal.objects.get(pk=self.mov.pk).organizacion, self.a)
        self.assertFalse(Movimiento.objects.exists() or Transferencia.objects.exists())
        with self.assertRaises(PermissionDenied):
            self.mover()
        with self.assertRaises(ValidationError):
            TrasladoMiembro.objects.get().entrada.delete()

    def test_cierre(self):
        nuevo, _ = self.mover(modalidad="cerrar")
        self.assertEqual(saldo(nuevo), (0, 0))
        self.assertEqual(saldo(self.m), (0, 0))
        self.assertEqual(TrasladoMiembro.objects.get().saldo_usd, 20)

    def test_conserva_credenciales_revoca_sesion_y_admite_regreso(self):
        from django.contrib.auth import authenticate
        from django.test import RequestFactory
        user = self.m.user
        user.set_password("clave-ficticia")
        user.save()
        self.m.tipo.puede_registrar_egresos = True
        self.m.tipo.save()
        self.assertTrue(self.m.tiene_permiso("puede_registrar_egresos"))
        self.client.force_login(user)
        total = Usuario.objects.count()
        nuevo, clave = self.mover()
        self.assertIsNone(clave)
        self.assertEqual(nuevo.user.password, user.password)
        self.assertEqual(nuevo.user.username, user.username)
        self.assertEqual(nuevo.user.organizacion_cuenta_id, self.b.pk)
        self.client.get("/", HTTP_HOST="primera.arcadeo.app")
        self.assertNotIn("_auth_user_id", self.client.session)
        for casa, esperado in [(self.a, None), (self.b, user)]:
            peticion = RequestFactory().post("/")
            peticion.organizacion_login = casa
            self.assertEqual(authenticate(peticion, username="SALIENTE", password="clave-ficticia"), esperado)
        from .miembros import revision_cola
        revision = signing.dumps(revision_cola(self.u, nuevo, self.a), salt="arca.traslado.cola")
        perfil_retorno = TipoMiembro.objects.create(
            organizacion=self.a, nombre="Nuevo perfil", puede_registrar_egresos=False)
        regreso, clave = trasladar(self.u, self.r, self.b, self.a, {
            **self.datos, "miembro": nuevo, "perfil": perfil_retorno, "revision": revision})
        self.m.refresh_from_db()
        self.assertFalse(self.m.activa)
        self.assertNotEqual(regreso.tipo_id, self.m.tipo_id)
        self.assertFalse(regreso.es_administrador or regreso.es_dueno or regreso.consulta_personal_ajena)
        self.assertFalse(regreso.tiene_permiso("puede_registrar_egresos"))
        self.assertEqual(regreso.user_id, user.pk)
        self.assertNotEqual(regreso.pk, self.m.pk)
        self.assertEqual(Usuario.objects.count(), total)
        self.assertEqual(user.membresias.filter(activa=True).get(), regreso)
        self.assertEqual(saldo(regreso), (200, 20))
        self.assertEqual(saldo(nuevo), (0, 0))
        self.assertEqual(regreso.user.version_sesion, user.version_sesion + 2)

    def test_impide_sustituir_usuario_o_omitir_conciliacion(self):
        for datos in ({"conciliado": False}, {"usuario": "sustituto"}, {"revision": "alterada"}):
            with self.assertRaises(ValidationError):
                self.mover(**datos)
        self.assertFalse(TrasladoMiembro.objects.exists())
        self.assertEqual(saldo(self.m), (200, 20))

    def test_revision_anterior_a_una_revocacion_no_autoriza_trasladar(self):
        from .miembros import revision_cola
        firma = signing.dumps(revision_cola(self.u, self.m, self.b), salt="arca.traslado.cola")
        Usuario.objects.filter(pk=self.m.user_id).update(version_sesion=1)
        with self.assertRaisesMessage(ValidationError, "Vuelva a conciliar"):
            self.mover(revision=firma)
        self.assertFalse(TrasladoMiembro.objects.exists())

    def test_traslado_conserva_cambio_obligatorio_y_solo_perfil_destino(self):
        user = self.m.user
        user.debe_cambiar_clave = True
        user.save()
        self.m.tipo.puede_registrar_egresos = True
        self.m.tipo.save()
        self.perfil.puede_registrar_egresos = False
        self.perfil.save()
        nueva, clave = self.mover()
        self.assertIsNone(clave)
        self.assertTrue(nueva.user.debe_cambiar_clave)
        self.assertFalse(nueva.tiene_permiso("puede_registrar_egresos"))
        self.assertEqual(nueva.tipo, self.perfil)

    def test_otra_region(self):
        self.b.region = Region.objects.create(nombre="Ajena")
        self.b.save()
        with self.assertRaises(PermissionDenied):
            self.mover()

    def test_no_concilia(self):
        self.tasa.valor = 20
        self.tasa.save()
        with self.assertRaises(ValidationError):
            self.mover()
        self.assertFalse(TrasladoMiembro.objects.exists())
        self.assertFalse(Usuario.objects.filter(username="entrante").exists())

    def test_negativo(self):
        self.mov.tipo = "egreso"
        self.mov.save()
        ves, usd = saldo(self.m)
        with self.assertRaises(ValidationError):
            self.mover(usd=str(usd), ves=str(ves))

    def test_vista(self):
        self.client.force_login(self.u)
        url = f"/regional/miembros/{self.r.pk}/?origen={self.a.pk}&destino={self.b.pk}&miembro={self.m.pk}"
        previo = self.client.get(url, **REG)
        self.assertContains(previo, "Saldo personal")
        datos = {**self.datos, "miembro": self.m.pk, "perfil": self.perfil.pk,
                 "revision": previo.context["form"]["revision"].value()}
        self.assertContains(self.client.post(url, datos, **REG), "Acceso inicial")

    def test_cuota(self):
        c = Concepto.objects.create(organizacion=self.a, nombre="Aporte", tipo="ingreso")
        CuotaMiembro.objects.create(organizacion=self.a, membresia=self.m, concepto=c,
            monto=10, moneda="USD", vigente_desde=timezone.localdate())
        with self.assertRaises(ValidationError):
            self.mover()

    def test_saldo_desactualizado_y_perfil_ajeno(self):
        with self.assertRaises(ValidationError):
            self.mover(usd="0")
        with self.assertRaises(PermissionDenied):
            self.mover(perfil=self.m.tipo)
        self.assertEqual(saldo(self.m), (200, 20))

    def test_anticipo_bloquea(self):
        from finanzas.models import Anticipo, Caja, Cuenta
        from organizaciones.models import Ejercicio
        hoy = timezone.localdate()
        ej = Ejercicio.objects.create(organizacion=self.a, nombre="Actual", fecha_inicio=hoy,
                                       fecha_fin=hoy+timedelta(days=1))
        caja = Caja.objects.create(organizacion=self.a, nombre="Caja")
        c = Cuenta.objects.create(organizacion=self.a, caja=caja, moneda="USD", nombre="Banco")
        mov = Movimiento.objects.create(organizacion=self.a, caja=caja, cuenta=c, ejercicio=ej, tasa=self.tasa,
            descripcion="Anticipo", numero_vale=1, monto=1, fecha=hoy, tipo="egreso", registrado_por=self.a.director.user)
        Anticipo.objects.create(organizacion=self.a, cuenta=c, miembro=self.m, monto=1, entrega=mov,
                                 motivo="Prueba", entregado_por=self.a.director.user)
        with self.assertRaises(ValidationError):
            self.mover()

    def test_manifiestos(self):
        for casa in [self.a, self.b]:
            host = casa.slug + ".arcadeo.app"
            r = self.client.get(f"/manifest/{casa.slug}.webmanifest", HTTP_HOST=host)
            self.assertEqual(json.loads(r.content)["start_url"], f"/{casa.slug}/")
            self.assertEqual(self.client.get("/sw.js", HTTP_HOST=host).status_code, 200)
        self.assertEqual(self.client.get("/manifest/segunda.webmanifest", HTTP_HOST="primera.arcadeo.app").status_code, 404)


class CarreraMiembroTests(DatosCambio, TransactionTestCase):
    def test_traslado_simultaneo(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        barrera = Barrier(2)

        def intentar(_):
            try:
                barrera.wait(timeout=10)
                self.mover()
                return True
            except PermissionDenied:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(intentar, range(2))), 1)
        self.assertEqual(TrasladoMiembro.objects.count(), 1)
        self.assertEqual(saldo(TrasladoMiembro.objects.get().destino), (200, 20))
