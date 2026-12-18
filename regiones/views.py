from datetime import date

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe, require_http_methods

from core.models import Usuario, normalizar_usuario
from finanzas.services import resumen_saldos
from organizaciones.models import Organizacion
from organizaciones.services import clave_temporal
from reportes.exportar import a_excel, a_pdf
from reportes.services import estado_ingresos_egresos
from .models import AccesoRegional, PartidaRegional, PERMISOS, Region, TipoRegional
from .services import LECTURAS, autorizar, casa_visible, permisos, vincular


@never_cache
@login_required
@require_safe
def inicio(request):
    u = request.user
    regiones = Region.objects.all()
    casas = Organizacion.objects.all()
    if not u.is_superuser:
        regiones = regiones.filter(activa=True, accesoregional__usuario=u, accesoregional__activo=True)
        ids = [r.pk for r in regiones if "observar" in permisos(u, r.pk)]
        casas = casas.filter(Organizacion.q_vigente(), region_id__in=ids)
    return render(request, "regiones/inicio.html", {"regiones": regiones, "casas": casas})


@never_cache
@login_required
@require_safe
def observar(request, casa_id, seccion):
    if seccion not in LECTURAS:
        raise Http404
    permiso, modelo, campos = LECTURAS[seccion]
    casa = casa_visible(request.user, casa_id, permiso)
    if seccion == "cuentas":
        saldos = resumen_saldos(casa)
        datos = [{"id": item["cuenta"].pk, "nombre": item["cuenta"].nombre,
                  "moneda": item["cuenta"].moneda, "saldo": item["saldo"]}
                 for caja in saldos["cajas"] for item in caja["cuentas"]]
        return JsonResponse({"casa": casa.nombre, "datos": datos})
    filas = modelo.objects.filter(organizacion=casa).order_by("pk").values(*campos)
    return JsonResponse({"casa": casa.nombre, "datos": list(filas)})


@never_cache
@login_required
@require_safe
def informe(request, casa_id, formato):
    formatos = {"pdf": (a_pdf, "application/pdf"), "excel": (
        a_excel, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    if formato not in formatos:
        raise Http404
    casa = casa_visible(request.user, casa_id, "finanzas", "reportes", formato)
    try:
        desde, hasta = (date.fromisoformat(request.GET[k]) for k in ("desde", "hasta"))
    except (KeyError, ValueError):
        return HttpResponse(status=400)
    moneda = request.GET.get("moneda", "USD")
    if desde > hasta or moneda not in ("USD", "VES"):
        return HttpResponse(status=400)
    reporte = estado_ingresos_egresos(casa, desde, hasta, None, moneda)
    exportar, mime = formatos[formato]
    return HttpResponse(exportar(reporte, casa, request.user.username), content_type=mime)


class TipoForm(forms.ModelForm):
    permisos = forms.MultipleChoiceField(choices=[(p, p) for p in PERMISOS], required=False)

    class Meta:
        model = TipoRegional
        fields = ["nombre", "permisos"]


class CatalogoForm(forms.ModelForm):
    class Meta:
        model = PartidaRegional
        fields = ["nombre", "descripcion", "tipo", "referencia", "moneda", "todas", "casas", "activa"]


class CuentaForm(forms.Form):
    usuario = forms.CharField(max_length=150, required=False)
    tipo = forms.ModelChoiceField(queryset=TipoRegional.objects.none(), required=False)
    activo = forms.BooleanField(required=False)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def gestionar(request, region_id, recurso, pk=None):
    region = get_object_or_404(Region, pk=region_id, activa=True)
    responsable = recurso == "responsables"
    if responsable:
        if not request.user.is_superuser:
            raise PermissionDenied
    else:
        autorizar(request.user, region_id, "catalogo" if recurso == "catalogo" else "delegar")
    datos = request.POST if request.method == "POST" else None
    clave = None
    if recurso in ("tipos", "catalogo"):
        modelo, formulario = (TipoRegional, TipoForm) if recurso == "tipos" else (PartidaRegional, CatalogoForm)
        objetos = modelo.objects.filter(region=region)
        obj = get_object_or_404(objetos, pk=pk) if pk else modelo(region=region)
        form = formulario(datos, instance=obj)
        if recurso == "catalogo":
            form.fields["casas"].queryset = Organizacion.objects.filter(region=region)
            if pk:
                form.fields["tipo"].disabled = True
        if form.is_valid():
            if objetos.exclude(pk=pk).filter(nombre__iexact=obj.nombre, **(
                    {"tipo": obj.tipo} if recurso == "catalogo" else {})).exists():
                form.add_error("nombre", "Nombre ya utilizado.")
            else:
                form.save()
    elif recurso in ("usuarios", "responsables"):
        objetos = AccesoRegional.objects.filter(region=region, responsable=responsable)
        obj = get_object_or_404(objetos, pk=pk) if pk else AccesoRegional(region=region, responsable=responsable)
        form = CuentaForm(datos, initial={"activo": obj.activo, "tipo": obj.tipo_id})
        form.fields["tipo"].queryset = TipoRegional.objects.filter(region=region)
        form.fields["tipo"].required = not responsable
        form.fields["usuario"].required = not pk
        if form.is_valid():
            try:
                with transaction.atomic():
                    if not pk:
                        clave = clave_temporal()
                        usuario = Usuario(username=normalizar_usuario(form.cleaned_data["usuario"]), debe_cambiar_clave=True)
                        usuario.set_password(clave)
                        usuario.full_clean()
                        usuario.save()
                        obj.usuario = usuario
                    obj.tipo = None if responsable else form.cleaned_data["tipo"]
                    obj.activo = form.cleaned_data["activo"]
                    obj.full_clean()
                    obj.save()
            except (ValidationError, IntegrityError):
                clave = None
                form.add_error(None, "Cuenta o asignación no disponible.")
    else:
        raise Http404
    return render(request, "regiones/gestion.html", {"form": form, "objetos": objetos,
                  "region": region, "recurso": recurso, "clave": clave})


@login_required
@require_http_methods(["POST"])
def asociar(request, concepto_id, partida_id):
    if not request.membresia:
        raise PermissionDenied
    try:
        vincular(request.membresia, concepto_id, partida_id)
    except (ValidationError, IntegrityError):
        return HttpResponse(status=400)
    return HttpResponse(status=204)
