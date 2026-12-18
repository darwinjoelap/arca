"""Controles de preparación de la versión. Todos los datos son de prueba."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from organizaciones.models import Membresia, TipoMiembro
from personal.services import saldo
from .identidad import firmar
from .models import AccesoRegional, AccesoTecnico, Region, TipoRegional
from .test_continuidad import DatosCambio, REG
from core.models import Usuario


class DatosRevision(DatosCambio):
    def setUp(self):
        super().setUp()
        self.cuenta = AccesoRegional.objects.get(usuario=self.u)
        self.anterior = self.a.director
        self.destino = self.b.director
        self.cuenta.residencia = self.anterior
        self.cuenta.save(update_fields=["residencia"])
        self.ruta = f"/regional/identidad/{self.r.pk}/"
        self.url = self.ruta + f"?corregir={self.cuenta.pk}"
        self.client.force_login(self.u)
        self.datos = dict(accion="corregir", clave_actual="prueba", miembro=self.destino.pk,
                          motivo="identidad", confirmar="on", usuario=self.destino.user.username,
                          casa=self.b.slug, revision=firmar(self.u, self.r, self.cuenta))

    def enviar(self, **cambios):
        return self.client.post(self.url, {**self.datos, **cambios}, **REG)


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class RevisionTests(DatosRevision, TestCase):
    def test_correccion_y_bitacora(self):
        respuesta = self.client.get(self.url, **REG)
        self.assertContains(respuesta, "Confirmar corrección")
        token = respuesta.context["correccion"]["revision"].value()
        usuarios = Usuario.objects.count()
        previo = saldo(self.m)
        self.assertEqual(self.enviar(revision=token).status_code, 302)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.residencia, self.destino)
        eventos = AccesoTecnico.objects.filter(actor_id=self.u.pk, accion__startswith="Residencia ")
        self.assertCountEqual(eventos.values_list("casa_id", flat=True), [self.a.pk, self.b.pk])
        self.assertNotIn("prueba", str(list(eventos.values_list("accion", flat=True))))
        self.assertEqual(usuarios, Usuario.objects.count())
        self.assertEqual(saldo(self.m), previo)
        self.assertEqual(Membresia.objects.count(), 3)

    def test_navegacion_cargos_y_residente(self):
        from django.urls import reverse
        host = {"HTTP_HOST": self.a.slug + ".arcadeo.app"}
        for perfil in ("director", "subdirector", "secretario", "residente"):
            with self.subTest(perfil=perfil):
                if perfil == "director":
                    m = self.a.director
                    m.user.debe_cambiar_clave = False
                    m.user.save()
                else:
                    t = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo=perfil)
                    u = Usuario.objects.create_user(perfil, organizacion_cuenta=self.a)
                    m = Membresia.objects.create(organizacion=self.a, tipo=t, user=u,
                                                 es_administrador=t.compartido.administrativo)
                self.client.force_login(m.user)
                self.assertEqual(self.client.get(reverse("personal:cuenta"), **host).status_code, 200)
                for ruta in ("organizaciones:miembro_lista", "finanzas:transferencias",
                             "presupuestos:lista", "reportes:inicio"):
                    self.assertEqual(self.client.get(reverse(ruta), **host).status_code,
                                     403 if perfil == "residente" else 200, ruta)
                cuenta = reverse("personal:cuenta_de_miembro", args=[self.m.pk])
                self.assertEqual(self.client.get(cuenta, **host).status_code, 403)
                self.assertEqual(self.client.get(self.ruta, **host).status_code, 404)

    @override_settings(MFA_OBLIGATORIO=True)
    def test_correccion_exige_segundo_factor_si_obligatorio(self):
        self.assertEqual(self.enviar().url, "/cuentas/mfa/")
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.residencia, self.anterior)

    def test_limite_de_reautenticacion(self):
        for _ in range(10):
            self.assertEqual(self.enviar(clave_actual="incorrecta").status_code, 200)
        self.assertEqual(self.enviar().status_code, 429)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.residencia, self.anterior)

    def test_revision_caducada(self):
        from unittest.mock import patch
        import time
        with patch("django.core.signing.time.time", return_value=time.time()-601):
            antiguo = firmar(self.u, self.r, self.cuenta)
        self.assertContains(self.enviar(revision=antiguo), "caducó")

    def test_rechazar_cambios_no_verificados(self):
        for cambios in [{"clave_actual": "otra"}, {"confirmar": ""}, {"revision": "falso"},
                        {"motivo": "inventado"}, {"usuario": "otro"}, {"casa": self.a.slug},
                        {"miembro": self.m.pk}, {"miembro": self.anterior.pk}]:
            with self.subTest(campos=list(cambios)):
                self.assertEqual(self.enviar(**cambios).status_code, 200)
                self.cuenta.refresh_from_db()
                self.assertEqual(self.cuenta.residencia, self.anterior)
        self.assertFalse(AccesoTecnico.objects.filter(accion__startswith="Residencia ").exists())

    def test_cambio_posterior_invalida_revision(self):
        self.cuenta.residencia = self.destino
        self.cuenta.save()
        self.assertContains(self.enviar(miembro=self.anterior.pk, casa=self.a.slug), "caducó")
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.residencia, self.destino)

    def test_otra_region_y_delegado(self):
        ajena = Region.objects.create(nombre="Otra")
        a = AccesoRegional.objects.create(usuario=Usuario.objects.create_user("cuenta"),
                                          region=ajena, responsable=True)
        self.assertEqual(self.client.get(self.ruta + f"?corregir={a.pk}", **REG).status_code, 404)
        permisos = ["observar", "personales", "reportes", "comparar", "estadisticas"]
        t = TipoRegional.objects.create(region=self.r, nombre="Secretaría regional", permisos=permisos)
        u = Usuario.objects.create_user("delegado")
        AccesoRegional.objects.create(region=self.r, usuario=u, tipo=t)
        self.client.force_login(u)
        self.assertNotContains(self.client.get(self.url, **REG), "Confirmar corrección")
        self.assertEqual(self.enviar().status_code, 403)

    def test_paginacion_con_totales_estables(self):
        tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo="cooperador")
        Membresia.objects.bulk_create([
            Membresia(organizacion=self.a, tipo=tipo, nombre_visible=f"Ejemplo {i}") for i in range(75)])
        respuesta = self.client.get(self.ruta, {"buscar": "Ejemplo", "pagina": 2}, **REG)
        self.assertEqual(respuesta.context["pagina"].paginator.count, 75)
        self.assertEqual(len(respuesta.context["filas"]), 30)
        self.assertEqual(respuesta.context["activos"], 75)
        self.assertEqual(respuesta.context["residentes"], 0)
        self.assertContains(respuesta, "buscar=Ejemplo&amp;pagina=3")
        final = self.client.get(self.ruta, {"tipo": tipo.compartido_id, "pagina": 3}, **REG)
        self.assertEqual(len(final.context["filas"]), 15)
        self.assertEqual(final.context["activos"], 75)


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class CarreraResidenciaTests(DatosRevision, TransactionTestCase):
    def test_dos_confirmaciones(self):
        barrera = Barrier(2)

        def confirmar(_):
            try:
                cliente = Client()
                cliente.force_login(self.u)
                barrera.wait(timeout=10)
                return cliente.post(self.url, self.datos, **REG).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            estados = list(pool.map(confirmar, range(2)))
        self.assertEqual(estados.count(302), 1)
        self.assertEqual(AccesoTecnico.objects.filter(accion__startswith="Residencia ").count(), 2)
