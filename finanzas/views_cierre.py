"""Arqueo de caja y anticipos por rendir (Fase 8). Solo el director y los
administradores. Todo se filtra por `request.organizacion`."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from core.auditoria import registrar
from core.mixins import SUPERVISAR, requiere_permiso
from core.models import RegistroAuditoria

from . import ajustes, services
from .forms import AnticipoForm, AnularForm, ArqueoForm, RendicionForm
from .models import Anticipo, Arqueo, Cuenta

Accion = RegistroAuditoria.Accion


def _errores_al_form(form, error):
    if hasattr(error, "message_dict"):
        for campo, mensajes in error.message_dict.items():
            form.add_error(campo if campo in form.fields else None, mensajes)
    else:
        form.add_error(None, error.messages)


def _saldos(organizacion):
    """{cuenta_id: {"saldo", "moneda"}} para que el formulario muestre el saldo al elegir la cuenta."""
    sumas = services._sumas_por_cuenta(organizacion)
    return {str(c.pk): {"saldo": float(c.saldo_inicial + sumas.get(c.pk, 0)), "moneda": c.moneda}
            for c in Cuenta.objects.filter(organizacion=organizacion, activa=True)}


# --- Arqueos ----------------------------------------------------------------


@requiere_permiso(lectura=SUPERVISAR)
def arqueos(request):
    lista = Arqueo.objects.filter(organizacion=request.organizacion).select_related("cuenta", "cuenta__caja", "realizado_por", "ajuste")
    return render(request, "finanzas/arqueo_lista.html", {"arqueos": lista[:100]})


@requiere_permiso()
def arqueo_nuevo(request):
    organizacion = request.organizacion
    form = ArqueoForm(request.POST or None, organizacion=organizacion, initial={"cuenta": request.GET.get("cuenta")})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            arqueo = services.registrar_arqueo(organizacion=organizacion, cuenta=d["cuenta"], contado=d["contado"],
                                               fecha=d["fecha"], nota=d["nota"], usuario=request.user)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
            return redirect(request.path)
        registrar(request, Accion.REGISTRAR_ARQUEO, modelo="Arqueo", objeto_id=arqueo.pk,
                  descripcion=f"{arqueo.cuenta} · sistema {arqueo.saldo_sistema:.2f} · contado {arqueo.contado:.2f} · "
                  f"diferencia {arqueo.diferencia:+.2f} {arqueo.cuenta.moneda}")
        if arqueo.cuadra:
            messages.success(request, "El arqueo cuadra: lo contado coincide con el sistema.")
        return redirect("finanzas:arqueo_detalle", pk=arqueo.pk)
    return render(request, "finanzas/arqueo_form.html", {"form": form, "saldos": _saldos(organizacion)})


@requiere_permiso(lectura=SUPERVISAR)
def arqueo_detalle(request, pk):
    arqueo = get_object_or_404(
        Arqueo.objects.select_related("cuenta", "cuenta__caja", "realizado_por", "ajuste"), pk=pk, organizacion=request.organizacion)
    return render(request, "finanzas/arqueo_detalle.html", {"a": arqueo})


@requiere_permiso()
@require_POST
def arqueo_ajustar(request, pk):
    arqueo = get_object_or_404(Arqueo, pk=pk, organizacion=request.organizacion)
    try:
        movimiento = services.ajustar_arqueo(arqueo, membresia=request.membresia)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        registrar(request, Accion.AJUSTAR_ARQUEO, modelo="Arqueo", objeto_id=arqueo.pk,
                  descripcion=f"{arqueo.cuenta} · {movimiento.get_tipo_display()} #{movimiento.numero_vale} por "
                  f"{movimiento.moneda} {movimiento.monto:.2f}")
        messages.success(request, f"Ajuste registrado como {movimiento.get_tipo_display().lower()} #{movimiento.numero_vale}. "
                         "El saldo de la cuenta ya coincide con lo contado.")
    return redirect("finanzas:arqueo_detalle", pk=pk)


# --- Anticipos --------------------------------------------------------------


def _visibles(request):
    base = Anticipo.objects.filter(organizacion=request.organizacion)
    if not request.membresia.tiene_permiso(SUPERVISAR) and not request.membresia.puede_administrar:
        base = base.filter(miembro=request.membresia)
    return ajustes.situacion(base)


@login_required
@require_safe
def anticipos(request):
    lista = _visibles(request).select_related(
        "cuenta", "miembro", "miembro__user", "entrega__ejercicio")
    estado = request.GET.get("estado", "")
    if estado in Anticipo.Estado.values:
        lista = lista.filter(estado_actual=estado)
    pendientes = _visibles(request).filter(pendiente_actual__gt=0)
    por_moneda = {}
    for a in pendientes.select_related("cuenta"):
        por_moneda[a.moneda] = por_moneda.get(a.moneda, 0) + a.pendiente_actual
    return render(request, "finanzas/anticipo_lista.html", {
        "anticipos": lista[:150], "estado": estado, "n_pendientes": pendientes.count(), "por_moneda": sorted(por_moneda.items()),
    })


@requiere_permiso()
@transaction.atomic
def anticipo_nuevo(request):
    organizacion = request.organizacion
    form = AnticipoForm(request.POST or None, organizacion=organizacion)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            anticipo = services.entregar_anticipo(
                organizacion=organizacion, cuenta=d["cuenta"], monto=d["monto"], fecha=d["fecha"], motivo=d["motivo"],
                miembro=d["miembro"], tercero=d["tercero"], membresia=request.membresia,
                comprobante=d["comprobante"], uuid_cliente=d["solicitud"])
        except ValidationError as error:
            _errores_al_form(form, error)
        else:
            registrar(request, Accion.ENTREGAR_ANTICIPO, modelo="Anticipo", objeto_id=anticipo.pk,
                      descripcion=f"{anticipo.responsable} · {anticipo.moneda} {anticipo.monto:.2f} · {anticipo.motivo} · "
                      f"egreso #{anticipo.entrega.numero_vale}")
            messages.success(request, f"Anticipo entregado a {anticipo.responsable}. Queda por justificar.")
            return redirect("finanzas:anticipo_detalle", pk=anticipo.pk)
    return render(request, "finanzas/anticipo_form.html", {"form": form, "saldos": _saldos(organizacion)})


def _anticipo(request, pk):
    return get_object_or_404(
        Anticipo.objects.select_related("cuenta", "cuenta__caja", "miembro", "miembro__user", "entrega", "entregado_por"),
        pk=pk, organizacion=request.organizacion)


@login_required
@require_safe
def anticipo_detalle(request, pk):
    a = get_object_or_404(_visibles(request).select_related("entrega__ejercicio"), pk=pk)
    return render(request, "finanzas/anticipo_detalle.html", {
        "a": a, "puede_ajustar": ajustes.autorizado(request.membresia),
        "gastos": a.gastos.select_related("concepto").order_by("pk"),
        "reintegros": a.aplicaciones.filter(tipo="ingreso"),
        "ajustes": ajustes.aprobados().filter(original=a.entrega, organizacion=request.organizacion),
    })


@requiere_permiso()
@transaction.atomic
def anticipo_rendir(request, pk):
    anticipo = _anticipo(request, pk)
    if anticipo.entrega.ejercicio.cerrado:
        messages.info(request, "El ejercicio de entrega está cerrado. Consulte los ajustes del vale.")
        return redirect("finanzas:anticipo_detalle", pk=pk)
    if anticipo.estado != Anticipo.Estado.PENDIENTE:
        messages.info(request, "Este anticipo ya no está por rendir.")
        return redirect("finanzas:anticipo_detalle", pk=pk)
    def formulario(modo):
        return RendicionForm(request.POST if request.method == "POST" and modo == accion else None,
                             organizacion=request.organizacion, auto_id=modo + "_%s",
                             initial={"version": anticipo.version_fondos})

    accion = "r" if request.POST.get("recibido") or request.POST.get("confirmar") else "g"
    formularios = [(modo, formulario(modo)) for modo in "gr"]
    form = dict(formularios)[accion]
    if request.method == "POST" and form.is_valid():
        try:
            services.rendir_anticipo(anticipo, fecha=form.cleaned_data["fecha"], lineas=form.cleaned_data["lineas"],
                                     membresia=request.membresia, version=form.cleaned_data["version"],
                                     recibido=form.cleaned_data["recibido"] or services.CERO,
                                     devolver=form.cleaned_data["devolver"], comprobante=form.cleaned_data["comprobante"])
        except ValidationError as error:
            _errores_al_form(form, error)
        else:
            anticipo.refresh_from_db()
            registrar(request, Accion.RENDIR_ANTICIPO, modelo="Anticipo", objeto_id=anticipo.pk,
                      descripcion=f"{anticipo.responsable} · entregado {anticipo.moneda} {anticipo.monto:.2f} · "
                      f"{len(form.cleaned_data['lineas'])} gasto(s) · recibido {form.cleaned_data['recibido'] or 0} · "
                      f"devolución pendiente {anticipo.devolver_resto}")
            messages.success(request, "Operación registrada. Consulte el saldo pendiente.")
            return redirect("finanzas:anticipo_detalle", pk=pk)
    return render(request, "finanzas/anticipo_rendir.html", {"form": form, "formularios": formularios, "a": _visibles(request).get(pk=pk)})


@requiere_permiso()
@transaction.atomic
def anticipo_anular(request, pk):
    anticipo = _anticipo(request, pk)
    if anticipo.entrega.ejercicio.cerrado:
        messages.info(request, "El ejercicio de entrega está cerrado. Consulte los ajustes del vale.")
        return redirect("finanzas:anticipo_detalle", pk=pk)
    if anticipo.estado != Anticipo.Estado.PENDIENTE:
        messages.info(request, "Solo se anula un anticipo que sigue por rendir.")
        return redirect("finanzas:anticipo_detalle", pk=pk)
    form = AnularForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            if request.POST.get("sin_entrega") != "on":
                raise ValidationError("Confirme que no se llegó a entregar el dinero.")
            services.anular_anticipo(anticipo, usuario=request.user, motivo=form.cleaned_data["motivo"])
        except ValidationError as error:
            _errores_al_form(form, error)
        else:
            registrar(request, Accion.ANULAR_ANTICIPO, modelo="Anticipo", objeto_id=anticipo.pk,
                      descripcion=f"{anticipo.responsable} · {anticipo.moneda} {anticipo.monto:.2f} · Motivo: {form.cleaned_data['motivo']}")
            messages.success(request, "Anticipo anulado: el dinero vuelve a figurar en la cuenta.")
            return redirect("finanzas:anticipo_detalle", pk=pk)
    return render(request, "finanzas/anticipo_anular.html", {"form": form, "a": anticipo})
