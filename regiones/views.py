from datetime import date

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe, require_http_methods

from core.models import Usuario, normalizar_usuario
from finanzas.models import Concepto
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import redirect
from organizaciones.models import Organizacion
from organizaciones.services import clave_temporal
from reportes.exportar import a_excel, a_pdf
from reportes.services import estado_ingresos_egresos
from .models import AccesoRegional, PartidaRegional, Region, TipoRegional, VinculoConcepto
from .services import autorizar, casa_visible, permisos, vincular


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
    permisos = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, required=False, choices=[
        ("Supervisión", [("observar", "Abrir casas en modo de lectura"),
                         ("finanzas", "Consultar ingresos, egresos, cuentas y arqueos"),
                         ("movimientos", "Ver movimientos individuales"),
                         ("personales", "Consultar las cuentas personales de los miembros")]),
        ("Operación", [("inventario", "Ver artículos del inventario"),
                       ("anticipos_cuotas", "Consultar anticipos y cuotas"),
                       ("presupuestos", "Consultar presupuestos y partidas"),
                       ("catalogo", "Publicar y administrar partidas regionales")]),
        ("Informes", [("reportes", "Consultar reportes financieros"),
                      ("pdf", "Descargar reportes PDF"), ("excel", "Descargar reportes Excel"),
                      ("comparar", "Comparar casas"), ("estadisticas", "Ver estadísticas consolidadas"),
                      ("alertas", "Ver alertas regionales")]),
    ])

    class Meta:
        model = TipoRegional
        fields = ["nombre", "permisos"]


class CatalogoForm(forms.ModelForm):
    casas = forms.ModelMultipleChoiceField(queryset=Organizacion.objects.none(), required=False,
                                            widget=forms.CheckboxSelectMultiple, label="Casas destinatarias")
    todas = forms.BooleanField(required=False, initial=True, label="Publicar para todas las casas")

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
                return redirect(f"/regional/{region.pk}/{recurso}/?guardado=1")
    elif recurso in ("usuarios", "responsables"):
        objetos = AccesoRegional.objects.filter(region=region, responsable=responsable)
        obj = get_object_or_404(objetos, pk=pk) if pk else AccesoRegional(region=region, responsable=responsable)
        form = CuentaForm(datos, initial={"activo": obj.activo, "tipo": obj.tipo_id})
        form.fields["tipo"].queryset = TipoRegional.objects.filter(region=region)
        form.fields["tipo"].required = not responsable
        form.fields["usuario"].required = not pk
        if pk:
            form.fields["usuario"].disabled = True
            form.initial["usuario"] = obj.usuario.username
        if responsable:
            form.fields["tipo"].widget = forms.HiddenInput()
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
                    obj.save(update_fields=["activo", "tipo"] if pk else None)
                    if pk:
                        return redirect(f"/regional/{region.pk}/{recurso}/?guardado=1")
            except (ValidationError, IntegrityError):
                clave = None
                form.add_error(None, "Cuenta o asignación no disponible.")
    else:
        raise Http404
    if recurso == "catalogo":
        adopciones = {}
        for partida_id, nombre in VinculoConcepto.objects.filter(
                partida__region=region, concepto__organizacion__region=region
        ).order_by().values_list("partida_id", "concepto__organizacion__nombre").distinct():
            adopciones.setdefault(partida_id, []).append(nombre)
        for item in objetos:
            item.adopciones = adopciones.get(item.pk, [])
    if recurso in ("usuarios", "responsables"):
        objetos = objetos.select_related("usuario", "tipo")
    grupos = form.fields["permisos"].widget.optgroups("permisos", form["permisos"].value() or []) if recurso == "tipos" else []
    return render(request, "regiones/gestion.html", {"form": form, "grupos": grupos, "objetos": objetos,
                  "region": region, "recurso": recurso, "clave": clave, "editando": pk,
                  "caps": permisos(request.user, region.pk)})


@login_required
@require_http_methods(["POST"])
def asociar(request, concepto_id, partida_id):
    if not request.membresia:
        raise PermissionDenied
    try:
        desde = date.fromisoformat(request.POST["desde"]) if request.POST.get("desde") else None
        vincular(request.membresia, concepto_id, partida_id, desde)
    except (ValidationError, IntegrityError, ValueError):
        return HttpResponse(status=400)
    return HttpResponse(status=204)



class AdopcionForm(forms.Form):
    partida = forms.ModelChoiceField(queryset=PartidaRegional.objects.none(), label="Partida regional")
    concepto = forms.ModelChoiceField(queryset=Concepto.objects.none(), required=False, label="Concepto existente")
    nuevo = forms.CharField(required=False, max_length=80, label="O crear un concepto local")
    desde = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(
        format="%Y-%m-%d", attrs={"type": "date"}), label="Vigente desde")

    def clean(self):
        datos = super().clean()
        if bool(datos.get("concepto")) == bool(datos.get("nuevo")):
            raise ValidationError("Elige un concepto existente o escribe uno nuevo.")
        return datos


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def catalogo_local(request):
    casa = request.organizacion
    if not request.membresia or not request.membresia.es_dueno or not casa.region_id or not casa.region.activa:
        raise PermissionDenied
    partidas = PartidaRegional.objects.filter(region=casa.region, activa=True).filter(
        Q(todas=True) | Q(casas=casa)).distinct().order_by("nombre")
    form = AdopcionForm(request.POST if request.method == "POST" else None)
    form.fields["partida"].queryset = partidas
    form.fields["partida"].label_from_instance = lambda p: f"{p.get_tipo_display()} · {p.nombre}"
    form.fields["concepto"].queryset = Concepto.objects.filter(organizacion=casa, activo=True)
    if form.is_valid():
        datos = form.cleaned_data
        partida, concepto = datos["partida"], datos["concepto"]
        try:
            with transaction.atomic():
                if not concepto:
                    if Concepto.objects.filter(organizacion=casa, tipo=partida.tipo, nombre__iexact=datos["nuevo"]).exists():
                        raise ValidationError("Ya existe ese concepto. Selecciónalo en la lista.")
                    concepto = Concepto.objects.create(organizacion=casa, nombre=datos["nuevo"], tipo=partida.tipo)
                vincular(request.membresia, concepto.pk, partida.pk, datos["desde"])
            return redirect("/organizacion/catalogo/?guardado=1")
        except ValidationError as error:
            form.add_error(None, " ".join(error.messages))
        except IntegrityError:
            form.add_error(None, "Ya existe una asociación o un concepto con estos datos.")
    historial = VinculoConcepto.objects.filter(concepto__organizacion=casa).select_related("concepto", "partida")
    return render(request, "regiones/local.html", {"form": form, "historial": historial, "partidas": partidas})
