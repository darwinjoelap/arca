"""Identidad común con credenciales independientes por origen."""
from collections import Counter, defaultdict
from uuid import uuid4

from django import forms
from django.conf import settings
from django.core import signing
from django.core.paginator import Paginator
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from core.models import Usuario
from finanzas.models import Movimiento
from organizaciones.models import Membresia, NOMBRES_PERMISOS, Organizacion, PERMISOS, TipoMiembro
from .administracion import auditar, responsable
from .catalogo import publicar
from .mfa import confirmado
from .models import AccesoRegional, AccesoTecnico, Cargo, Factor, Region, TipoCompartido, TrasladoMiembro
from .services import permisos


class Perfil(forms.Form):
    actualizar = forms.ModelChoiceField(queryset=TipoCompartido.objects.none(), required=False,
        label="Tipo adicional", empty_label="Crear uno nuevo", widget=forms.Select(attrs={"class": "form-select"}))
    nombre = forms.CharField(max_length=60, widget=forms.TextInput(attrs={"class": "form-control"}))
    residente = forms.BooleanField(required=False)
    acceso = forms.BooleanField(required=False, label="Acceso local")
    permisos = forms.MultipleChoiceField(choices=[(p, n) for p, n, _ in PERMISOS],
                                         widget=forms.CheckboxSelectMultiple, required=False)

    def clean(self):
        datos = super().clean()
        derechos = datos.get("permisos", [])
        if derechos and not datos.get("acceso"):
            raise ValidationError("Los permisos requieren acceso local.")
        if "puede_supervisar" in derechos and any(p.startswith(("puede_registrar", "puede_gestionar")) for p in derechos):
            raise ValidationError("La supervisión es de solo lectura.")
        return datos


class Opcion(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        if isinstance(obj, AccesoRegional):
            return obj.usuario.username
        return f"{obj.organizacion.nombre} · {obj.nombre} · #{obj.pk}"


class Vinculo(forms.Form):
    cuenta = Opcion(queryset=AccesoRegional.objects.none())
    miembro = Opcion(queryset=Membresia.objects.none(), label="Número de membresía en el directorio",
                     widget=forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 9223372036854775807}))
    confirmar = forms.BooleanField(label="Verifiqué que ambos accesos pertenecen a la misma persona.")

    def __init__(self, region, *args):
        super().__init__(*args)
        self.fields["cuenta"].queryset = AccesoRegional.objects.filter(
            region=region, activo=True, usuario__is_active=True, residencia=None).select_related("usuario")
        self.fields["miembro"].queryset = candidatos(region)
        self.fields["cuenta"].widget.attrs["class"] = "form-select"


def candidatos(region):
    return Membresia.objects.filter(
        Q(es_dueno=True) | Q(tipo__compartido__region=region, tipo__compartido__residente=True,
                             tipo__activo=True, tipo__tiene_cuenta_personal=True),
        organizacion__region=region, activa=True, accesoregional=None, user__is_active=True,
        user__organizacion_cuenta_id=F("organizacion_id"), user__is_superuser=False,
    ).select_related("user", "organizacion")


@transaction.atomic
def guardar(actor, region, accion, datos):
    region = Region.objects.select_for_update().get(pk=region.pk, activa=True)
    if actor.is_superuser or "delegar" not in permisos(actor, region.pk):
        raise PermissionDenied
    responsable(actor, region)
    if accion == "tipo":
        previo = datos.pop("actualizar")
        if previo:
            tipo = get_object_or_404(TipoCompartido.objects.select_for_update(), pk=previo.pk, region=region)
            if tipo.administrativo or len(tipo.codigo) != 32:
                raise PermissionDenied
            if (datos["nombre"] != tipo.nombre or tipo.acceso != datos["acceso"]
                    or tipo.residente != datos["residente"]
                    or ("tiene_cuenta_personal" in datos["permisos"]) != ("tiene_cuenta_personal" in tipo.permisos)):
                raise ValidationError("Conserve nombre, acceso, residencia y cuenta para proteger los históricos.")
            if "puede_supervisar" in datos["permisos"] and "puede_supervisar" not in tipo.permisos:
                raise ValidationError("Cree un perfil de supervisión y asigne expresamente a sus miembros.")
            tipo.permisos = datos["permisos"]
            tipo.save(update_fields=["permisos"])
            TipoMiembro.objects.filter(compartido=tipo, organizacion__region=region).update(
                **{p: p in tipo.permisos for p in NOMBRES_PERMISOS})
            auditar(actor, None, f"Permisos de tipo regional {tipo.pk}")
            return
        tipo = TipoCompartido.objects.create(region=region, codigo=uuid4().hex, **datos)
        for casa in Organizacion.objects.filter(region=region):
            publicar(casa, tipo, TipoMiembro)
        auditar(actor, None, f"Alta de tipo regional {tipo.pk}")
    else:
        cuenta = get_object_or_404(AccesoRegional.objects.select_for_update(), pk=datos["cuenta"].pk,
                                   region=region, activo=True, residencia=None)
        cuenta.residencia = get_object_or_404(candidatos(region).select_for_update(of=("self",)),
                                              pk=datos["miembro"].pk)
        cuenta.clean()
        cuenta.save(update_fields=["residencia"])
        AccesoTecnico.objects.create(actor_id=actor.pk, casa_id=cuenta.residencia.organizacion_id,
            region_id=region.pk, acceso_id=cuenta.pk, accion=f"Residencia regional {cuenta.pk}")


class Correccion(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput, max_length=512)
    miembro = Opcion(queryset=Membresia.objects.none(), label="Número de la membresía correcta",
                     widget=forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 9223372036854775807}))
    usuario = forms.CharField(label="Usuario local de la nueva ficha", max_length=150)
    casa = forms.CharField(label="Subdominio de la casa (sin .arcadeo.app)", max_length=60)
    motivo = forms.ChoiceField(choices=[("", "Seleccione el motivo"), ("identidad", "Identidad incorrecta"),
                                        ("casa", "Casa incorrecta"), ("ficha", "Membresía incorrecta")])
    confirmar = forms.BooleanField(label="Comprobé la identidad y ambas fichas. Se conserva todo el historial.")
    clave_actual = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
                                   label="Contraseña actual del responsable", max_length=256)

    def __init__(self, region, actor, cuenta, datos):
        super().__init__(datos)
        self.fields["miembro"].queryset = candidatos(region)
        self.fields["revision"].initial = firmar(actor, region, cuenta)


def firmar(actor, region, cuenta):
    return signing.dumps([actor.pk, actor.version_sesion, region.pk, cuenta.pk, cuenta.residencia_id],
                         salt="arca.residencia")


@transaction.atomic
@sensitive_variables()
def corregir(request, region, cuenta_id, datos):
    actor = Usuario.objects.select_for_update().get(pk=request.user.pk)
    if (actor.is_superuser or actor.password != request.user.password or
            actor.version_sesion != request.user.version_sesion or "delegar" not in permisos(actor, region.pk)):
        raise PermissionDenied
    region = get_object_or_404(Region.objects.select_for_update(), pk=region.pk, activa=True)
    responsable(actor, region)
    if (settings.MFA_OBLIGATORIO or Factor.objects.filter(usuario=actor).exists()) and not confirmado(request):
        raise PermissionDenied
    if not actor.check_password(datos["clave_actual"]):
        raise ValidationError("Reautenticación incorrecta.")
    request.clave_correcta = True
    cuenta = get_object_or_404(AccesoRegional.objects.select_for_update(), region=region, activo=True,
                               pk=cuenta_id, residencia__isnull=False)
    try:
        sello = signing.loads(datos["revision"], salt="arca.residencia", max_age=600)
    except signing.BadSignature:
        sello = None
    if sello != [actor.pk, actor.version_sesion, region.pk, cuenta.pk, cuenta.residencia_id]:
        raise ValidationError("La revisión cambió o caducó. Consulte de nuevo la residencia.")
    previa = get_object_or_404(Membresia.objects.select_for_update(of=("self",)),
                               organizacion__region=region, pk=cuenta.residencia_id)
    nueva = get_object_or_404(candidatos(region).select_for_update(of=("self",)), pk=datos["miembro"].pk)
    if (nueva.user.username != datos["usuario"] or nueva.organizacion.slug != datos["casa"]
            or not datos.get("confirmar") or datos["motivo"] not in ("identidad", "casa", "ficha")):
        raise ValidationError("No coinciden la nueva ficha, el usuario y la casa.")
    cuenta.residencia = nueva
    cuenta.clean()
    cuenta.save(update_fields=["residencia"])
    # El vínculo no otorga permisos. Registrar ambos extremos sin nombres ni importes.
    for m, sentido in ((previa, "origen"), (nueva, "destino")):
        AccesoTecnico.objects.create(actor_id=actor.pk, casa_id=m.organizacion_id,
            region_id=region.pk, acceso_id=cuenta.pk,
            accion=f"Residencia {cuenta.pk} · {sentido} {m.pk} · {datos['motivo']}")


class Filtros(forms.Form):
    casa = forms.ModelChoiceField(queryset=Organizacion.objects.none(), required=False, empty_label="Todas las casas")
    tipo = forms.ModelChoiceField(queryset=TipoCompartido.objects.none(), required=False, empty_label="Todos los tipos")
    buscar = forms.CharField(required=False, max_length=120)
    estado = forms.ChoiceField(required=False, choices=[("", "Casas vigentes"), ("todas", "Todas con historial"),
                                                       ("inactivas", "Casas sin vigencia")])

    def __init__(self, region, *args):
        super().__init__(*args)
        self.fields["casa"].queryset = Organizacion.objects.filter(region=region)
        self.fields["tipo"].queryset = TipoCompartido.objects.filter(region=region)
        for campo in self.fields.values():
            campo.widget.attrs["class"] = "form-control"


def acreditado(historial, fecha):
    # Sin hora contable solo es inequívoca el alta inicial de una nueva membresía.
    anterior = None
    for evento in historial:
        dia = timezone.localdate(evento.desde)
        if dia > fecha:
            break
        if dia == fecha and (anterior or timezone.localdate(evento.miembro.creada_en) != dia):
            return None
        anterior = evento
    return anterior.tipo if anterior and anterior.activo else None


def informe(region, filtros, caps):
    if not filtros.is_valid():
        return {}
    d = filtros.cleaned_data
    base = Membresia.objects.filter(organizacion__region=region).exclude(user__is_superuser=True)
    if d["estado"] != "todas":
        vigente = Organizacion.q_vigente("organizacion__")
        base = base.filter(vigente if not d["estado"] else ~vigente)
    if d["casa"]:
        base = base.filter(organizacion=d["casa"])
    if d["buscar"]:
        base = base.filter(Q(nombre_visible__icontains=d["buscar"]) | Q(user__username__icontains=d["buscar"])
                           | Q(user__first_name__icontains=d["buscar"]))
    tipos = {t.pk: t for t in TipoCompartido.objects.filter(region=region)}
    director = next(t for t in tipos.values() if t.codigo == "director")
    # El tipo de la ficha y el del ingreso pueden corresponder a épocas distintas.
    fichas = base
    if d["tipo"]:
        fichas = base.filter(es_dueno=True) if d["tipo"] == director else base.filter(
            es_dueno=False, tipo__compartido=d["tipo"])
    resumen = fichas.filter(activa=True).order_by().values(
        "organizacion_id", "organizacion__nombre", "es_dueno", "tipo__compartido_id"
    ).annotate(n=Count("pk")).order_by("organizacion__nombre", "organizacion_id", "-es_dueno", "tipo__compartido_id")
    distribucion = Counter()
    residentes = activos = 0
    for grupo in resumen:
        tipo = director if grupo["es_dueno"] else tipos.get(grupo["tipo__compartido_id"])
        n = grupo["n"]
        activos += n
        if tipo and tipo.residente:
            residentes += n
        casa = f'{grupo["organizacion__nombre"]} · #{grupo["organizacion_id"]}'
        distribucion[(casa, tipo)] += n

    pagina = Paginator(fichas.select_related("organizacion", "tipo__compartido", "user").order_by(
        "organizacion__nombre", "organizacion_id", "-es_dueno", "nombre_visible", "pk"), 30
    ).get_page(filtros.data.get("pagina"))
    seleccion = [m.pk for m in pagina]
    totales, individual = Counter(), Counter()
    financiero = {"finanzas", "movimientos"} <= caps
    eventos = Q(miembro_id__in=seleccion)
    if financiero:
        ingresos = Movimiento.objects.ordinarios().filter(miembro__in=base, organizacion_id=F("miembro__organizacion_id"),
            tipo="ingreso", estado="confirmado").order_by()
        eventos |= Q(miembro_id__in=ingresos.values("miembro_id"))
    historial = defaultdict(list)
    for evento in Cargo.objects.filter(eventos).select_related("tipo", "miembro").order_by("desde", "pk"):
        historial[evento.miembro_id].append(evento)
    if financiero:
        por_dia = ingresos.values("miembro_id", "organizacion__nombre", "organizacion_id", "fecha").annotate(
            usd=Sum("monto_usd"))
        for fila in por_dia.iterator(chunk_size=1000):
            pk = fila["miembro_id"]
            tipo = acreditado(historial[pk], fila["fecha"])
            if not d["tipo"] or d["tipo"] == tipo:
                totales[(fila["organizacion__nombre"], fila["organizacion_id"], tipo)] += fila["usd"]
                if pk in seleccion:
                    individual[pk] += fila["usd"]
    filas = [(m, historial[m.pk], individual[m.pk]) for m in pagina]
    cambios = TrasladoMiembro.objects.filter(region=region, origen__organizacion__region=region,
        destino__organizacion__region=region).filter(Q(origen_id__in=seleccion) |
        Q(destino_id__in=seleccion)).select_related(
            "origen__organizacion", "destino__organizacion", "origen__user")
    return dict(pagina=pagina, filas=filas, activos=activos, residentes=residentes, distribucion=distribucion.items(),
                cambios=cambios, financiero=financiero, totales=totales.items())


@sensitive_post_parameters("clave_actual")
@never_cache
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def identidad(request, region_id):
    caps = permisos(request.user, region_id)
    if not {"observar", "miembros", "reportes", "comparar", "estadisticas"} <= caps:
        raise PermissionDenied
    region = get_object_or_404(Region, pk=region_id, activa=True)
    filtros = Filtros(region, request.GET)
    ctx = dict(region=region, caps=caps, recurso="identidad", titulo="Miembros", filtros=filtros)
    if request.method == "POST" and "delegar" not in caps:
        raise PermissionDenied
    if "delegar" in caps:
        accion = request.POST.get("accion")
        perfil = Perfil(request.POST if accion == "tipo" else None)
        perfil.fields["actualizar"].queryset = TipoCompartido.objects.filter(
            region=region, codigo__regex=r"^[a-f0-9]{32}$")
        vinculo = Vinculo(region, request.POST if accion == "vinculo" else None)
        ctx.update(perfil=perfil, vinculo=vinculo, tipos=TipoCompartido.objects.filter(region=region),
                   equipo=AccesoRegional.objects.filter(region=region, activo=True).select_related(
                       "usuario", "residencia__organizacion", "residencia__user"))
        actual = None
        if "corregir" in request.GET or accion == "corregir":
            try:
                pk = int(request.GET.get("corregir", ""))
                if not 0 < pk < 2**63:
                    raise ValueError
            except ValueError:
                raise PermissionDenied
            actual = get_object_or_404(AccesoRegional.objects.select_related(
                "usuario", "residencia__organizacion", "residencia__user"),
                pk=pk, region=region, activo=True, residencia__organizacion__region=region)
            ctx["actual"] = actual
            ctx["correccion"] = Correccion(region, request.user, actual,
                                           request.POST if accion == "corregir" else None)
        if request.method == "POST":
            form = {"tipo": perfil, "vinculo": vinculo, "corregir": ctx.get("correccion")}.get(accion)
            if not form:
                raise PermissionDenied
            if form.is_valid():
                try:
                    if accion == "corregir":
                        corregir(request, region, actual.pk, form.cleaned_data)
                        return redirect(request.path + "#residencias")
                    guardar(request.user, region, accion, form.cleaned_data)
                    return redirect(request.path + "#catalogo")
                except ValidationError as error:
                    form.add_error(None, " ".join(error.messages))
                except IntegrityError:
                    form.add_error(None, "Revise el nombre o la vinculación. No se admiten duplicados.")
    auditar(request.user, None, f"Consulta de miembros de región {region.pk}")
    return render(request, "regiones/identidad.html", {**ctx, **informe(region, filtros, caps)})
