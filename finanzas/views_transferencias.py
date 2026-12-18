from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.mixins import requiere_permiso
from .models import Transferencia
from .transferencias import cuentas, destinos, enviar, resolver


class Operacion(forms.Form):
    accion = forms.ChoiceField(choices=[(a, a) for a in ("enviar", "recibida", "rechazada", "devuelta", "revertir")])
    identificador = forms.UUIDField()
    cuenta = forms.IntegerField(required=False, min_value=1, max_value=2**63-1)
    destino = forms.IntegerField(required=False, min_value=1, max_value=2**63-1)
    monto = forms.DecimalField(max_digits=18, decimal_places=4, required=False)
    fecha = forms.DateField()
    motivo = forms.CharField(required=False, max_length=120)


@never_cache
@requiere_permiso()
@require_http_methods(["GET", "POST", "HEAD"])
def bandeja(request):
    casa = request.organizacion
    if not casa.region_id or not casa.region.activa:
        raise PermissionDenied
    propias = Transferencia.objects.filter(Q(origen=casa) | Q(destino=casa),
        region=casa.region, origen__region=casa.region, destino__region=casa.region)
    if request.method == "POST":
        form = Operacion(request.POST)
        if not form.is_valid():
            messages.error(request, "Revise la fecha, el importe y los datos de la operación.")
        else:
            d = form.cleaned_data
            accion, uid, fecha = d["accion"], d["identificador"], d["fecha"]
            try:
                if accion == "enviar":
                    banco = cuentas(casa).filter(pk=d["cuenta"]).first()
                    if not banco or not d["destino"] or not d["monto"] or not d["motivo"]:
                        raise ValidationError("Faltan datos del envío.")
                    enviar(request.membresia, destino=d["destino"], cuenta=banco.pk, moneda=banco.moneda,
                           monto=d["monto"], referencia=d["motivo"], fecha=fecha, uuid_cliente=uid)
                elif accion == "revertir":
                    t = propias.filter(destino=casa, uuid_cliente=uid).first()
                    if not t:
                        raise PermissionDenied
                    recibido = t.eventos.filter(tipo="recibida").first()
                    if not recibido or not d["motivo"]:
                        raise ValidationError("La reversión exige recepción y motivo.")
                    enviar(request.membresia, destino=t.origen_id, cuenta=recibido.cuenta_id,
                           moneda=t.moneda, monto=t.monto, referencia=d["motivo"], fecha=fecha,
                           uuid_cliente=uuid4(), revierte=t.pk)
                else:
                    resolver(request.membresia, uid, accion, fecha, d["cuenta"], d["motivo"])
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            except IntegrityError:
                messages.error(request, "Conflicto al registrar la operación. Revise el historial.")
            else:
                messages.success(request, "Operación registrada. Consulte el historial.")
        return redirect("finanzas:transferencias")
    bancos = list(cuentas(casa).select_related("caja"))
    operaciones = propias.select_related("origen", "destino", "reversion", "revierte").prefetch_related(
        "eventos__cuenta", "eventos__usuario").order_by("-pk")
    operaciones = Paginator(operaciones, 25).get_page(request.GET.get("pagina"))
    for t in operaciones:
        t.historial = list(t.eventos.all())
        t.ultimo = t.historial[-1]
        t.bancos = [c for c in bancos if c.moneda == t.moneda]
    return render(request, "finanzas/transferencias.html", dict(operaciones=operaciones,
        casa=casa, bancos=bancos, destinos=destinos(casa), uid=uuid4(), hoy=timezone.localdate()))
