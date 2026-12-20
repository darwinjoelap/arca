from itertools import product
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import RegistroAuditoria, Usuario
from organizaciones.forms import MiembroCrearForm
from organizaciones.models import Membresia, Organizacion, TipoMiembro
from regiones.administracion import relevo
from regiones.models import AccesoTecnico
from regiones.test_continuidad import DatosCambio, REG
from .privacidad import autorizado
from .services import saldo


@override_settings(ALLOWED_HOSTS=[".arcadeo.app", "testserver"])
class PrivacidadTests(DatosCambio, TestCase):
    def setUp(self):
        super().setUp()
        self.host = {"HTTP_HOST": self.a.slug + ".arcadeo.app"}
        self.director = self.a.director
        self.sub, self.secre, self.residente = [self.crear(t) for t in ("subdirector", "secretario", "residente")]
        Usuario.objects.filter(organizacion_cuenta=self.a).update(debe_cambiar_clave=False)
        self.config = reverse("organizaciones:privacidad")
        self.detalle = reverse("personal:cuenta_de_miembro", args=[self.m.pk])
        self.reporte = reverse("personal:reporte_cuentas")
        self.asignaciones = reverse("personal:asignaciones")

    def crear(self, codigo):
        tipo = TipoMiembro.objects.get(organizacion=self.a, compartido__codigo=codigo)
        form = MiembroCrearForm({"tipo": tipo.pk, "nombre_visible": codigo, "username": codigo,
                                 "es_administrador": "on", "con_acceso": "on"},
                                organizacion=self.a, actor=self.director)
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def entrar(self, m):
        m.refresh_from_db()
        self.client.force_login(m.user)

    def guardar(self, *miembros, general=True, **datos):
        self.a.refresh_from_db()
        cuerpo = dict(revision=self.a.revision_privacidad, clave_actual="prueba",
                      autorizados=[m.pk for m in miembros], general=general)
        return self.client.post(self.config, {**cuerpo, **datos}, **self.host)

    def test_matriz_y_cuenta_propia(self):
        for general, sub, secre in product([False, True], repeat=3):
            Organizacion.objects.filter(pk=self.a.pk).update(director_ve_cuentas_personales=general)
            Membresia.objects.filter(pk=self.sub.pk).update(consulta_personal_ajena=sub)
            Membresia.objects.filter(pk=self.secre.pk).update(consulta_personal_ajena=secre)
            for m, permiso in [(self.director, True), (self.sub, sub), (self.secre, secre), (self.residente, False)]:
                with self.subTest(general=general, sub=sub, secre=secre, actor=m.pk):
                    self.entrar(m)
                    self.assertEqual(self.client.get(reverse("personal:cuenta"), **self.host).status_code, 200)
                    esperado = 200 if general and permiso else 403
                    self.assertEqual(self.client.get(self.detalle, HTTP_HX_REQUEST="true",
                                                     **self.host).status_code, esperado)

    def test_solo_director_y_no_otras_casas(self):
        for m in [self.sub, self.secre, self.residente]:
            self.entrar(m)
            self.assertEqual(self.client.get(self.config, **self.host).status_code, 403)
            self.assertEqual(self.guardar(m).status_code, 403)
        self.entrar(self.director)
        for m in [self.b.director, self.residente, self.m, self.director]:
            self.assertTrue(self.guardar(m).context["form"].errors)
        self.assertTrue(self.guardar(self.sub, clave_actual="incorrecta").context["form"].errors)
        self.assertFalse(RegistroAuditoria.objects.filter(accion="visibilidad_cuentas").exists())

    def test_apagar_revoca_y_version_anterior_no_restaura(self):
        self.entrar(self.director)
        anterior = saldo(self.m)
        self.assertEqual(self.guardar(self.sub, self.secre).status_code, 302)
        self.assertEqual(self.guardar(self.sub, general=False).status_code, 302)
        self.assertContains(self.guardar(self.secre, revision=1), "configuración cambió")
        self.assertEqual(self.guardar().status_code, 302)
        self.assertFalse(Membresia.objects.filter(consulta_personal_ajena=True).exists())
        self.assertEqual(saldo(self.m), anterior)
        self.assertEqual(RegistroAuditoria.objects.filter(accion="visibilidad_cuentas").count(), 7)

    def test_saldos_exportaciones_y_bitacora(self):
        self.entrar(self.director)
        self.guardar(self.sub)
        for actor, permitido in [(self.sub, True), (self.secre, False)]:
            self.entrar(actor)
            r = self.client.get(self.asignaciones, **self.host)
            self.assertEqual(r.context["ve"], permitido)
            if not permitido:
                self.assertTrue(all(x["saldo_usd"] is None for x in r.context["miembros"]))
            for url in (self.detalle, self.reporte):
                for formato in ("pdf", "xlsx"):
                    res = self.client.get(url, {"formato": formato}, **self.host)
                    self.assertEqual(res.status_code, 200 if permitido else 403)
                    if permitido:
                        self.assertIn("no-store", res["Cache-Control"])
                        self.assertTrue(res.content.startswith(b"%PDF" if formato == "pdf" else b"PK"))
            self.assertEqual(RegistroAuditoria.objects.filter(usuario=actor.user,
                accion="ver_cuenta_personal").count(), 5 if permitido else 0)
        self.entrar(self.sub)
        otra = reverse("personal:cuenta_de_miembro", args=[self.b.director.pk])
        self.assertEqual(self.client.get(otra, **self.host).status_code, 404)

    def test_el_cambio_de_cargo_revoca_y_no_se_autoconcede(self):
        self.entrar(self.director)
        self.guardar(self.sub)
        self.sub.refresh_from_db()
        self.sub.tipo = self.secre.tipo
        self.sub.save()
        self.sub.consulta_personal_ajena = True
        self.sub.save()
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.consulta_personal_ajena)
        self.assertFalse(autorizado(self.sub, self.b))
        self.assertTrue(RegistroAuditoria.objects.filter(objeto_id=str(self.sub.pk),
            descripcion__contains="cambio de membresía").exists())

    def test_heredado_y_personalizado_sin_privilegio_implicito(self):
        self.entrar(self.director)
        self.guardar()
        self.a.refresh_from_db()
        Membresia.objects.filter(pk=self.m.pk).update(es_administrador=True, consulta_personal_ajena=True)
        self.m.refresh_from_db()
        self.assertFalse(autorizado(self.m, self.a))
        self.assertFalse(self.m.tiene_permiso("consulta_personal_ajena"))

    def test_falla_de_bitacora_impide_lectura_y_cambio(self):
        self.entrar(self.director)
        self.guardar()
        with patch.object(RegistroAuditoria.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.client.get(self.detalle, **self.host)
            with self.assertRaises(RuntimeError):
                self.guardar(self.sub)
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.consulta_personal_ajena)

    def test_relevo_local_no_transfiere_las_autorizaciones(self):
        self.entrar(self.director)
        self.guardar(self.sub, self.secre)
        relevo(self.a, {"usuario": "nuevo", "director": "Ejemplo"}, "prueba")
        self.a.refresh_from_db()
        self.assertFalse(self.a.director_ve_cuentas_personales)
        self.assertFalse(Membresia.objects.filter(organizacion=self.a, consulta_personal_ajena=True).exists())

    def test_denegacion_sin_datos_del_objetivo(self):
        self.entrar(self.secre)
        self.assertEqual(self.client.get(self.detalle, {"formato": "pdf"}, **self.host).status_code, 403)
        registro = AccesoTecnico.objects.get(accion="Consulta personal denegada")
        self.assertEqual(registro.casa_id, self.a.pk)
        self.assertEqual(registro.detalle, {"origen": "local", "estado": 403})
        self.assertFalse(self.secre.tiene_permiso("delegar"))
        self.assertFalse(self.secre.tiene_permiso("personales"))

    def test_cambio_previo_invalida_formulario_de_concesion(self):
        self.entrar(self.director)
        self.sub.tipo = self.secre.tipo
        self.sub.save()
        self.assertContains(self.guardar(self.sub, revision=0), "configuración cambió")
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.consulta_personal_ajena)

    def test_supervision_independiente(self):
        self.client.force_login(self.u)
        r = self.client.get(f"/regional/casas/{self.a.pk}/personales/", {"miembro": self.m.pk}, **REG)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["saldo_miembro"], saldo(self.m)[1])
