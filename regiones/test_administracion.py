from datetime import date, timedelta
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from core.models import Usuario
from finanzas.models import Caja, Cuenta, Movimiento, Transferencia
from finanzas.transferencias import enviar
from organizaciones.models import Ejercicio, Organizacion
from organizaciones.services import crear_organizacion
from .models import AccesoRegional, AccesoTecnico, Region, TipoRegional

CENTRO = {"HTTP_HOST": "arcadeo.app"}
ADMIN = {"HTTP_HOST": "admin.arcadeo.app"}
BASE = "/regional/administracion/"


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class ConsolaTests(TestCase):
    def setUp(self):
        self.r = Region.objects.create(nombre="Región uno")
        self.otra = Region.objects.create(nombre="Región dos")
        self.jefe = Usuario.objects.create_user("gestor", password="prueba")
        self.admin = Usuario.objects.create_superuser("general", password="prueba")
        self.acceso = AccesoRegional.objects.create(region=self.r, usuario=self.jefe, responsable=True)
        self.a, self.director, _ = crear_organizacion(nombre="Arenales", region=self.r,
                                                      usuario_director="director", clave="prueba")
        self.b, _, _ = crear_organizacion(nombre="Estación", region=self.otra,
                                          usuario_director="director_b", clave="prueba")
        self.client.force_login(self.jefe)
        self.url = f"{BASE}{self.r.pk}/"
        self.casa = f"{self.url}{self.a.pk}/"
        self.alta = dict(accion="crear", nombre="Nueva", slug="nueva", usuario="nuevo", director="Responsable",
                         moneda_base="USD", region=self.otra.pk, activa=False, limite_usuarios=40)

    def test_compartir_director_existente(self):
        r = self.client.get(self.casa, **CENTRO)
        self.assertContains(r, "Compartir por WhatsApp")
        self.assertContains(r, f"Usuario: {self.a.director.user.username}")
        self.assertNotContains(r, "Copiar contraseña temporal")

    def test_alta(self):
        r = self.client.post(self.url, self.alta, **CENTRO)
        self.assertContains(r, "https://nueva.arcadeo.app/")
        self.assertContains(r, "Hola, Responsable.")
        self.assertContains(r, "Cargo o tipo: Director")
        self.assertContains(r, "Casa: Nueva")
        self.assertContains(r, "Copiar datos de acceso")
        self.assertIn("no-store", r["Cache-Control"])
        casa = Organizacion.objects.get(slug="nueva")
        self.assertEqual(casa.region, self.r)
        self.assertTrue(casa.director.user.debe_cambiar_clave)
        self.assertTrue(casa.activa)
        self.assertIsNone(casa.limite_usuarios)
        self.assertFalse(Movimiento.objects.exists())

    def test_subdominios(self):
        for slug in ["admin", "arenales", "www", "a.b", "arca"]:
            self.assertEqual(self.client.post(self.url, {**self.alta, "slug": slug}, **CENTRO).status_code, 400)
        self.assertEqual(Organizacion.objects.count(), 2)

    def test_delegado_y_ajenas(self):
        self.assertEqual(self.client.get(f"{self.url}{self.b.pk}/", **CENTRO).status_code, 404)
        self.assertEqual(self.client.post(BASE+"0/", self.alta, **CENTRO).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"accion": "responsable"}, **CENTRO).status_code, 403)
        tipo = TipoRegional.objects.create(region=self.r, nombre="Ver", permisos=["delegar", "observar"])
        self.acceso.responsable = False
        self.acceso.tipo = tipo
        self.acceso.save()
        self.assertEqual(self.client.get(self.url, **CENTRO).status_code, 403)

    def test_general(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(BASE+"0/", **ADMIN), "Región dos")
        self.assertEqual(self.client.get(BASE+"0/", **CENTRO).status_code, 403)
        r = self.client.post(BASE+"0/", dict(accion="responsable", region=self.otra.pk,
                    usuario="segundo", clave_actual="prueba"), **ADMIN)
        self.assertContains(r, "Acceso inicial")
        self.assertTrue(AccesoRegional.objects.get(region=self.otra).responsable)
        casa = Organizacion.objects.create(nombre="Sin región", slug="sin-region")
        self.client.post(f"{BASE}0/{casa.pk}/", dict(accion="asignar", region=self.r.pk,
                         clave_actual="prueba"), **ADMIN)
        casa.refresh_from_db()
        self.assertEqual(casa.region, self.r)

    def test_relevo(self):
        datos = dict(accion="relevo", clave_actual="prueba", usuario="director", director="Nuevo")
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 400)
        self.assertEqual(self.a.director.pk, self.director.pk)
        self.assertContains(self.client.post(self.casa, {**datos, "usuario": "nuevo"}, **CENTRO), "Acceso inicial")
        self.director.refresh_from_db()
        self.assertFalse(self.director.activa)
        self.assertFalse(self.director.user.is_active)
        self.assertEqual(self.a.director.user.username, "nuevo")
        self.assertEqual(self.a.membresias.filter(es_dueno=True).count(), 1)

    def test_restablecer(self):
        antes = self.director.user.password
        self.client.post(self.casa, dict(accion="restablecer", clave_actual="prueba"), **CENTRO)
        self.assertNotEqual(self.a.director.user.password, antes)
        self.assertTrue(self.a.director.user.debe_cambiar_clave)

    def test_pausa(self):
        self.client.post(self.casa, {"accion": "pausar"}, **CENTRO)
        self.a.refresh_from_db()
        self.assertFalse(self.a.esta_vigente)
        self.assertFalse(Organizacion.objects.filter(Organizacion.q_vigente(), pk=self.a.pk).exists())
        self.assertEqual(self.client.get("/", HTTP_HOST="arenales.arcadeo.app").status_code, 403)
        self.client.post(self.casa, {"accion": "reanudar"}, **CENTRO)
        self.a.refresh_from_db()
        self.assertTrue(self.a.esta_vigente)
        self.assertEqual(self.a.director.user.version_sesion, 1)

    def test_restriccion_superior(self):
        for campo, valor in [("activa", False), ("activa_hasta", timezone.localdate()-timedelta(days=1))]:
            self.a.activa = True
            setattr(self.a, campo, valor)
            self.a.save()
            self.assertEqual(self.client.post(self.casa, {"accion": "reanudar"}, **CENTRO).status_code, 400)
            self.a.refresh_from_db()
            self.assertFalse(self.a.esta_vigente)

    def test_transito(self):
        self.b.region = self.r
        self.b.save()
        self.director.user.debe_cambiar_clave = False
        self.director.user.save()
        fecha = timezone.localdate()
        Ejercicio.objects.create(organizacion=self.a, nombre="Actual", fecha_inicio=fecha, fecha_fin=fecha + timedelta(days=1))
        c = Cuenta.objects.create(organizacion=self.a, nombre="Banco", moneda="USD",
                                  caja=Caja.objects.create(organizacion=self.a, nombre="Principal"))
        enviar(self.director, cuenta=c.pk, monto=10, moneda="USD", fecha=fecha, destino=self.b.pk,
               uuid_cliente=uuid4(), referencia="Prueba")
        self.assertEqual(self.client.post(self.casa, {"accion": "pausar"}, **CENTRO).status_code, 400)
        self.assertContains(self.client.get(self.casa+"?baja=1", **CENTRO), "Fondos en tránsito")
        self.a.activa = False
        self.a.save()
        self.assertEqual(Transferencia.objects.count(), 1)

    def datos_baja(self):
        r = self.client.get(self.casa+"?baja=1", **CENTRO)
        self.assertContains(r, "irreversible")
        return dict(accion="eliminar", nombre=self.a.nombre, clave_actual="prueba", acepto="si",
                    respaldo="ensayo", revision=r.context["revision"])

    def evidencia(self):
        from .models import Respaldo
        ahora = timezone.now()
        Respaldo.objects.create(identificador="ensayo", fecha=ahora, expira=ahora+timedelta(days=1),
            sha256="a"*64, verificada=ahora, restaurado=True, procedimiento="Simulación aislada")

    @override_settings(ENSAYO_BAJA=True)
    def test_eliminar_aislada(self):
        self.evidencia()
        datos = self.datos_baja()
        for campo in ["nombre", "acepto", "clave_actual", "revision", "respaldo"]:
            self.assertEqual(self.client.post(self.casa, {**datos, campo: ""}, **CENTRO).status_code, 400)
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 302)
        self.assertFalse(Organizacion.objects.filter(pk=self.a.pk).exists())
        self.assertTrue(Organizacion.objects.filter(pk=self.b.pk).exists())
        self.assertTrue(AccesoTecnico.objects.filter(casa_id=self.a.pk, accion__startswith="Baja").exists())

    def test_referencia_arbitraria_no_autoriza(self):
        self.evidencia()
        datos = self.datos_baja()
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 400)
        with self.settings(ENSAYO_BAJA=True):
            datos["respaldo"] = "inventado"
            self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 400)
        self.assertTrue(Organizacion.objects.filter(pk=self.a.pk).exists())

    @override_settings(ENSAYO_BAJA=True)
    def test_conservacion_anual(self):
        self.evidencia()
        Ejercicio.objects.create(organizacion=self.a, nombre="Cerrado", fecha_inicio=date(2024, 1, 1),
                                 fecha_fin=date(2024, 12, 31), cerrado=True)
        datos = self.datos_baja()
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 400)
        self.assertTrue(Organizacion.objects.filter(pk=self.a.pk).exists())

    @override_settings(ENSAYO_BAJA=True)
    def test_antiguedad(self):
        self.evidencia()
        from cambio.models import TasaCambio
        fecha = timezone.localdate()-timedelta(days=370)
        ej = Ejercicio.objects.create(organizacion=self.a, nombre="Anterior", fecha_inicio=fecha, fecha_fin=fecha + timedelta(days=1))
        caja = Caja.objects.create(organizacion=self.a, nombre="Principal")
        cuenta = Cuenta.objects.create(organizacion=self.a, caja=caja, nombre="Banco", moneda="USD")
        tasa = TasaCambio.objects.create(fecha=fecha, valor=10, fuente="manual")
        Movimiento.objects.create(organizacion=self.a, caja=caja, cuenta=cuenta, ejercicio=ej, tasa=tasa,
            descripcion="Prueba", numero_vale=1, monto=10, fecha=fecha, tipo="egreso", registrado_por=self.director.user)
        self.assertContains(self.client.get(self.casa+"?baja=1", **CENTRO), "Actividad de un año")
        self.assertEqual(self.client.post(self.casa, self.datos_baja(), **CENTRO).status_code, 400)
        self.assertTrue(Movimiento.objects.exists())

    def test_limite(self):
        for _ in range(12):
            self.client.post("/cuentas/login/", {"username": "bloqueo", "password": "prueba"}, **CENTRO)
        self.assertEqual(self.client.post("/cuentas/login/", {"username": "bloqueo"}, **CENTRO).status_code, 429)

    @override_settings(ENSAYO_BAJA=True)
    def test_general_elimina_con_respaldo(self):
        self.evidencia()
        self.client.force_login(self.admin)
        url = f"{BASE}0/{self.a.pk}/"
        r = self.client.get(url+"?baja=1", **ADMIN)
        datos = dict(accion="eliminar", nombre=self.a.nombre, clave_actual="prueba", acepto="si",
                     respaldo="ensayo", revision=r.context["revision"])
        self.assertEqual(self.client.post(url, datos, **ADMIN).status_code, 302)
        self.assertFalse(Organizacion.objects.filter(pk=self.a.pk).exists())

    @override_settings(ENSAYO_BAJA=True)
    def test_inventario_modificado_bloquea(self):
        self.evidencia()
        datos = self.datos_baja()
        Caja.objects.create(organizacion=self.a, nombre="Nueva")
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 400)
        self.assertTrue(Caja.objects.filter(organizacion=self.a).exists())

    def test_edicion_acotada(self):
        datos = {**self.alta, "accion": "editar", "nombre": "Arenales II", "slug": "arenales"}
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 302)
        self.a.refresh_from_db()
        self.assertEqual(self.a.nombre, "Arenales II")
        self.assertEqual(self.a.region, self.r)
        self.assertTrue(self.a.activa)
        self.assertIsNone(self.a.limite_usuarios)

    def test_baja_bloqueada_incluso_tras_liquidacion(self):
        self.test_transito()
        from finanzas.transferencias import resolver
        self.a.activa = True
        self.a.save()
        director = self.b.director
        director.user.debe_cambiar_clave = False
        director.user.save()
        fecha = timezone.localdate()
        Ejercicio.objects.create(organizacion=self.b, nombre="Destino", fecha_inicio=fecha,
                                 fecha_fin=fecha + timedelta(days=1))
        cuenta = Cuenta.objects.create(organizacion=self.b, nombre="Destino", moneda="USD",
                                       caja=Caja.objects.create(organizacion=self.b, nombre="Caja"))
        resolver(director, Transferencia.objects.get().uuid_cliente, "recibida", fecha, cuenta.pk)
        r = self.client.get(self.casa+"?baja=1", **CENTRO)
        self.assertContains(r, "incluso si ya se liquidaron")
        self.assertNotContains(r, 'name="revision"')

    def test_revoca_sesion_al_reactivar(self):
        from django.test import Client
        cliente = Client()
        self.director.user.debe_cambiar_clave = False
        self.director.user.save()
        cliente.force_login(self.director.user)
        self.client.post(self.casa, {"accion": "pausar"}, **CENTRO)
        self.client.post(self.casa, {"accion": "reanudar"}, **CENTRO)
        cliente.get("/", HTTP_HOST="arenales.arcadeo.app")
        self.assertNotIn("_auth_user_id", cliente.session)

    def test_reautenticacion_antes_de_relevo(self):
        datos = dict(accion="relevo", usuario="otro", director="Nuevo", clave_actual="fallo")
        self.assertEqual(self.client.post(self.casa, datos, **CENTRO).status_code, 400)
        self.assertEqual(self.a.director.pk, self.director.pk)
