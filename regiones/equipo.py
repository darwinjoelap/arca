"""Administración central de un equipo regional. El titular nunca es un perfil delegable."""
from django import forms
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.debug import sensitive_variables

from core.models import Usuario, normalizar_usuario
from organizaciones.models import Organizacion
from organizaciones.services import asignar_clave_temporal, clave_temporal
from .models import AccesoRegional, AccesoTecnico, TipoCompartido, TipoRegional
from .services import autorizar, permisos


GRUPOS = [
    ("Administración de casas", [("observar", "Abrir casas en modo de lectura"),
                                 ("editar_casas", "Editar dirección y contacto de casas vigentes")]),
    ("Gestión de miembros", [("miembros", "Consultar fichas e historial de cargos")]),
    ("Finanzas institucionales", [("finanzas", "Consultar ingresos, egresos, cuentas y arqueos"),
                                 ("movimientos", "Ver movimientos individuales"),
                                 ("inventario", "Consultar inventario"),
                                 ("anticipos_cuotas", "Consultar anticipos y cuotas")]),
    ("Cuentas personales", [("personales", "Consultar saldos y movimientos personales")]),
    ("Presupuestos", [("presupuestos", "Consultar presupuestos y ejecución"),
                      ("plantillas", "Gestionar plantillas"),
                      ("revisar_plan", "Revisar y modificar propuestas"),
                      ("aprobar_plan", "Aprobar presupuestos"),
                      ("modificar_plan", "Autorizar modificaciones posteriores"),
                      ("exportar_plan", "Exportar presupuestos (requiere permiso de formato)"),
                      ("catalogo", "Publicar y administrar partidas regionales")]),
    ("Transferencias entre casas", [("transferencias", "Consultar transferencias y fondos en tránsito en análisis")]),
    ("Reportes y estadísticas", [("reportes", "Consultar reportes"), ("comparar", "Comparar casas"),
                                ("estadisticas", "Consultar estadísticas"), ("alertas", "Ver alertas regionales")]),
    ("Exportaciones", [("pdf", "Descargar PDF"), ("excel", "Descargar Excel")]),
    ("Catálogo regional de tipos de miembro", [("tipos_miembro", "Consultar tipos locales compartidos")]),
]


def seleccion():
    return forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, required=False, choices=GRUPOS)


def credencial():
    return forms.CharField(strip=False, max_length=256, label="Tu contraseña actual",
                           widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class CargoForm(forms.ModelForm):
    permisos = seleccion()
    clave_actual = credencial()

    class Meta:
        model = TipoRegional
        fields = ["nombre", "permisos"]


class CuentaForm(forms.Form):
    usuario = forms.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    nombre = forms.CharField(max_length=150, label="Nombre completo")
    correo = forms.EmailField(required=False)
    telefono = forms.CharField(max_length=20, required=False, label="Teléfono")
    tipo = forms.ModelChoiceField(queryset=TipoRegional.objects.none(), label="Cargo regional")
    activo = forms.BooleanField(required=False, label="Acceso activo")
    individual = forms.BooleanField(required=False, label="Usar permisos individuales en lugar de los del cargo")
    permisos = seleccion()
    revision = forms.IntegerField(widget=forms.HiddenInput)
    sustituir = forms.BooleanField(required=False, label="Sustituir al titular actual y cerrar sus sesiones")
    anterior = forms.IntegerField(widget=forms.HiddenInput)
    clave_actual = credencial()

    def __init__(self, region, obj, titular, datos):
        super().__init__(datos, initial={"activo": obj.activo, "tipo": obj.tipo_id, "revision": obj.revision,
            "anterior": titular.pk if titular else 0, "individual": obj.permisos_propios is not None,
            "permisos": obj.permisos_propios if obj.permisos_propios is not None else
                        (obj.tipo.permisos if obj.tipo_id else [])})
        if obj.pk:
            u = obj.usuario
            self.fields["usuario"].disabled = True
            # Las identidades anteriores pueden no tener un nombre registrado.
            self.fields["nombre"].required = bool(u.first_name)
            self.initial.update(usuario=u.username, nombre=u.first_name, correo=u.email, telefono=u.telefono)
        if obj.responsable:
            for k in ("tipo", "individual", "permisos"):
                del self.fields[k]
            if not titular or obj.pk == titular.pk:
                del self.fields["sustituir"]
        else:
            self.fields["tipo"].queryset = TipoRegional.objects.filter(region=region).order_by("nombre")
            del self.fields["sustituir"], self.fields["anterior"]


def historial(actor, region, accion, obj=None, **detalle):
    AccesoTecnico.objects.create(actor_id=actor.pk, region_id=region.pk, acceso_id=obj.pk if obj else None,
                                 accion=accion, detalle=detalle)


def estado(obj):
    return dict(activo=obj.activo, titular=obj.responsable, cargo=obj.tipo_id, permisos=obj.permisos_propios)


def revocar(ids):
    Usuario.objects.filter(pk__in=ids).update(version_sesion=F("version_sesion")+1)


@sensitive_variables()
def autenticar(request):
    actor = Usuario.objects.select_for_update().get(pk=request.user.pk)
    if (not actor.is_active or actor.debe_cambiar_clave or actor.password != request.user.password
            or actor.version_sesion != request.user.version_sesion or actor.is_superuser != request.user.is_superuser):
        raise PermissionDenied
    clave = request.POST.get("clave_actual", "")
    if not clave or len(clave) > 256 or not actor.check_password(clave):
        raise ValidationError("Reautenticación incorrecta.")
    request.clave_correcta = True
    return actor


@sensitive_variables()
def alta(actor, region, datos, acceso):
    if actor.is_superuser != acceso.responsable or region != acceso.region:
        raise PermissionDenied
    if not actor.is_superuser:
        autorizar(actor, region.pk, "delegar")
    clave = clave_temporal()
    u = Usuario(username=normalizar_usuario(datos["usuario"]), first_name=datos["nombre"],
                email=datos.get("correo", ""), telefono=datos.get("telefono", ""), debe_cambiar_clave=True)
    u.set_password(clave)
    u.full_clean()
    u.save()
    acceso.usuario = u
    acceso.full_clean()
    acceso.save()
    historial(actor, region, "Nombramiento" if acceso.responsable else "Alta de usuario", acceso, despues=estado(acceso))
    return clave


def relevar(actor, region, vigente, datos):
    if not actor.is_superuser:
        raise PermissionDenied
    if str(datos.get("anterior")) != str(vigente.pk if vigente else 0):
        raise ValidationError("La titularidad cambió. Recargue el directorio.")
    if vigente:
        if datos.get("sustituir") not in (True, "on", "True"):
            raise ValidationError("Confirme la sustitución del titular actual.")
        vigente.activo = False
        vigente.revision += 1
        vigente.save(update_fields=["activo", "revision"])
        revocar([vigente.usuario_id])
        historial(actor, region, "Fin de titularidad y cierre de sesiones", vigente)


@transaction.atomic
@sensitive_variables()
def aplicar(request, region, obj, vigente, accion, datos):
    actor = autenticar(request)
    if not actor.is_superuser:
        autorizar(actor, region.pk, "delegar")
    if str(datos.get("revision")) != str(obj.revision):
        raise ValidationError("La ficha cambió. Vuelva a consultarla.")
    anterior = estado(obj)
    clave = None
    if obj.pk:
        u = Usuario.objects.select_for_update().get(pk=obj.usuario_id)
        if u == actor or u.is_superuser or u.is_staff or u.organizacion_cuenta_id:
            raise PermissionDenied
        obj.usuario = u
    if accion == "nombrar":
        if (not actor.is_superuser or obj.responsable or not obj.activo
                or not u.is_active or u.debe_cambiar_clave):
            raise PermissionDenied
        relevar(actor, region, vigente, datos)
        obj.responsable, obj.tipo, obj.permisos_propios = True, None, None
        etiqueta = "Nombramiento de usuario existente"
    elif accion == "sesiones":
        etiqueta = "Cierre de sesiones"
    elif accion == "restablecer":
        if not (actor.is_superuser and obj.responsable and obj.activo and u.is_active):
            raise PermissionDenied
        clave = asignar_clave_temporal(u)
        etiqueta = "Emisión de clave temporal"
    elif accion == "guardar":
        obj.activo = datos["activo"]
        if obj.responsable:
            if obj.activo and obj != vigente:
                relevar(actor, region, vigente, datos)
            elif not obj.pk and not obj.activo:
                raise ValidationError("El nuevo titular debe iniciar con acceso activo.")
        else:
            obj.tipo = datos["tipo"]
            obj.permisos_propios = datos["permisos"] if datos["individual"] else None
        if not obj.pk:
            return alta(actor, region, datos, obj)
        if obj.activo and not u.is_active:
            raise ValidationError("La cuenta está suspendida por plataforma.")
        if (u.first_name, u.email, u.telefono) != (datos["nombre"], datos["correo"], datos["telefono"]):
            if not actor.is_superuser and AccesoRegional.objects.filter(usuario=u).exclude(region=region).exists():
                raise ValidationError("Los datos de esta identidad compartida requieren revisión de plataforma.")
            u.first_name, u.email, u.telefono = datos["nombre"], datos["correo"], datos["telefono"]
            u.save(update_fields=["first_name", "email", "telefono"])
        etiqueta = "Actualización de ficha y permisos"
        if anterior["activo"] != obj.activo:
            etiqueta = "Reactivación" if obj.activo else "Suspensión"
    else:
        raise PermissionDenied
    if obj.activo and accion in ("nombrar", "guardar"):
        obj.full_clean()
    obj.revision += 1
    obj.save(update_fields=["activo", "tipo", "permisos_propios", "responsable", "revision"])
    revocar([obj.usuario_id])
    historial(actor, region, etiqueta, obj, antes=anterior, despues=estado(obj))
    return clave


def grupos(form):
    if not form or "permisos" not in form.fields:
        return []
    return form.fields["permisos"].widget.optgroups("permisos", form["permisos"].value() or [])


def cargos(request, region, pk, datos, caps):
    objetos = TipoRegional.objects.filter(region=region).order_by("nombre")
    obj = get_object_or_404(objetos, pk=pk) if pk else TipoRegional(region=region)
    antes = obj.permisos
    form = CargoForm(datos, instance=obj)
    if form.is_valid():
        if objetos.exclude(pk=pk).filter(nombre__iexact=obj.nombre).exists():
            form.add_error("nombre", "Nombre ya utilizado.")
        else:
            try:
                actor = autenticar(request)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                form.save()
                historial(actor, region, "Edición de cargo" if pk else "Alta de cargo",
                          cargo=obj.pk, antes=antes, despues=obj.permisos)
                if pk and antes != obj.permisos:
                    afectados = AccesoRegional.objects.filter(region=region, tipo=obj, permisos_propios__isnull=True)
                    revocar(afectados.values_list("usuario_id", flat=True))
                    afectados.update(revision=F("revision")+1)
                return redirect(f"/regional/{region.pk}/tipos/?guardado=1")
    return render(request, "regiones/gestion.html", dict(region=region, caps=caps, grupos=grupos(form),
                  form=form, recurso="tipos", objetos=objetos, editando=pk))


class Contacto(forms.ModelForm):
    class Meta:
        model = Organizacion
        fields = ["direccion", "telefono", "email"]


def consulta_delegada(request, region, recurso, pk, datos, caps):
    ctx = dict(region=region, recurso=recurso, caps=caps)
    if recurso == "perfiles":
        autorizar(request.user, region.pk, "tipos_miembro")
        if pk or datos is not None:
            raise PermissionDenied
        ctx.update(tipos=TipoCompartido.objects.filter(region=region))
    else:
        autorizar(request.user, region.pk, "editar_casas")
        if request.user.is_superuser:
            raise PermissionDenied
        casas = Organizacion.objects.filter(Organizacion.q_vigente(), region=region)
        if pk:
            casa = get_object_or_404(casas.select_for_update(), pk=pk)
            formulario = Contacto(datos, instance=casa)
            if formulario.is_valid():
                casa.save(update_fields=Contacto.Meta.fields)
                AccesoTecnico.objects.create(actor_id=request.user.pk, region_id=region.pk, casa_id=pk,
                                               accion="Edición de contacto")
                return redirect(f"/regional/{region.pk}/contactos/?guardado=1")
            ctx.update(contacto=formulario, elegida=casa)
        ctx["casas"] = Paginator(casas.order_by("nombre", "pk"), 25).get_page(request.GET.get("pagina"))
    return render(request, "regiones/consulta_equipo.html", ctx)


def directorio(request, region, usuarios):
    q = request.GET
    if buscar := q.get("buscar", "").strip()[:120]:
        usuarios = usuarios.filter(Q(usuario__first_name__icontains=buscar) | Q(usuario__username__icontains=buscar)
                                  | Q(tipo__nombre__icontains=buscar))
    if q.get("estado") in ("activo", "suspendido"):
        activos = Q(activo=True, usuario__is_active=True)
        usuarios = usuarios.filter(activos if q["estado"] == "activo" else ~activos)
    if q.get("mfa") in ("si", "no"):
        usuarios = usuarios.filter(usuario__factor__isnull=q["mfa"] == "no")
    if q.get("cargo") == "titular":
        usuarios = usuarios.filter(responsable=True)
    elif q.get("cargo"):
        try:
            cargo = int(q["cargo"])
            if not 0 < cargo < 2**63:
                raise ValueError
            usuarios = usuarios.filter(tipo_id=cargo, tipo__region=region)
        except ValueError:
            usuarios = usuarios.none()
    lista = usuarios.select_related("usuario", "tipo", "residencia__organizacion", "residencia__user").annotate(
        inscrito=F("usuario__factor__pk")).order_by("-activo", "-responsable", "usuario__username")
    return Paginator(lista, 20).get_page(q.get("pagina"))


@sensitive_variables()
def equipo(request, region, recurso, pk, datos):
    caps = permisos(request.user, region.pk)
    if recurso in ("contactos", "perfiles"):
        return consulta_delegada(request, region, recurso, pk, datos, caps)
    plataforma = recurso == "responsables"
    if plataforma != request.user.is_superuser or (not plataforma and "delegar" not in caps):
        raise PermissionDenied
    if recurso == "tipos":
        return cargos(request, region, pk, datos, caps)
    usuarios = AccesoRegional.objects.filter(region=region)
    titular = usuarios.filter(responsable=True, activo=True).first()
    if pk:
        obj = get_object_or_404(usuarios.select_for_update(), pk=pk)
        if obj.usuario_id == request.user.pk or (obj.responsable and not plataforma):
            raise PermissionDenied
    else:
        obj = AccesoRegional(region=region, responsable=plataforma)
    editar = obj.responsable == plataforma
    accion = request.POST.get("accion", "guardar")
    if datos is not None and ((not pk and accion != "guardar") or
                              (not editar and accion != "nombrar") or (editar and accion == "nombrar")):
        raise PermissionDenied
    form = CuentaForm(region, obj, titular, datos if accion == "guardar" else None) if editar else None
    clave = error = None
    if datos is not None and (accion != "guardar" or form.is_valid()):
        try:
            clave = aplicar(request, region, obj, titular, accion,
                            form.cleaned_data if accion == "guardar" else datos)
            if not clave:
                return redirect(f"/regional/{region.pk}/{recurso}/?guardado=1")
            return render(request, "regiones/clave_equipo.html", dict(region=region, recurso=recurso,
                          nombre=obj.usuario.first_name or obj.usuario.username,
                          cargo=region.titulo_responsable if obj.responsable else obj.tipo.nombre,
                          region_nombre=region.nombre, enlace="https://arcadeo.app/",
                          caps=caps, clave=clave, usuario=obj.usuario.username))
        except (ValidationError, IntegrityError) as exc:
            error = (" ".join(exc.messages) if isinstance(exc, ValidationError) and not hasattr(exc, "error_dict")
                     else "Cuenta no disponible. Revise usuario, tipo y residencia.")
            if pk:
                obj.refresh_from_db()
            titular = usuarios.filter(responsable=True, activo=True).first()
    eventos = AccesoTecnico.historial_visible(request.user, region).filter(region_id=region.pk).filter(
        Q(acceso_id__isnull=False) | Q(detalle__has_key="cargo"))
    if pk:
        eventos = eventos.filter(acceso_id=pk)
    cargos_region = TipoRegional.objects.filter(region=region).order_by("nombre")
    return render(request, "regiones/equipo.html", dict(
        region=region, caps=caps, plataforma=plataforma, titular=titular, recurso=recurso, form=form,
        efectivos=sorted(obj.permisos_propios if obj.permisos_propios is not None else
                         obj.tipo.permisos if obj.tipo_id else []),
        grupos=grupos(form), editando=pk, elegido=obj, error=error, pagina=directorio(request, region, usuarios),
        cargos=cargos_region, perfiles={c.pk: c.permisos for c in cargos_region},
        eventos=Paginator(eventos.order_by("-fecha", "-pk"), 15).get_page(request.GET.get("historial"))))
