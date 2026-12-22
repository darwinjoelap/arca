"""Solicitudes y revisión de ajustes en el dominio de la casa."""
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from core.mixins import requiere_permiso
from . import ajustes
from .models import AjusteCierre, Concepto, Movimiento


class Validacion(forms.Form):
    clave_actual = forms.CharField(label="Contraseña actual", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "class": "form-control"}))


class Referencia(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"#{obj.pk} · {obj.get_clase_display()} · {obj.fecha} · {obj.monto}"


class Solicitud(Validacion):
    rectifica = Referencia(queryset=AjusteCierre.objects.none(), required=False, label="Ajuste a rectificar")
    uuid_cliente = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)
    fecha = forms.DateField(initial=timezone.localdate,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    clase = forms.ChoiceField()
    monto = forms.DecimalField(max_digits=18, decimal_places=4)
    concepto = forms.ModelChoiceField(queryset=Concepto.objects.none(), required=False,
                                     label="Concepto de destino para justificación o reclasificación")
    comprobante = forms.CharField(max_length=100, label="Referencia del comprobante")
    motivo = forms.CharField(max_length=250)

    def __init__(self, movimiento, *args):
        super().__init__(*args)
        anticipo = hasattr(movimiento, "anticipo_entregado")
        self.fields["rectifica"].queryset = ajustes.rectificables(movimiento)
        self.fields["clase"].choices = [
            (v, n) for v, n in ajustes.Clase.choices
            if v == ajustes.Clase.RECTIFICAR or (v in ajustes.RENDICION) == anticipo]
        self.fields["concepto"].queryset = Concepto.objects.filter(
            organizacion=movimiento.organizacion, activo=True, tipo=movimiento.tipo,
        ).filter(Q(caja=None) | Q(caja=movimiento.caja)).exclude(pk=movimiento.concepto_id)
        self.order_fields(["fecha", "clase", "rectifica", "monto", "concepto", "comprobante", "motivo", "clave_actual"])
        for campo in self.fields.values():
            campo.widget.attrs["class"] = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"


class Revision(Validacion):
    confirmar = forms.BooleanField(required=False, label="Confirmo la aprobación y el efecto contable de este ajuste.")
    observacion = forms.CharField(max_length=250, label="Fundamento de la decisión",
                                 widget=forms.TextInput(attrs={"class": "form-control"}))


@never_cache
@sensitive_post_parameters("clave_actual")
@requiere_permiso()
@require_http_methods(["GET", "HEAD", "POST"])
def ajustes_cierre(request, pk):
    if not ajustes.autorizado(request.membresia):
        raise PermissionDenied
    original = get_object_or_404(Movimiento.objects.select_related("ejercicio", "cuenta", "anticipo_entregado"),
        organizacion=request.organizacion, pk=pk, ejercicio__cerrado=True, estado="confirmado")
    historial = AjusteCierre.objects.filter(organizacion=request.organizacion, original=original).select_related(
        "solicitante", "revisor", "concepto").order_by("-pk")
    datos = request.POST if request.method == "POST" else None
    accion = request.POST.get("accion", "solicitar")
    solicitar = accion == "solicitar"
    if accion not in ("aprobar", "rechazar", "solicitar"):
        raise PermissionDenied
    form = Solicitud(original, datos if solicitar else None)
    revision = Revision(None if solicitar else datos)
    actual = form if solicitar else revision
    if datos is not None and actual.is_valid():
        campos = actual.cleaned_data.copy()
        clave = campos.pop("clave_actual")
        try:
            if solicitar:
                ajustes.solicitar(request, pk, clave=clave, **campos)
            else:
                try:
                    ident = int(datos.get("solicitud", ""))
                    if not 0 < ident < 2**63:
                        raise ValueError
                except ValueError:
                    raise PermissionDenied
                objeto = get_object_or_404(historial, pk=ident)
                campos["confirmar"] = datos.getlist("confirmar") == ["on"]
                ajustes.resolver(request, objeto.pk, clave=clave, aprobar=accion == "aprobar", **campos)
        except (ValidationError, IntegrityError) as error:
            messages.error(request, " ".join(error.messages) if isinstance(error, ValidationError)
                           else "Conflicto de registro. Verifique el historial antes de reintentar.")
        else:
            messages.success(request, "Solicitud registrada." if solicitar else "Revisión registrada.")
            return redirect("finanzas:ajustes_cierre", pk=pk)
    ajustes.preparar_revision(historial, request.membresia, original)
    for a in historial:
        if a.revisable:
            enviado = datos if not solicitar and datos is not None and datos.get("solicitud") == str(a.pk) else None
            a.form_revision = Revision(enviado, auto_id=f"revision_{a.pk}_%s")
    return render(request, "finanzas/ajustes_cierre.html", {
        "original": original, "historial": historial, "form": form,
        "habilitada": settings.APROBAR_AJUSTES_CIERRE,
    })
