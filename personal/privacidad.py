"""Consulta local independiente del cargo administrativo y de la supervisión regional."""
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from core.models import RegistroAuditoria, Usuario
from organizaciones.models import Membresia, Organizacion

CARGOS = ("subdirector", "secretario")


def autorizado(m, casa):
    if not (m and casa and m.activa and m.user_id and m.user.is_active and casa.esta_vigente
            and m.organizacion_id == casa.pk and casa.director_ve_cuentas_personales):
        return False
    return m.es_dueno or bool(
        m.consulta_personal_ajena and m.es_administrador and m.tipo_id and m.tipo.activo
        and m.tipo.organizacion_id == casa.pk and m.tipo.compartido_id
        and m.tipo.compartido.region_id == casa.region_id and m.tipo.compartido.codigo in CARGOS
    )


def consulta(request, objeto, modelo="Membresia"):
    if not autorizado(request.membresia, request.organizacion):
        raise PermissionDenied
    formato = request.GET.get("formato")
    canal = formato if formato in ("pdf", "xlsx") else "pantalla"
    RegistroAuditoria.objects.create(
        usuario=request.user, organizacion=request.organizacion, modelo=modelo, objeto_id=str(objeto),
        accion=RegistroAuditoria.Accion.VER_CUENTA_PERSONAL, descripcion=f"Consulta personal · {canal}")


def cambio(casa_id, actor, objeto, texto):
    RegistroAuditoria.objects.create(
        usuario=actor, organizacion_id=casa_id, accion=RegistroAuditoria.Accion.VISIBILIDAD_CUENTAS,
        modelo="Membresia" if objeto else "Organizacion", objeto_id=str(objeto or casa_id), descripcion=texto)


def registrar_revocacion(m):
    Organizacion.objects.filter(pk=m.organizacion_id).update(revision_privacidad=F("revision_privacidad")+1)
    cambio(m.organizacion_id, None, m.pk, "Autorización revocada por cambio de membresía")


def revocar_equipo(director):
    casa = director.organizacion_id
    equipo = Membresia.objects.filter(organizacion_id=casa, consulta_personal_ajena=True)
    for pk in equipo.values_list("pk", flat=True):
        cambio(casa, None, pk, "Autorización revocada por cambio de director")
    equipo.update(consulta_personal_ajena=False)
    if Organizacion.objects.filter(pk=casa, director_ve_cuentas_personales=True).exists():
        cambio(casa, None, None, "Consulta local APAGADA por cambio de director")
    Organizacion.objects.filter(pk=casa).update(
        revision_privacidad=F("revision_privacidad")+1, director_ve_cuentas_personales=False)


class Seleccion(forms.ModelMultipleChoiceField):
    def label_from_instance(self, m):
        return f"{m.rol_visible} · {m.nombre} (#{m.pk})"


class Privacidad(forms.Form):
    revision = forms.IntegerField(widget=forms.HiddenInput)
    general = forms.BooleanField(required=False, label="Habilitar la consulta local de cuentas ajenas")
    autorizados = Seleccion(queryset=Membresia.objects.none(), required=False,
                            widget=forms.CheckboxSelectMultiple, label="Autorizaciones individuales")
    clave_actual = forms.CharField(strip=False, max_length=256, label="Contraseña actual del director",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "current-password"}))


@never_cache
@login_required
@sensitive_post_parameters("clave_actual")
@require_http_methods(["GET", "POST"])
@transaction.atomic
@sensitive_variables()
def privacidad(request):
    m = request.membresia
    if not m or not m.es_dueno or m.user_id != request.user.pk:
        raise PermissionDenied
    guardar = request.method == "POST"
    casa = request.organizacion
    if guardar:
        casa = Organizacion.objects.select_for_update().get(pk=casa.pk)
        actor = Usuario.objects.select_for_update().get(pk=request.user.pk)
        if (not casa.esta_vigente or not actor.is_active or actor.password != request.user.password
                or actor.version_sesion != request.user.version_sesion or not Membresia.objects.select_for_update(
                    of=("self",)).filter(pk=m.pk, user=actor, organizacion=casa, activa=True, es_dueno=True).exists()):
            raise PermissionDenied
    equipo = Membresia.objects.filter(organizacion=casa, activa=True, es_dueno=False, es_administrador=True,
        user__is_active=True, tipo__activo=True, tipo__organizacion=casa, tipo__compartido__region_id=casa.region_id,
        tipo__compartido__codigo__in=CARGOS).select_related("tipo__compartido", "user")
    if guardar:
        equipo = equipo.select_for_update(of=("self",))
    anteriores = set(Membresia.objects.filter(organizacion=casa, consulta_personal_ajena=True).values_list("pk", flat=True))
    form = Privacidad(request.POST if guardar else None, initial={
        "revision": casa.revision_privacidad, "general": casa.director_ve_cuentas_personales,
        "autorizados": list(anteriores)})
    form.fields["autorizados"].queryset = equipo
    if form.is_valid():
        d = form.cleaned_data
        if not actor.check_password(d["clave_actual"]):
            form.add_error("clave_actual", "Reautenticación incorrecta.")
        elif d["revision"] != casa.revision_privacidad:
            form.add_error(None, "La configuración cambió. Recarga antes de guardar.")
        else:
            request.clave_correcta = True
            nuevos = {x.pk for x in d["autorizados"]} if d["general"] else set()
            if casa.director_ve_cuentas_personales != d["general"]:
                cambio(casa.pk, actor, None, "Consulta local " + ("ENCENDIDA" if d["general"] else "APAGADA"))
            for pk in anteriores ^ nuevos:
                conceder = pk in nuevos
                Membresia.objects.filter(pk=pk, organizacion=casa).update(consulta_personal_ajena=conceder)
                texto = "Autorización revocada"
                if conceder:
                    cargo = next(x.rol_visible for x in d["autorizados"] if x.pk == pk)
                    texto = f"Autorización concedida · {cargo}"
                cambio(casa.pk, actor, pk, texto)
            Organizacion.objects.filter(pk=casa.pk).update(
                director_ve_cuentas_personales=d["general"], revision_privacidad=F("revision_privacidad")+1)
            return redirect(request.path + "?guardado=1")
    eventos = RegistroAuditoria.objects.filter(organizacion=casa,
        accion=RegistroAuditoria.Accion.VISIBILIDAD_CUENTAS).select_related("usuario")[:10]
    return render(request, "personal/privacidad.html", {"form": form, "eventos": eventos})
