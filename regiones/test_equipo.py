from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase, TransactionTestCase, override_settings

from core.models import Usuario
from organizaciones.models import Membresia, TipoMiembro
from personal.services import saldo
from .equipo import GRUPOS
from .models import AccesoRegional, AccesoTecnico, Factor, PERFILES_INICIALES, PERMISOS, Region, TipoRegional
from .services import permisos
from .test_continuidad import DatosCambio, REG

ADMIN = {"HTTP_HOST": "admin.arcadeo.app"}


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class EquipoTests(DatosCambio, TestCase):
    def setUp(self):
        super().setUp()
        self.otra = Region.objects.create(nombre="Otra")
        self.root = Usuario.objects.create_superuser("general", password="prueba")
        self.titular = AccesoRegional.objects.get(region=self.r, responsable=True)
        self.tipo = TipoRegional.objects.get(region=self.r, nombre="Secretario regional")
        self.lector = Usuario.objects.create_user("lector", password="prueba", first_name="Auxiliar")
        self.delegado = AccesoRegional.objects.create(usuario=self.lector, region=self.r, tipo=self.tipo)
        self.base = f"/regional/{self.r.pk}/"
        self.usuarios = self.base + "usuarios/"
        self.admin = self.base + "responsables/"
        self.cargos = self.base + "tipos/"
        self.url = f"/regional/casas/{self.a.pk}/personales/"
        self.client.force_login(self.u)

    def modificar(self, **extra):
        self.delegado.refresh_from_db()
        datos = dict(nombre="Auxiliar", activo=True, tipo=self.tipo.pk, revision=self.delegado.revision,
                     clave_actual="prueba", individual=True)
        respuesta = self.client.post(f"{self.usuarios}{self.delegado.pk}/", {**datos, **extra}, **REG)
        self.lector.refresh_from_db()  # force_login debe usar la versión de sesión vigente.
        return respuesta

    def alta(self, **extra):
        self.client.force_login(self.root)
        datos = dict(nombre="Persona nueva", usuario="nuevo", correo="persona@example.org", telefono="111",
                     activo=True, clave_actual="prueba", anterior=self.titular.pk, revision=0, sustituir=True)
        return self.client.post(self.admin, {**datos, **extra}, **ADMIN)

    def test_historial_regional_excluye_operaciones_privadas_de_plataforma(self):
        casa = f"/regional/administracion/{self.r.pk}/{self.a.pk}/"
        for actor in (self.u, self.root):
            AccesoTecnico.objects.create(actor_id=actor.pk, casa_id=self.a.pk, region_id=self.r.pk,
                                          accion="Administración · prueba")
            AccesoTecnico.objects.create(actor_id=actor.pk, region_id=self.r.pk, acceso_id=self.delegado.pk,
                                          accion="Actualización de ficha")
        for url, clave in [(casa, "historial"), (self.usuarios, "eventos")]:
            respuesta = self.client.get(url, HTTP_HX_REQUEST="true", **REG)
            self.assertEqual([evento.actor_id for evento in respuesta.context[clave]], [self.u.pk])
        self.client.force_login(self.root)
        self.assertEqual(len(self.client.get(self.admin, **ADMIN).context["eventos"]), 2)

    def test_soporte_registra_casa_y_canal_sin_identificar_a_la_persona(self):
        self.client.force_login(self.root)
        for formato in ("", "pdf", "excel"):
            r = self.client.get(self.url, {"miembro": self.m.pk, "formato": formato}, **ADMIN)
            self.assertEqual(r.status_code, 200)
            evento = AccesoTecnico.objects.get(actor_id=self.root.pk, casa_id=self.a.pk,
                                               detalle__canal=formato or "pantalla")
            self.assertNotIn("miembro", evento.detalle)

    def test_reactivar_la_region_no_reabre_sesiones(self):
        self.assertEqual(self.client.get(self.usuarios, **REG).status_code, 200)
        self.r.activa = False
        self.r.save(update_fields=["activa"])
        self.r.activa = True
        self.r.save(update_fields=["activa"])
        self.assertFalse(self.client.get(self.usuarios, **REG).wsgi_request.user.is_authenticated)
        self.lector.refresh_from_db()
        self.assertEqual(self.lector.version_sesion, 1)

    def test_tres_perfiles_vacios_y_nueve_grupos(self):
        self.assertEqual(set(TipoRegional.objects.filter(region=self.r, permisos=[]).values_list(
            "nombre", flat=True)), set(PERFILES_INICIALES))
        self.assertEqual(len(GRUPOS), 9)
        self.assertCountEqual([p for _, g in GRUPOS for p, _ in g], PERMISOS)
        self.assertFalse(permisos(self.lector, self.r.pk))
        self.assertFalse(Membresia.objects.filter(user=self.root).exists())
        self.assertEqual(TipoMiembro.objects.filter(organizacion=self.a, compartido__isnull=False).count(), 5)
        self.assertTrue(self.a.director.es_dueno)  # Dirección estructural, sin un tipo local asignable.

    def test_compartir_fichas_existentes(self):
        for actor, host, ruta, acceso in (
            (self.u, REG, self.usuarios, self.delegado),
            (self.root, ADMIN, self.admin, self.titular),
        ):
            self.client.force_login(actor)
            r = self.client.get(f"{ruta}{acceso.pk}/", **host)
            self.assertContains(r, "Compartir por WhatsApp")
            self.assertContains(r, "Acceso: https://arcadeo.app/")
            self.assertContains(r, f"Usuario: {acceso.usuario.username}")
            self.assertNotContains(r, "Copiar contraseña temporal")
            self.assertNotContains(r, acceso.usuario.password)

    def test_alta_y_credencial_de_un_solo_uso(self):
        r = self.client.post(self.usuarios, dict(usuario="inicial", tipo=self.tipo.pk, nombre="Equipo",
            responsable=True, is_staff=True, activo=True, revision=0, clave_actual="prueba"), **REG)
        self.assertContains(r, "Acceso inicial")
        self.assertIn("no-store", r["Cache-Control"])
        a = AccesoRegional.objects.get(usuario__username="inicial")
        self.assertFalse(a.responsable or a.usuario.is_staff or a.usuario.is_superuser)
        self.assertTrue(a.usuario.debe_cambiar_clave)
        self.assertTrue(a.usuario.check_password(r.context["clave"]))
        self.assertNotContains(self.client.get(self.usuarios, **REG), r.context["clave"])
        self.assertNotIn(r.context["clave"], str(AccesoTecnico.objects.values_list("detalle", flat=True)))

    def test_busqueda_cargo_mfa_historial_y_ambito(self):
        self.modificar(permisos=["observar"])
        self.client.force_login(self.root)
        self.r.titulo_responsable = "Coordinación regional"
        self.r.save()
        r = self.client.get(self.admin, {"buscar": "Aux", "cargo": self.tipo.pk, "estado": "activo", "mfa": "no"}, **ADMIN)
        self.assertContains(r, "Coordinación regional")
        self.assertContains(r, "Actualización de ficha")
        self.assertEqual(list(r.context["pagina"]), [self.delegado])
        self.assertFalse(self.client.get(self.admin, {"mfa": "si"}, **ADMIN).context["pagina"])
        self.assertEqual(self.client.get(self.usuarios, **ADMIN).status_code, 403)
        self.assertEqual(self.client.get(self.admin, **REG).status_code, 403)

    def test_relevo_preserva_residencia_y_revoca_sesion(self):
        self.titular.residencia = self.a.director
        self.titular.save()
        previo = saldo(self.titular.residencia)
        otro = Client()
        otro.force_login(self.u)
        self.assertEqual(otro.get(self.url, **REG).status_code, 200)
        r = self.alta()
        self.assertContains(r, "Acceso inicial")
        self.titular.refresh_from_db()
        self.assertFalse(self.titular.activo)
        self.assertEqual(self.titular.residencia, self.a.director)
        self.assertEqual(saldo(self.titular.residencia), previo)
        self.assertTrue(self.a.director.user.is_active)
        self.assertNotEqual(otro.get(self.url, **REG).status_code, 200)
        self.assertEqual(Usuario.objects.get(pk=self.u.pk).version_sesion, 1)
        nueva = AccesoRegional.objects.get(region=self.r, activo=True, responsable=True)
        self.assertEqual(nueva.usuario.email, "persona@example.org")
        self.assertEqual(nueva.usuario.first_name, "Persona nueva")
        self.assertIsNone(nueva.residencia)
        self.assertTrue(AccesoTecnico.objects.filter(acceso_id=self.titular.pk).exists())

    def test_sustitucion_atomica_y_revision(self):
        self.alta(sustituir=False)
        self.alta(anterior=0)
        self.alta(clave_actual="mal")
        self.alta(usuario="lector")
        self.assertTrue(AccesoRegional.objects.get(pk=self.titular.pk).activo)
        self.assertFalse(Usuario.objects.filter(username="nuevo").exists())
        self.assertEqual(Usuario.objects.get(pk=self.u.pk).version_sesion, 0)

    def test_promocion_de_cuenta_con_residencia(self):
        self.delegado.residencia = self.b.director
        self.delegado.save()
        self.client.force_login(self.root)
        datos = dict(accion="nombrar", sustituir=True, anterior=self.titular.pk, revision=0, clave_actual="prueba")
        resp = self.client.post(f"{self.admin}{self.delegado.pk}/", datos, **ADMIN)
        self.assertEqual(resp.status_code, 302)
        self.delegado.refresh_from_db()
        self.assertTrue(self.delegado.responsable)
        self.assertIsNone(self.delegado.tipo_id)
        self.assertEqual(self.delegado.residencia_id, self.b.director.pk)
        self.assertEqual(self.delegado.usuario_id, self.lector.pk)
        self.assertEqual(AccesoRegional.objects.filter(region=self.r, responsable=True, activo=True).count(), 1)

    def test_suspension_reactivacion_y_restablecimiento_titular(self):
        self.client.force_login(self.root)
        ruta = f"{self.admin}{self.titular.pk}/"
        d = dict(nombre="Responsable", clave_actual="prueba", revision=0, anterior=self.titular.pk)
        self.assertEqual(self.client.post(ruta, d, **ADMIN).status_code, 302)
        with self.assertRaises(PermissionDenied):
            permisos(self.u, self.r.pk)
        d.update(activo=True, revision=1, anterior=0)
        self.assertEqual(self.client.post(ruta, d, **ADMIN).status_code, 302)
        self.assertIn("delegar", permisos(self.u, self.r.pk))
        factor = Factor.objects.create(usuario=self.u, cifrado=b"prueba")
        d.update(accion="restablecer", revision=2)
        r = self.client.post(ruta, d, **ADMIN)
        self.u.refresh_from_db()
        self.assertTrue(self.u.debe_cambiar_clave and self.u.check_password(r.context["clave"]))
        self.assertTrue(Factor.objects.filter(pk=factor.pk).exists())
        self.assertEqual(self.u.version_sesion, 3)

    def test_autoconcesion_titular_y_region_ajena_denegadas(self):
        self.assertEqual(self.client.get(f"{self.usuarios}{self.titular.pk}/", **REG).status_code, 403)
        self.assertEqual(self.client.post(self.admin, {}, **REG).status_code, 403)
        self.assertEqual(self.client.get(f"/regional/{self.otra.pk}/usuarios/", **REG).status_code, 403)
        self.modificar(permisos=["delegar"])
        self.modificar(tipo=TipoRegional.objects.filter(region=self.otra).first().pk)
        self.assertFalse(permisos(self.lector, self.r.pk))
        self.modificar(permisos=list(PERMISOS))
        self.client.force_login(self.lector)
        for url in [self.admin, self.usuarios, self.cargos, f"/regional/administracion/{self.r.pk}/"]:
            self.assertEqual(self.client.post(url, {"accion": "nombrar"}, HTTP_HX_REQUEST="true", **REG).status_code, 403)
        self.assertEqual(self.modificar().status_code, 403)
        self.assertNotIn("delegar", permisos(self.lector, self.r.pk))

    def test_cargo_y_excepcion_individual_son_excluyentes(self):
        ruta = f"{self.cargos}{self.tipo.pk}/"
        d = dict(nombre=self.tipo.nombre, permisos=["observar", "personales"], clave_actual="prueba")
        self.assertEqual(self.client.post(ruta, d, **REG).status_code, 302)
        self.assertEqual(permisos(self.lector, self.r.pk), {"observar", "personales"})
        self.assertEqual(Usuario.objects.get(pk=self.lector.pk).version_sesion, 1)
        self.modificar(permisos=[])
        self.client.post(ruta, {**d, "permisos": ["finanzas"]}, **REG)
        self.assertFalse(permisos(self.lector, self.r.pk))
        self.modificar(individual=False)
        self.assertEqual(permisos(self.lector, self.r.pk), {"finanzas"})

    def test_revocar_sesiones_y_suspender_delegado(self):
        self.modificar(permisos=["observar", "personales"])
        otro = Client()
        otro.force_login(self.lector)
        self.assertEqual(otro.get(self.url, **REG).status_code, 200)
        self.modificar(accion="sesiones")
        self.assertNotEqual(otro.get(self.url, **REG).status_code, 200)
        self.modificar(activo=False)
        self.modificar(activo=True, revision=0)
        with self.assertRaises(PermissionDenied):
            permisos(self.lector, self.r.pk)
        self.modificar(activo=True)
        self.assertFalse(permisos(self.lector, self.r.pk))

    def test_contacto_y_catalogo_de_solo_lectura(self):
        self.modificar(permisos=["editar_casas", "tipos_miembro"])
        self.client.force_login(self.lector)
        url = self.base + "contactos/"
        self.assertEqual(self.client.post(f"{url}{self.a.pk}/", dict(telefono="321", activa=False,
            slug="otro", region=self.otra.pk, director_ve_cuentas_personales=True), **REG).status_code, 302)
        self.a.refresh_from_db()
        self.assertEqual(self.a.telefono, "321")
        self.assertFalse(self.a.director_ve_cuentas_personales)
        self.assertTrue(self.a.activa)
        self.assertEqual(self.a.region_id, self.r.pk)
        self.assertContains(self.client.get(self.base + "perfiles/", **REG), "Residente")
        self.assertEqual(self.client.post(self.base + "perfiles/", {}, **REG).status_code, 403)
        self.assertEqual(self.client.get(self.url, **REG).status_code, 403)

    @override_settings(MFA_OBLIGATORIO=True)
    def test_mfa_se_exige_a_delegados(self):
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get("/regional/", **REG).url, "/cuentas/mfa/")

    def test_historial_personal_inactivo_y_exportacion_independiente(self):
        self.a.suspendida_region = True
        self.a.save()
        self.modificar(permisos=["observar", "personales", "reportes", "pdf"])
        self.client.force_login(self.lector)
        for consulta in [{}, {"miembro": self.m.pk}]:
            resp = self.client.get(self.url, {**consulta, "formato": "pdf"}, **REG)
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(self.url, {"formato": "excel"}, **REG).status_code, 403)
        self.assertEqual(self.client.post(self.url, {}, **REG).status_code, 405)
        self.assertEqual(self.client.get(self.url.replace("personales", "cuentas"), **REG).status_code, 403)
        self.assertEqual(self.client.get(self.url, {"miembro": self.b.director.pk}, **REG).status_code, 404)
        eventos = AccesoTecnico.objects.filter(actor_id=self.lector.pk, casa_id=self.a.pk, detalle__canal="pdf")
        self.assertEqual(eventos.count(), 2)
        self.assertNotIn("Inicio", str(eventos.values_list("detalle", flat=True)))

    def test_cuenta_ajena_requiere_observar_personales_y_formato(self):
        for caps in [["observar"], ["personales"], ["observar", "personales"]]:
            self.modificar(permisos=caps + ["excel"])
            otro = Client()
            otro.force_login(self.lector)
            self.assertEqual(otro.get(self.url, **REG).status_code, 200 if len(caps) == 2 else 403)
            self.assertEqual(otro.get(self.url, {"formato": "excel"}, **REG).status_code, 403)
        self.modificar(permisos=["observar", "personales", "reportes", "excel"])
        self.client.force_login(self.lector)
        r = self.client.get(self.url, {"formato": "excel"}, **REG)
        self.assertTrue(r.content.startswith(b"PK"))

    def test_pendiente_de_activacion_no_se_promueve(self):
        self.lector.debe_cambiar_clave = True
        self.lector.save()
        self.client.force_login(self.root)
        respuesta = self.client.post(f"{self.admin}{self.delegado.pk}/", dict(
            accion="nombrar", revision=0, anterior=self.titular.pk, sustituir=True, clave_actual="prueba"), **ADMIN)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(AccesoRegional.objects.get(pk=self.titular.pk).activo)

    def test_separacion_de_miembros_y_personales(self):
        ruta = f"/regional/identidad/{self.r.pk}/"
        base = ["observar", "reportes", "estadisticas", "comparar"]
        for permiso in ["personales", "miembros"]:
            self.modificar(permisos=base+[permiso])
            otro = Client()
            otro.force_login(self.lector)
            self.assertEqual(otro.get(ruta, **REG).status_code, 200 if permiso == "miembros" else 403)
            self.assertEqual(otro.get(self.url, **REG).status_code, 200 if permiso == "personales" else 403)

    def test_filtro_transferencias_en_analisis(self):
        base = ["observar", "finanzas", "reportes", "estadisticas", "comparar"]
        for extra in [[], ["transferencias"]]:
            self.modificar(permisos=base+extra)
            otro = Client()
            otro.force_login(self.lector)
            resp = otro.get("/regional/analisis/", {"region": self.r.pk}, **REG)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual("Transferencias entre casas" in resp.content.decode(), bool(extra))

    def test_bloqueo_de_privilegios_por_id_ajeno(self):
        ajeno = AccesoRegional.objects.create(usuario=Usuario.objects.create_user("ajeno"), region=self.otra,
                                              tipo=TipoRegional.objects.filter(region=self.otra).first())
        for url in [self.usuarios, self.admin]:
            self.client.force_login(self.u if url == self.usuarios else self.root)
            self.assertEqual(self.client.post(f"{url}{ajeno.pk}/", dict(accion="sesiones", revision=0,
                clave_actual="prueba"), **(REG if url == self.usuarios else ADMIN)).status_code, 404)
        self.assertEqual(Usuario.objects.get(pk=ajeno.usuario_id).version_sesion, 0)


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class SustitucionConcurrenteTests(TransactionTestCase):
    def test_dos_nombramientos_solo_un_relevo(self):
        region = Region.objects.create(nombre="Prueba")
        previo = AccesoRegional.objects.create(region=region, responsable=True,
                                              usuario=Usuario.objects.create_user("anterior"))
        clientes = [Client(), Client()]
        for i, c in enumerate(clientes):
            c.force_login(Usuario.objects.create_superuser(f"general{i}", password="prueba"))
        inicio = Barrier(2, timeout=10)

        def relevar(i):
            try:
                inicio.wait()
                respuesta = clientes[i].post(f"/regional/{region.pk}/responsables/", dict(
                    nombre="Prueba", usuario=f"sucesor{i}", activo=True, revision=0,
                    clave_actual="prueba", anterior=previo.pk, sustituir=True), **ADMIN)
                return b"Acceso inicial" in respuesta.content
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as hilos:
            self.assertEqual(sum(hilos.map(relevar, range(2))), 1)
        self.assertEqual(AccesoRegional.objects.filter(region=region, activo=True, responsable=True).count(), 1)
        self.assertEqual(Usuario.objects.filter(username__startswith="sucesor").count(), 1)
        self.assertEqual(Usuario.objects.get(pk=previo.usuario_id).version_sesion, 1)
