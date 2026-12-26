from django.test import TestCase, override_settings

from organizaciones.models import Organizacion


@override_settings(ALLOWED_HOSTS=[".arcadeo.app"])
class VisibilidadLoginTests(TestCase):
    def test_accesos_comparten_control_sin_cambiar_campo(self):
        Organizacion.objects.create(nombre="Casa de prueba", slug="prueba")
        for host, ruta in (("admin.arcadeo.app", "/cuentas/login/"),
                           ("arcadeo.app", "/cuentas/login/"),
                           ("prueba.arcadeo.app", "/prueba/")):
            with self.subTest(host=host):
                r = self.client.get(ruta, HTTP_HOST=host)
                self.assertContains(r, "js/mostrar-clave.js", count=1)
                self.assertContains(r, 'type="password"', count=1)
                self.assertContains(r, 'autocomplete="current-password"')
                self.assertContains(r, 'name="password"')
