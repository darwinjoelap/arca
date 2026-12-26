"""Administración de casas. El observador conserva rutas de solo lectura."""
from datetime import timedelta

from django import forms
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core import signing
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required

from core.models import Usuario, normalizar_usuario
from organizaciones.models import Membresia, Organizacion, TipoMiembro
from organizaciones.services import (asignar_clave_temporal, clave_temporal, crear_organizacion,
                                      usuario_es_exclusivo, validar_enlace)
from .conservacion import eliminar, en_transito, evaluar, huella
from .models import AccesoRegional, AccesoTecnico, Region
from .services import permisos


class DatosCasa(forms.ModelForm):
    class Meta:
        model = Organizacion
        fields = ("nombre", "slug", "direccion", "rif", "telefono", "email", "moneda_base")
        labels = {"slug": "Subdominio · .arcadeo.app", "moneda_base": "Moneda base"}
        widgets = {"direccion": forms.Textarea(attrs={"rows": 2})}

    def clean_slug(self):
        return validar_enlace(self.cleaned_data["slug"], self.instance.pk)


class Identidad(forms.Form):
    usuario = forms.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    director = forms.CharField(max_length=120, label="Nombre del director")


def validar(form):
    if not form.is_valid():
        raise ValidationError([f"{campo} · {msg}" for campo, errores in form.errors.items() for msg in errores])
    return form.cleaned_data


def auditar(actor, casa, accion):
    AccesoTecnico.objects.create(actor_id=actor.pk, casa_id=casa.pk if casa else None,
                                 region_id=casa.region_id if casa else None,
                                 accion=("Administración · " + accion)[:80])


def responsable(actor, region):
    if actor.is_superuser:
        return
    acceso = AccesoRegional.objects.select_for_update().filter(
        usuario=actor, region=region, activo=True, responsable=True).first()
    if not acceso or actor.is_staff or not region.activa:
        raise PermissionDenied


def relevo(casa, datos, clave):
    actual = casa.membresias.select_for_update(of=("self",)).filter(es_dueno=True).first()
    if actual and AccesoRegional.objects.filter(residencia=actual).exists():
        if not usuario_es_exclusivo(actual.user, casa):
            raise PermissionDenied
        # La residencia vinculada acredita que debe conservar su acceso personal.
        actual.tipo = TipoMiembro.objects.get(organizacion=casa, compartido__codigo="residente")
        actual.es_dueno = actual.es_administrador = False
        actual.save()
        Usuario.objects.filter(pk=actual.user_id).update(version_sesion=F("version_sesion")+1)
    elif actual:
        if not usuario_es_exclusivo(actual.user, casa):
            raise PermissionDenied
        # Mantener su identidad y las referencias históricas sin privilegios residuales.
        tipo, _ = TipoMiembro.objects.get_or_create(organizacion=casa, nombre="Dirección anterior",
            defaults={"activo": False, "tiene_cuenta_personal": False})
        if tipo.activo:
            raise ValidationError("Revise el tipo Dirección anterior antes del relevo.")
        actual.es_dueno = actual.es_administrador = actual.activa = False
        actual.tipo = tipo
        actual.save()
        Usuario.objects.filter(pk=actual.user_id).update(is_active=False, version_sesion=F("version_sesion")+1)
    if casa.limite_usuarios is not None and casa.usuarios_con_acceso() >= casa.limite_usuarios:
        raise ValidationError("La casa ha alcanzado el límite de accesos.")
    nuevo = Usuario.objects.create_user(datos["usuario"], password=clave, organizacion_cuenta=casa,
                                         debe_cambiar_clave=True)
    return Membresia.objects.create(organizacion=casa, user=nuevo, es_dueno=True, nombre_visible=datos["director"])


def ejecutar(request, region_id, casa_id, accion):
    datos = request.POST
    actor = Usuario.objects.select_for_update().get(pk=request.user.pk)
    if (not actor.is_active or actor.debe_cambiar_clave or actor.organizacion_cuenta_id or
            actor.is_superuser != request.user.is_superuser or actor.version_sesion != request.user.version_sesion or
            actor.password != request.user.password):
        raise PermissionDenied
    general = actor.is_superuser
    if general != (region_id == 0):
        raise PermissionDenied
    casa = None
    if casa_id:
        casas = Organizacion.objects.select_for_update()
        if not general:
            casas = casas.filter(region_id=region_id)
        casa = get_object_or_404(casas, pk=casa_id)
    if general:
        region = None
    else:
        region = get_object_or_404(Region.objects.select_for_update(), pk=region_id, activa=True)
        responsable(actor, region)
    if not general and accion in ("responsable", "asignar"):
        raise PermissionDenied
    if accion in ("eliminar", "relevo", "restablecer", "responsable", "asignar"):
        if not datos.get("clave_actual") or not actor.check_password(datos["clave_actual"]):
            raise ValidationError("Reautenticación incorrecta.")
        request.clave_correcta = True
    clave = usuario = None
    if not casa:
        if accion == "responsable" and general:
            r = get_object_or_404(Region.objects.select_for_update(), pk=numero(datos), activa=True)
            usuario = normalizar_usuario(datos.get("usuario"))
            validar_usuario = forms.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
            usuario = validar_usuario.clean(usuario)
            from .equipo import alta
            if AccesoRegional.objects.filter(region=r, responsable=True, activo=True).exists():
                raise ValidationError("Ya existe un titular. Utilice la sustitución del directorio.")
            clave = alta(actor, r, {"usuario": usuario, "nombre": datos.get("nombre") or usuario},
                         AccesoRegional(region=r, responsable=True))
        elif accion == "crear":
            if general and datos.get("region"):
                region = get_object_or_404(Region.objects.select_for_update(), pk=numero(datos), activa=True)
            ficha = validar(DatosCasa(datos))
            acceso = validar(Identidad(datos))
            clave = clave_temporal()
            casa, m, _ = crear_organizacion(**ficha, region=region, usuario_director=acceso["usuario"],
                nombre_director=acceso["director"], clave=clave, suspendida_region=datos.get("pausa") == "si")
            usuario = m.user.username
            auditar(actor, casa, "Alta de casa y director")
        else:
            raise PermissionDenied
    elif accion == "eliminar":
        eliminar(casa, actor, datos)
        return redirect(ruta(region_id))
    else:
        if not general and (not casa.activa or casa.vencida):
            raise ValidationError("La restricción de plataforma o el vencimiento requieren intervención general.")
        if accion == "editar":
            form = DatosCasa(datos, instance=casa)
            validar(form)
            casa.save(update_fields=DatosCasa.Meta.fields)
        elif accion == "asignar" and general and not casa.region_id:
            casa.region = get_object_or_404(Region, pk=numero(datos), activa=True)
            casa.save(update_fields=["region"])
        elif accion in ("pausar", "reanudar"):
            if accion == "pausar" and en_transito(casa):
                raise ValidationError("Hay fondos en tránsito. Complete la recepción o devolución antes de pausar.")
            casa.suspendida_region = accion == "pausar"
            casa.save(update_fields=["suspendida_region"])
        elif accion == "relevo":
            clave = clave_temporal()
            m = relevo(casa, validar(Identidad(datos)), clave)
            usuario = m.user.username
        elif accion == "restablecer":
            m = casa.membresias.select_for_update(of=("self",)).filter(es_dueno=True, activa=True).first()
            if not m or not m.user or not usuario_es_exclusivo(m.user, casa) or not m.user.is_active:
                raise PermissionDenied
            u = Usuario.objects.select_for_update().get(pk=m.user_id)
            usuario, clave = u.username, asignar_clave_temporal(u)
        else:
            raise PermissionDenied
        auditar(actor, casa, accion)
    if clave:
        return render(request, "regiones/acceso_casa.html", dict(usuario=usuario, clave=clave,
            nombre=m.nombre if casa else datos.get("nombre") or usuario,
            cargo=m.rol_visible if casa else r.titulo_responsable,
            casa_nombre=casa.nombre if casa else None, region_nombre=None if casa else r.nombre,
            enlace=f"https://{casa.slug}.arcadeo.app/{casa.slug}/" if casa else "https://arcadeo.app/",
            volver=ruta(region_id), recurso="administracion"))
    return redirect(ruta(region_id, casa.pk))


def numero(datos):
    try:
        n = int(datos["region"])
        if 0 < n < 2**63:
            return n
    except (ValueError, KeyError):
        pass
    raise ValidationError("Seleccione una región.")


def ruta(region_id, casa_id=None):
    return f"/regional/administracion/{region_id}/" + (f"{casa_id}/" if casa_id else "")


@sensitive_post_parameters("clave_actual")
@never_cache
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def consola(request, region_id, casa_id=None):
    u = request.user
    if region_id >= 2**63 or (casa_id is not None and not 0 < casa_id < 2**63):
        raise Http404
    caps = permisos(u, region_id)
    if not u.is_superuser and not AccesoRegional.objects.filter(
            usuario=u, region_id=region_id, activo=True, responsable=True, region__activa=True).exists():
        raise PermissionDenied
    if u.is_superuser != (region_id == 0) or (not u.is_superuser and "delegar" not in caps):
        raise PermissionDenied
    region = get_object_or_404(Region, pk=region_id, activa=True) if region_id else None
    casas = Organizacion.objects.all()
    if region:
        casas = casas.filter(region=region)
    casa = get_object_or_404(casas, pk=casa_id) if casa_id else None
    ctx = dict(region=region, caps=caps, recurso="administracion", titulo="Administración de casas",
               base=ruta(region_id), casa=casa, identidad=Identidad(), ficha=DatosCasa(instance=casa))
    if u.is_superuser:
        ctx["regiones"] = Region.objects.annotate(total=Count("organizacion")).order_by("nombre")
    if request.method == "POST":
        accion = request.POST.get("accion")
        try:
            with transaction.atomic():
                return ejecutar(request, region_id, casa_id, accion)
        except (IntegrityError, ValidationError) as exc:
            auditar(u, casa, "Operación rechazada")
            ctx["error"] = (" ".join(exc.messages) if isinstance(exc, ValidationError)
                            else "Conflicto de unicidad o dependencia protegida. Revise los datos.")
            if accion in ("crear", "editar"):
                ctx["ficha"] = DatosCasa(request.POST, instance=Organizacion.objects.get(pk=casa_id) if casa else None)
    if casa:
        ctx.update(director=casa.director, transito=en_transito(casa),
            historial=AccesoTecnico.historial_visible(u, region).filter(
                casa_id=casa.pk, accion__startswith="Administración ·").order_by("-pk")[:30])
        if request.GET.get("baja") or request.POST.get("accion") == "eliminar":
            resumen, inicio, motivos, _ = evaluar(casa)
            from .monitor import baja_permitida
            if not baja_permitida():
                motivos.append("Bajas reales deshabilitadas. Solo se admite un ensayo aislado con respaldo verificado.")
            ctx.update(resumen=resumen, inicio=inicio, motivos=motivos,
                       revision=signing.dumps(huella(casa, u, resumen, inicio), salt="arca.baja", compress=True))
    else:
        hoy = timezone.localdate()
        activas = casas.filter(Organizacion.q_vigente())
        ctx.update(total=casas.count(), activas=activas.count(), inactivas=casas.count()-activas.count(),
            usuarios=Membresia.objects.filter(organizacion__in=activas, activa=True, user__is_active=True).count(),
            vencen=activas.filter(activa_hasta__lte=hoy+timedelta(days=7)).count())
        q = request.GET.get("q", "").strip()
        listado = casas.select_related("region").filter(Q(nombre__icontains=q) | Q(slug__icontains=q))
        ctx["casas"] = ctx["pagina"] = Paginator(listado.order_by("nombre", "pk"), 30).get_page(request.GET.get("pagina"))
        ctx["q"] = q
    return render(request, "regiones/consola.html", ctx, status=400 if ctx.get("error") else 200)
