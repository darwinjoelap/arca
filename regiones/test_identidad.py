from datetime import timedelta
from io import StringIO

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from core.models import Usuario
from finanzas.tests import LibroMixin
from organizaciones.forms import MiembroCrearForm, MiembroEditarForm, DarAccesoForm
from organizaciones.models import Membresia, NOMBRES_PERMISOS, TipoMiembro
from organizaciones.services import crear_organizacion
from personal.services import saldo
from .models import AccesoRegional, Cargo, Region, TipoCompartido, TipoRegional
from .test_continuidad import DatosCambio, REG


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class IdentidadTests(DatosCambio, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.u)
        self.url = f"/regional/identidad/{self.r.pk}/"

    def alta(self, codigo, actor=None):
        tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo=codigo)
        form = MiembroCrearForm({"tipo": tipo.pk, "nombre_visible": codigo, "username": codigo,
                                 "es_administrador": "on", "con_acceso": "on"},
                                organizacion=self.a, actor=actor or self.a.director)
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def vincular(self, m, usuario=None):
        acceso = AccesoRegional.objects.get(usuario=usuario or self.u)
        resp = self.client.post(self.url, dict(accion="vinculo", confirmar=True, cuenta=acceso.pk, miembro=m.pk), **REG)
        self.assertEqual(resp.status_code, 302)
        acceso.refresh_from_db()
        self.assertEqual(acceso.residencia, m)
        return acceso

    def test_catalogo(self):
        self.assertEqual(TipoCompartido.objects.filter(region=self.r).count(), 6)
        self.assertEqual(set(TipoMiembro.objects.filter(organizacion=self.a).values_list("compartido_id", flat=True)),
                         set(TipoMiembro.objects.filter(organizacion=self.b).values_list("compartido_id", flat=True)))

    def test_directivos(self):
        for m in [self.a.director, self.alta("subdirector"), self.alta("secretario")]:
            self.assertTrue(m.es_residente and m.puede_administrar)
            self.assertTrue(all(m.tiene_permiso(p) for p in NOMBRES_PERMISOS))
        ctx = self.client.get(self.url, **REG).context
        self.assertEqual(ctx["residentes"], 4)
        self.assertEqual(ctx["activos"], 5)

    def test_selector_sin_separadores_en_identificadores(self):
        from django.template.loader import render_to_string
        html = render_to_string("regiones/_casas.html", {"casas": [{"pk": 12345, "nombre": "Ensayo"}],
                                                         "campo": "destino"})
        self.assertIn('value="12345"', html)

    def test_selector_casas_y_cargos(self):
        url = f"/regional/miembros/{self.r.pk}/"
        self.alta("subdirector")
        residente = self.alta("residente")
        ajena = crear_organizacion(nombre="Ajena", region=Region.objects.create(nombre="Otra"),
            usuario_director="dirajena", clave="prueba")[0]
        vista = self.client.get(url, **REG)
        self.assertContains(vista, "Buscar casa")
        self.assertNotContains(vista, "Ajena")
        casa = next(c for c in vista.context["casas"] if c.pk == self.a.pk)
        self.assertEqual((casa.n_residentes, casa.n_dir, casa.n_sub, casa.n_sec), (3, 1, 1, 0))
        directorio = self.client.get(self.url, **REG)
        self.assertContains(directorio, "Membresía residencial existente")
        self.assertNotContains(directorio, "Ajena")
        self.assertContains(directorio, f"origen={self.a.pk}&amp;miembro={residente.pk}")
        datos = {"origen": self.a.pk, "miembro": residente.pk}
        elegir = self.client.get(url, datos, **REG)
        self.assertContains(elegir, "Casa actual")
        self.assertEqual(list(elegir.context["casas"]), [self.b])
        self.assertEqual(self.client.get(url, dict(datos, destino=ajena.pk), **REG).status_code, 404)
        self.assertEqual(self.client.get(url, dict(datos, miembro=self.b.director.pk), **REG).status_code, 404)
        revisar = self.client.get(url, dict(datos, destino=self.b.pk), **REG)
        self.assertContains(revisar, "Tipo de miembro en destino")
        self.assertContains(revisar, "conciliaron las colas")
        self.assertFalse(revisar.context["form"].fields["perfil"].queryset.filter(
            compartido__codigo__in=("director", "secretario", "subdirector")).exists())
        self.b.activa = False
        self.b.save()
        self.assertFalse(self.client.get(url, datos, **REG).context["casas"].exists())
        self.assertEqual(self.client.get(url, dict(datos, destino=self.b.pk), **REG).status_code, 404)

    def test_residente_y_vinculo(self):
        m = self.alta("residente")
        self.vincular(m)
        self.assertFalse(m.puede_administrar)
        self.assertEqual([p for p in NOMBRES_PERMISOS if m.tiene_permiso(p)], ["tiene_cuenta_personal"])
        self.assertNotEqual(m.user, self.u)
        self.client.force_login(m.user)
        self.assertIn(self.client.get(self.url, **REG).status_code, (302, 403, 404))

    def test_sin_usuario(self):
        for codigo in ["cooperador", "supernumerario"]:
            m = self.alta(codigo)
            self.assertFalse(m.user_id or m.es_residente or m.tiene_permiso("tiene_cuenta_personal"))
            self.assertFalse(DarAccesoForm({"username": codigo}, organizacion=self.a, membresia=m).is_valid())

    def test_personalizado(self):
        resp = self.client.post(self.url, dict(accion="tipo", nombre="Archivo", residente=True, acceso=True,
                                               permisos=["puede_ver_reportes"]), **REG)
        self.assertEqual(resp.status_code, 302)
        t = TipoCompartido.objects.get(nombre="Archivo")
        casa = crear_organizacion(nombre="Tercera", region=self.r, usuario_director="d", clave="prueba")[0]
        self.assertTrue(TipoMiembro.objects.get(organizacion=casa, compartido=t).puede_ver_reportes)
        self.assertTrue(self.alta(t.codigo).es_residente)

    def test_actualizar_permisos(self):
        datos = dict(accion="tipo", nombre="Auxiliar", acceso=True, permisos=["puede_ver_reportes"])
        self.client.post(self.url, datos, **REG)
        tipo = TipoCompartido.objects.get(nombre="Auxiliar")
        m = self.alta(tipo.codigo)
        datos.update(actualizar=tipo.pk, permisos=["puede_ver_presupuesto"])
        self.assertEqual(self.client.post(self.url, datos, **REG).status_code, 302)
        m.refresh_from_db()
        self.assertFalse(m.tiene_permiso("puede_ver_reportes"))
        self.assertTrue(m.tiene_permiso("puede_ver_presupuesto"))
        self.assertTrue(TipoMiembro.objects.get(organizacion=self.b, compartido=tipo).puede_ver_presupuesto)

    def test_relevo_con_residencia(self):
        from .administracion import relevo
        m = self.a.director
        self.vincular(m)
        relevo(self.a, {"director": "Nuevo", "usuario": "nuevo"}, "temporal")
        m.refresh_from_db()
        self.assertTrue(m.activa and m.es_residente and m.user.is_active)
        self.assertFalse(m.puede_administrar)
        self.assertEqual(m.accesoregional.usuario, self.u)

    def test_catalogo_local_protegido(self):
        from django.urls import reverse
        u = self.a.director.user
        u.debe_cambiar_clave = False
        u.save()
        self.client.force_login(u)
        host = {"HTTP_HOST": self.a.slug + ".arcadeo.app"}
        self.assertEqual(self.client.get(reverse("organizaciones:tipo_lista"), **host).status_code, 200)
        self.assertEqual(self.client.get(reverse("organizaciones:miembro_lista"), **host).status_code, 200)
        self.assertEqual(self.client.post(reverse("organizaciones:tipo_crear"), {"nombre": "Local"}, **host).status_code, 403)

    def test_delegado(self):
        usuario = Usuario.objects.create_user("delegado")
        tipo = TipoRegional.objects.create(nombre="Secretaría de prueba", region=self.r,
            permisos=["observar", "miembros", "reportes", "estadisticas", "comparar"])
        a = AccesoRegional.objects.create(usuario=usuario, tipo=tipo, region=self.r)
        self.vincular(self.alta("residente"), usuario)
        self.client.force_login(usuario)
        self.assertNotContains(self.client.get(self.url, **REG), "Ingresos USD")
        self.assertEqual(self.client.post(self.url, {"accion": "tipo"}, **REG).status_code, 403)
        a.activo = False
        a.save(update_fields=["activo"])
        self.assertIn(self.client.get(self.url, **REG).status_code, (302, 403, 404))

    def test_no_escalamiento(self):
        sub = self.alta("subdirector")
        tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo="secretario")
        form = MiembroCrearForm({"tipo": tipo.pk, "nombre_visible": "Otra", "username": "otra"},
                                actor=sub, organizacion=self.a)
        self.assertFalse(form.is_valid())
        self.assertFalse(self.alta("residente", sub).es_administrador)

    def test_casa_inactiva(self):
        self.b.suspendida_region = True
        self.b.save()
        self.assertEqual(self.client.get(self.url, **REG).context["residentes"], 1)
        self.assertEqual(self.client.get(self.url, {"estado": "todas"}, **REG).context["residentes"], 2)

    def test_otra_region(self):
        otra = Region.objects.create(nombre="Otra")
        self.assertEqual(self.client.get(f"/regional/identidad/{otra.pk}/", **REG).status_code, 403)
        self.assertFalse(self.client.get(self.url, {"tipo": TipoCompartido.objects.filter(region=otra).first().pk},
                                         **REG).context["filtros"].is_valid())

    def test_traslado_sin_usuario(self):
        m = self.alta("cooperador")
        tipo = TipoMiembro.objects.get(organizacion=self.b, compartido=m.tipo.compartido)
        ves, usd = saldo(m)
        nuevo, clave = self.mover(miembro=m, perfil=tipo, usuario="", ves=str(ves), usd=str(usd))
        self.assertIsNone(clave)
        self.assertIsNone(nuevo.user)
        self.assertFalse(nuevo.movimientos_personales.exists())

    def test_superusuario(self):
        admin = Usuario.objects.create_superuser("plataforma")
        with self.assertRaises(ValidationError):
            Membresia.objects.create(organizacion=self.a, tipo=self.m.tipo, user=admin)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(self.url, HTTP_HOST="admin.arcadeo.app").context["activos"], 3)

    def test_simular_homologacion_sin_cambiar_identidad_ni_saldos(self):
        from django.db import transaction
        from personal.models import MovimientoPersonal

        casa, director, _ = crear_organizacion(nombre="Ejemplo", usuario_director="dir", clave="prueba")
        anterior = TipoMiembro.objects.create(organizacion=casa, nombre="Residente", tiene_cuenta_personal=True)
        fichas = [Membresia.objects.create(organizacion=casa, tipo=anterior, nombre_visible=f"Ejemplo {n}")
                  for n in range(5)]
        ids = [m.pk for m in fichas]
        original = MovimientoPersonal.objects.create(organizacion=casa, membresia=fichas[0],
            tipo="ingreso", monto=5, moneda="USD", tasa=self.tasa, descripcion="Inicio", fecha=timezone.localdate())
        usuarios = Usuario.objects.count()
        with transaction.atomic():
            casa = type(casa).objects.select_for_update().get(pk=casa.pk, region__isnull=True)
            casa.region = self.r
            casa.save(update_fields=["region"])
            self.assertEqual(casa.director.pk, director.pk)
            self.assertTrue(casa.director.es_residente)
            # El nombre heredado coincide con un perfil. Solo el código del plan decide.
            for i, codigo in enumerate(("subdirector", "residente", "residente", "residente")):
                m = Membresia.objects.select_for_update().get(organizacion=casa, pk=ids[i], tipo=anterior)
                acceso = DarAccesoForm({"username": f"ficticio{i}"}, organizacion=casa, membresia=m)
                self.assertTrue(acceso.is_valid(), acceso.errors)
                acceso.save()
                perfil = TipoMiembro.objects.get(organizacion=casa, compartido__region=self.r,
                                                 compartido__codigo=codigo)
                edicion = MiembroEditarForm({"tipo": perfil.pk, "nombre_visible": m.nombre}, membresia=m,
                                            organizacion=casa, actor=casa.director)
                self.assertTrue(edicion.is_valid(), edicion.errors)
                m = edicion.save()
                self.assertEqual(m.es_administrador, codigo == "subdirector")
                self.assertTrue(m.es_residente and m.tiene_permiso("tiene_cuenta_personal"))
                self.assertTrue(m.user.debe_cambiar_clave)
                self.assertFalse(m.consulta_personal_ajena)
            self.assertTrue(Membresia.objects.filter(pk=ids[-1], tipo=anterior, user=None).exists())
            self.assertEqual(Membresia.objects.filter(organizacion=casa).count(), 6)
            self.assertEqual(saldo(fichas[0]), (50, 5))
            transaction.set_rollback(True)
        casa.refresh_from_db()
        self.assertIsNone(casa.region_id)
        self.assertEqual(Membresia.objects.filter(pk__in=ids, tipo=anterior, user=None).count(), 5)
        self.assertEqual(Usuario.objects.count(), usuarios)
        self.assertFalse(Cargo.objects.filter(miembro_id__in=ids).exists())
        original.refresh_from_db()
        self.assertEqual((original.membresia_id, saldo(fichas[0])), (ids[0], (50, 5)))

    def test_informe_previo(self):
        copia = StringIO()
        call_command("revisar_tipos", slug=self.a.slug, stdout=copia)
        self.assertIn("sin coincidencia", copia.getvalue())
        self.m.refresh_from_db()
        self.assertIsNone(self.m.tipo.compartido_id)
        self.assertEqual(saldo(self.m), (200, 20))

    def test_traslado_vinculado(self):
        tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo="residente")
        form = MiembroEditarForm({"tipo": tipo.pk, "nombre_visible": "Uno"}, actor=self.a.director,
                                  organizacion=self.a, membresia=self.m)
        self.assertTrue(form.is_valid(), form.errors)
        a = self.vincular(form.save())
        with self.assertRaises(PermissionDenied):
            self.mover()
        nuevo, _ = self.mover(perfil=TipoMiembro.objects.get(organizacion=self.b, compartido=tipo.compartido))
        a.refresh_from_db()
        self.assertEqual(a.residencia, nuevo)
        self.assertEqual(nuevo.user_id, self.m.user_id)
        self.assertNotEqual(a.usuario_id, nuevo.user_id)
        self.assertFalse(nuevo.es_administrador or nuevo.es_dueno)
        self.assertEqual(saldo(nuevo), (200, 20))
        self.assertEqual(saldo(self.m), (0, 0))
        self.assertEqual(self.client.get(self.url, **REG).context["residentes"], 3)


class AportesTests(LibroMixin, TestCase):
    def test_aporte_sin_usuario(self):
        from .identidad import Filtros, informe
        r = Region.objects.create(nombre="Norte")
        self.org.region = r
        self.org.save()
        tipo = TipoMiembro.objects.get(organizacion=self.org, compartido__codigo="cooperador")
        m = Membresia.objects.create(nombre_visible="Ejemplo", organizacion=self.org, tipo=tipo)
        self.mov("ingreso", miembro=m)
        datos = informe(r, Filtros(r, {}), {"finanzas", "movimientos"})
        self.assertEqual(list(datos["totales"]), [((self.org.nombre, self.org.pk, tipo.compartido), 10)])
        Cargo.objects.filter(miembro=m).update(desde=timezone.now()+timedelta(days=1))
        datos = informe(r, Filtros(r, {}), {"finanzas", "movimientos"})
        self.assertIsNone(list(datos["totales"])[0][0][-1])
