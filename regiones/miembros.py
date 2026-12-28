"""Cambio de membresía entre casas sin alterar la propiedad de los históricos."""
from django import forms
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from cambio.services import SinTasaError, convertir
from core.models import Usuario
from finanzas.models import CuotaMiembro, Movimiento, Traslado
from finanzas.services import estado_cuotas, tasa_para
from organizaciones.models import Ejercicio, Membresia, Organizacion, TipoMiembro
from organizaciones.services import validar_limite_usuarios
from personal.models import MovimientoPersonal
from personal.services import saldo
from .administracion import auditar, responsable
from .models import AccesoRegional, AccesoTecnico, Region, TrasladoMiembro
from .services import permisos


class Seleccion(forms.ModelChoiceField):
    def label_from_instance(self, objeto):
        if isinstance(objeto, Membresia):
            return f"{objeto.nombre} · miembro {objeto.pk}"
        return f"{objeto.nombre} · {objeto.organizacion.nombre}"


def tarjetas(casas):
    """Cargos vigentes por membresía activa. No depender de la sesión del ocupante."""
    activa = Q(membresias__activa=True)
    director = Q(membresias__es_dueno=True)
    regional = Q(membresias__tipo__compartido__region_id=F("region_id"))
    return casas.annotate(
        n_residentes=Count("membresias", filter=activa & (
            director | (regional & Q(membresias__tipo__compartido__residente=True)))),
        n_dir=Count("membresias", filter=activa & director),
        n_sub=Count("membresias", filter=activa & regional & Q(
            membresias__es_administrador=True, membresias__tipo__compartido__codigo="subdirector")),
        n_sec=Count("membresias", filter=activa & regional & Q(
            membresias__es_administrador=True, membresias__tipo__compartido__codigo="secretario")),
    ).order_by("nombre", "pk")


def trasladables(origen):
    return Membresia.objects.filter(
        organizacion=origen, activa=True, es_dueno=False, es_administrador=False,
        traslado_salida__isnull=True).select_related("user", "tipo")


class TrasladoForm(forms.Form):
    miembro = Seleccion(queryset=Membresia.objects.none())
    perfil = Seleccion(queryset=TipoMiembro.objects.none(), label="Perfil de la casa de destino")
    conciliado = forms.BooleanField(label="Confirmo que cesaron las capturas y que se conciliaron las colas "
                                         "de todos los dispositivos y dominios, sin pendientes ni errores.")
    revision = forms.CharField(widget=forms.HiddenInput)
    fecha = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    modalidad = forms.ChoiceField(choices=TrasladoMiembro._meta.get_field("modalidad").choices)
    motivo = forms.CharField(max_length=180)
    destino_fondos = forms.CharField(max_length=180, label="Destino o justificación del saldo")
    confirmar = forms.BooleanField(label="Confirmo identidad, perfil, saldo y revocación del acceso anterior.")
    clave_actual = forms.CharField(widget=forms.PasswordInput(), label="Su contraseña actual")

    def __init__(self, *args, origen, destino, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["miembro"].queryset = trasladables(origen)
        for nombre in ("miembro", "perfil", "modalidad"):
            self.fields[nombre].widget.attrs["class"] = "form-select"
        self.fields["perfil"].label = "Tipo de miembro en destino"
        self.fields["perfil"].queryset = TipoMiembro.objects.filter(
            organizacion=destino, activo=True, puede_supervisar=False).exclude(
                compartido__codigo__in=("subdirector", "secretario", "director")).select_related("organizacion")


def revision_cola(actor, miembro, destino):
    """Identifica lo recibido en origen, no el contenido de dispositivos desconectados."""
    revision = [actor.pk, miembro.organizacion_id, destino.pk, miembro.pk, miembro.tipo_id, miembro.user_id]
    if miembro.user_id:
        revision.append(miembro.user.version_sesion)
        for modelo in (Movimiento, Traslado):
            revision.append(modelo.objects.filter(
                organizacion_id=miembro.organizacion_id, registrado_por_id=miembro.user_id
            ).aggregate(total=Count("pk"), ultimo=Max("pk")))
    return revision


def validar_obligaciones(m, fecha):
    from finanzas.ajustes import pendientes
    if pendientes(organizacion=m.organizacion, miembro=m).exists():
        raise ValidationError("Debe rendir los anticipos pendientes.")
    if Movimiento.objects.filter(miembro=m, estado=Movimiento.Estado.REGISTRADO).exists():
        raise ValidationError("Hay movimientos pendientes de aprobación.")
    cuotas = CuotaMiembro.objects.filter(membresia=m)
    if cuotas.exists():
        ejercicios = Ejercicio.objects.filter(organizacion=m.organizacion)
        if cuotas.filter(vigente_hasta__isnull=True).exists() or cuotas.filter(vigente_hasta__gte=fecha).exists():
            raise ValidationError("Revise la vigencia de las cuotas antes del traslado.")
        for cuota in cuotas:
            if not ejercicios.filter(fecha_inicio__lte=cuota.vigente_desde, fecha_fin__gte=cuota.vigente_hasta).exists():
                raise ValidationError("La cobertura de las cuotas requiere revisión.")
        for ej in ejercicios:
            if any(f["pendiente"] for f in estado_cuotas(m.organizacion, ej, fecha, m)):
                raise ValidationError("Existen diferencias de cuotas sin resolver.")


def liquidar(m, nuevo, fecha, modalidad, importes):
    ves, usd = importes
    if not ves and not usd:
        return None, None
    if ves <= 0 or usd <= 0:
        raise ValidationError("Saldo negativo, incompleto o sin cuenta habilitada. Requiere revisión.")
    if modalidad == "trasladar" and not nuevo.tiene_permiso("tiene_cuenta_personal"):
        raise ValidationError("El perfil debe permitir una cuenta personal.")
    movimientos = []
    extremos = [(m, "egreso")]
    if modalidad == "trasladar":
        extremos.append((nuevo, "ingreso"))
    for miembro, tipo in extremos:
        try:
            tasa, _ = tasa_para(fecha, miembro.organizacion)
        except SinTasaError:
            raise ValidationError("Falta tasa válida para la fecha.")
        if convertir(usd, "USD", tasa.valor) != importes:
            raise ValidationError("Los equivalentes no concilian con la tasa local. Se requiere revisión.")
        mov = MovimientoPersonal.objects.create(organizacion=miembro.organizacion, membresia=miembro,
            fecha=fecha, tipo=tipo, moneda="USD", monto=usd, tasa=tasa,
            descripcion="Cierre de cuenta personal" if modalidad == "cerrar" else "Traslado de fondos personales")
        movimientos.append(mov)
    if saldo(m) != (0, 0) or saldo(nuevo) != (importes if modalidad == "trasladar" else (0, 0)):
        raise ValidationError("No se pudo conciliar el traslado.")
    return movimientos[0], movimientos[1] if len(movimientos) == 2 else None


@transaction.atomic
def trasladar(actor, region, origen, destino, datos):
    actor = Usuario.objects.select_for_update().get(pk=actor.pk)
    # El middleware bloquea al usuario antes de cualquier escritura local.
    # Seguir ese mismo orden antes de bloquear casas y membresías.
    user = Usuario.objects.select_for_update(of=("self",), no_key=True).filter(
        organizacion_cuenta=origen, membresias__pk=datos["miembro"].pk,
        membresias__organizacion=origen, membresias__activa=True,
        is_active=True, is_staff=False, is_superuser=False).first()
    casas = list(Organizacion.objects.select_for_update().filter(Organizacion.q_vigente(),
        region=region, pk__in=[origen.pk, destino.pk]).order_by("pk"))
    if len(casas) != 2 or not Region.objects.select_for_update().filter(pk=region.pk, activa=True).exists():
        raise PermissionDenied
    if actor.is_superuser or actor.organizacion_cuenta_id or not actor.is_active or actor.debe_cambiar_clave:
        raise PermissionDenied
    responsable(actor, region)
    if not actor.check_password(datos["clave_actual"]):
        raise ValidationError("Reautenticación incorrecta.")
    m = Membresia.objects.select_for_update(of=("self",)).filter(pk=datos["miembro"].pk, activa=True,
        organizacion=origen, es_dueno=False, es_administrador=False).first()
    perfil = TipoMiembro.objects.select_for_update().filter(pk=datos["perfil"].pk, organizacion=destino,
        activo=True, puede_supervisar=False).first()
    if not m or not perfil or TrasladoMiembro.objects.filter(origen=m).exists():
        raise PermissionDenied
    if perfil.compartido_id:
        if perfil.compartido.region_id != region.pk or perfil.compartido.administrativo:
            raise PermissionDenied
    elif m.tipo.compartido_id:
        raise PermissionDenied
    fecha, modo = datos["fecha"], datos["modalidad"]
    if fecha != timezone.localdate() or modo not in ("trasladar", "cerrar") or not datos.get("confirmar"):
        raise ValidationError("Confirme un traslado efectivo hoy.")
    if not datos["motivo"].strip() or not datos["destino_fondos"].strip():
        raise ValidationError("Documente el motivo y el destino del saldo.")
    if m.movimientos_personales.filter(fecha__gt=fecha).exists():
        raise ValidationError("Hay registros personales posteriores al cierre.")
    validar_obligaciones(m, fecha)
    actual = saldo(m)
    if actual != (0, 0) and not m.tiene_permiso("tiene_cuenta_personal"):
        raise ValidationError("Saldo sin cuenta habilitada. Requiere revisión.")
    if str(actual[0]) != datos["ves"] or str(actual[1]) != datos["usd"]:
        raise ValidationError("El saldo cambió. Revise la cuenta y vuelva a confirmar.")
    if not perfil.tiene_cuenta_personal and (m.tiene_permiso("tiene_cuenta_personal") or actual != (0, 0)):
        raise ValidationError("El perfil de destino debe habilitar la nueva cuenta personal.")
    destino = next(c for c in casas if c.pk == destino.pk)
    if datos.get("conciliado") is not True:
        raise ValidationError("Debe conciliar las operaciones pendientes antes de trasladar.")
    if perfil.compartido_id and not perfil.compartido.admite_acceso(bool(m.user_id)):
        raise ValidationError("Elija un tipo compatible con el acceso existente. El traslado no crea ni elimina accesos.")
    if m.user_id:
        if (not user or m.user_id != user.pk or AccesoRegional.objects.filter(usuario=user).exists()
                or user.membresias.filter(activa=True).exclude(pk=m.pk).exists()):
            raise ValidationError("La identidad de origen requiere revisión.")
        if datos.get("usuario") and datos["usuario"] != user.username:
            raise ValidationError("No se puede sustituir la identidad durante un traslado.")
        validar_limite_usuarios(destino)
    try:
        anterior = signing.loads(datos.get("revision") or "", salt="arca.traslado.cola", max_age=900)
    except signing.BadSignature:
        raise ValidationError("Revise de nuevo el traslado y concilie los dispositivos.")
    if anterior != revision_cola(actor, m, destino):
        raise ValidationError("Cambió la identidad o se recibieron operaciones. Vuelva a conciliar antes de trasladar.")
    acceso = AccesoRegional.objects.select_for_update().filter(residencia=m).first()
    # Liberar el vínculo bajo bloqueo solo dentro de esta transacción.
    if acceso:
        acceso.residencia = None
        acceso.save(update_fields=["residencia"])
    nombre = m.nombre
    m.activa = False
    m.save(update_fields=["activa"])
    if user:
        user.organizacion_cuenta = destino
        user.version_sesion += 1
        user.save(update_fields=["organizacion_cuenta", "version_sesion"])
    nuevo = Membresia.objects.create(organizacion=destino, tipo=perfil, nombre_visible=nombre, user=user)
    salida, entrada = liquidar(m, nuevo, fecha, modo, actual)
    if acceso:
        if acceso.region_id != region.pk or not nuevo.es_residente or not nuevo.tiene_permiso("tiene_cuenta_personal"):
            raise ValidationError("La residencia requiere una cuenta personal en la misma región.")
        acceso.residencia = nuevo
        acceso.save(update_fields=["residencia"])
        AccesoTecnico.objects.create(actor_id=actor.pk, casa_id=destino.pk, region_id=region.pk,
                                     acceso_id=acceso.pk, accion="Traslado de residencia")
    registro = TrasladoMiembro.objects.create(origen=m, destino=nuevo, responsable=actor, region=region,
        fecha=fecha, modalidad=modo, motivo=datos["motivo"], destino_fondos=datos["destino_fondos"],
        saldo_ves=actual[0], saldo_usd=actual[1], salida=salida, entrada=entrada)
    for casa in casas:
        auditar(actor, casa, f"Traslado de miembro {registro.pk} · conciliación offline confirmada")
    return nuevo, None


@sensitive_post_parameters("clave_actual")
@never_cache
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def miembros(request, region_id):
    caps = permisos(request.user, region_id)
    if request.user.is_superuser or "delegar" not in caps:
        raise PermissionDenied
    region = get_object_or_404(Region, pk=region_id, activa=True)
    casas = Organizacion.objects.filter(Organizacion.q_vigente(), region=region)
    ctx = dict(casas=tarjetas(casas), region=region, caps=caps, titulo="Traslado de miembros", recurso="miembros")
    if request.GET.get("origen") == request.GET.get("destino") and request.GET.get("origen"):
        ctx["error"] = "Seleccione dos casas distintas."
    elif request.GET.get("origen") and not request.GET.get("destino"):
        try:
            origen_id = int(request.GET["origen"])
            miembro_id = int(request.GET.get("miembro") or 0)
            if not 0 < origen_id < 2**63 or not 0 <= miembro_id < 2**63:
                raise ValueError
        except ValueError:
            raise PermissionDenied
        origen = get_object_or_404(casas, pk=origen_id)
        ctx.update(origen=origen, casas=tarjetas(casas.exclude(pk=origen.pk)))
        if miembro_id:
            ctx["seleccionado"] = get_object_or_404(trasladables(origen), pk=miembro_id)
    elif request.GET.get("origen") and request.GET.get("destino"):
        try:
            for clave_id in ("origen", "destino", "miembro"):
                if request.GET.get(clave_id) and not 0 < int(request.GET[clave_id]) < 2**63:
                    raise ValueError
            origen = get_object_or_404(casas, pk=int(request.GET["origen"]))
            destino = get_object_or_404(casas.exclude(pk=origen.pk), pk=int(request.GET["destino"]))
            form = TrasladoForm(request.POST or None, origen=origen, destino=destino)
            ctx.update(form=form, origen=origen, destino=destino)
            if request.GET.get("miembro"):
                m = get_object_or_404(form.fields["miembro"].queryset, pk=int(request.GET["miembro"]))
                if m.tipo_id and m.tipo.compartido_id:
                    campo = form.fields["perfil"]
                    campo.queryset = campo.queryset.filter(compartido__region=region)
                form.fields["miembro"].initial = m.pk
                form.fields["miembro"].disabled = True
                if request.method == "GET":
                    form.fields["revision"].initial = signing.dumps(
                        revision_cola(request.user, m, destino), salt="arca.traslado.cola")
                AccesoTecnico.objects.create(actor_id=request.user.pk, region_id=region.pk, casa_id=origen.pk,
                                             accion="Consulta personal para traslado", detalle={"miembro": m.pk})
                ves, usd = saldo(m)
                ctx.update(m=m, ves=str(ves), usd=str(usd))
                if request.method == "POST" and form.is_valid():
                    datos = dict(form.cleaned_data, ves=request.POST.get("ves"), usd=request.POST.get("usd"))
                    nuevo, clave = trasladar(request.user, region, origen, destino, datos)
                    request.clave_correcta = True
                    if not nuevo.user_id:
                        return render(request, "regiones/traslado_miembro.html", dict(
                            region=region, caps=caps, casas=casas, registrado=True))
                    return render(request, "regiones/acceso_casa.html", dict(usuario=nuevo.user.username,
                        nombre=nuevo.nombre, cargo=nuevo.rol_visible, casa_nombre=destino.nombre,
                        clave=clave, enlace=f"https://{destino.slug}.arcadeo.app/{destino.slug}/", volver=request.path))
        except (ValueError, OverflowError, IntegrityError, ValidationError) as exc:
            ctx["error"] = " ".join(exc.messages) if isinstance(exc, ValidationError) else "Revise las casas y la identidad de destino."
    return render(request, "regiones/traslado_miembro.html", ctx)
