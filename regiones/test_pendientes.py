from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Usuario
from organizaciones.forms import MiembroCrearForm, MiembroEditarForm
from organizaciones.models import Membresia, TipoMiembro
from personal.models import MovimientoPersonal
from personal.services import saldo
from .identidad import candidatos
from .models import Cargo
from .test_continuidad import DatosCambio


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class PendientesTests(DatosCambio, TestCase):
    def setUp(self):
        super().setUp()
        self.tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo="residente")
        self.ficha = Membresia.objects.create(
            organizacion=self.a, nombre_visible="Ejemplo", tipo=self.tipo)
        self.url = reverse("organizaciones:miembro_dar_acceso", args=[self.ficha.pk])

    def entrar(self, m):
        m.user.debe_cambiar_clave = False
        m.user.save(update_fields=["debe_cambiar_clave"])
        self.client.force_login(m.user)
        self.host = {"HTTP_HOST": m.organizacion.slug + ".arcadeo.app"}

    def test_clasificacion_conserva_cuenta_y_cargos(self):
        anterior = TipoMiembro.objects.create(organizacion=self.a, nombre="Anterior", tiene_cuenta_personal=True)
        m = Membresia.objects.create(organizacion=self.a, nombre_visible="Ejemplo", tipo=anterior)
        mov = MovimientoPersonal.objects.create(organizacion=self.a, membresia=m, fecha=timezone.localdate(),
            tipo="ingreso", monto=20, moneda="USD", tasa=self.tasa, descripcion="Prueba")
        previos = list(Cargo.objects.filter(miembro=m).values_list("pk", flat=True))
        usuarios = Usuario.objects.count()
        f = MiembroEditarForm({"nombre_visible": m.nombre, "tipo": self.tipo.pk},
                              actor=self.a.director, organizacion=self.a, membresia=m)
        self.assertTrue(f.is_valid(), f.errors)
        f.save()
        m.refresh_from_db()
        self.assertTrue(m.activacion_pendiente and m.es_residente and m.tiene_permiso("tiene_cuenta_personal"))
        self.assertFalse(m.puede_administrar or candidatos(self.r).filter(pk=m.pk).exists())
        self.assertEqual(Usuario.objects.count(), usuarios)
        self.assertEqual(Cargo.objects.filter(miembro=m, pk__in=previos).count(), len(previos))
        self.assertTrue(Cargo.objects.filter(miembro=m, tipo=self.tipo.compartido).exists())
        self.assertEqual(saldo(m), (200, 20))
        self.assertEqual(MovimientoPersonal.objects.get(pk=mov.pk).membresia_id, m.pk)

    def test_activacion_unica_direccion(self):
        self.entrar(self.a.director)
        antes = Usuario.objects.count()
        self.assertContains(self.client.get(reverse("organizaciones:miembro_lista"), **self.host),
                            "Activación pendiente")
        self.assertEqual(self.client.post(self.url, {"username": "DirEctorSegunda"}, **self.host).status_code, 200)
        self.ficha.refresh_from_db()
        self.assertIsNone(self.ficha.user_id)
        r = self.client.post(self.url, {"username": "Nuevo"}, **self.host)
        self.assertEqual(r.status_code, 200)
        self.ficha.refresh_from_db()
        self.assertEqual(self.ficha.user.username, "nuevo")
        self.assertTrue(self.ficha.user.debe_cambiar_clave)
        self.assertFalse(self.ficha.activacion_pendiente or self.ficha.puede_administrar)
        self.assertEqual(self.client.post(self.url, {"username": "otro"}, **self.host).status_code, 302)
        self.assertEqual(Usuario.objects.count(), antes + 1)
        self.ficha.user = None
        with self.assertRaises(ValidationError):
            self.ficha.save()

    def test_aislamiento_y_directiva(self):
        self.entrar(self.b.director)
        self.assertEqual(self.client.post(self.url, {"username": "otro"}, **self.host).status_code, 404)
        for codigo in ("subdirector", "secretario"):
            tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo=codigo)
            with self.assertRaises(ValidationError):
                Membresia.objects.create(organizacion=self.a, tipo=tipo, nombre_visible="Prueba", es_administrador=True)
            alta = MiembroCrearForm({"nombre_visible": codigo, "tipo": tipo.pk, "username": codigo},
                                    organizacion=self.a, actor=self.a.director)
            self.assertTrue(alta.is_valid(), alta.errors)
            self.entrar(alta.save())
            self.assertEqual(self.client.post(self.url, {"username": "otro"}, **self.host).status_code, 403)
        self.ficha.refresh_from_db()
        self.assertIsNone(self.ficha.user_id)

    def test_alta_y_traslado_pendiente(self):
        antes = Usuario.objects.count()
        alta = MiembroCrearForm({"nombre_visible": "Ficha", "tipo": self.tipo.pk},
                                organizacion=self.a, actor=self.a.director)
        self.assertTrue(alta.is_valid(), alta.errors)
        m = alta.save()
        self.assertTrue(m.activacion_pendiente)
        destino = TipoMiembro.objects.get(organizacion=self.b, compartido=self.tipo.compartido)
        nuevo, clave = self.mover(miembro=m, perfil=destino, ves="0", usd="0")
        m.refresh_from_db()
        self.assertFalse(m.activa or clave or nuevo.user_id)
        self.assertTrue(nuevo.activacion_pendiente)
        self.assertEqual(Usuario.objects.count(), antes)
        self.assertEqual(saldo(nuevo), (0, 0))
