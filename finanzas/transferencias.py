"""Transferencias institucionales. Cada evento financiero afecta una sola cuenta local."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, F, Q, Sum, When
from django.utils import timezone

from core.models import RegistroAuditoria
from organizaciones.models import Ejercicio, Membresia, Organizacion
from regiones.models import Region
from .models import Cuenta, EventoTransferencia, Transferencia


def asientos():
    return EventoTransferencia.objects.exclude(cuenta=None).annotate(
        neto=Case(When(tipo="enviada", then=-F("transferencia__monto")), default=F("transferencia__monto")))


def netos(cuentas, campo="cuenta_id", hasta=None):
    eventos = asientos().filter(cuenta__in=cuentas)
    if hasta:
        eventos = eventos.filter(fecha__lte=hasta)
    return eventos.order_by().values_list(campo).annotate(total=Sum("neto"))


def destinos(casa):
    if not casa.region_id:
        return Organizacion.objects.none()
    return Organizacion.objects.filter(Organizacion.q_vigente(), region_id=casa.region_id,
                                       region__activa=True).exclude(pk=casa.pk)


def cuentas(casa):
    return Cuenta.objects.filter(organizacion=casa, caja__organizacion=casa, activa=True, caja__activa=True)


def autorizar(miembro, otra):
    # Orden estable incluso para envíos simultáneos en sentidos opuestos.
    local = miembro.organizacion_id
    casas = Organizacion.objects.select_for_update().filter(
        Organizacion.q_vigente(), pk__in=[local, otra]).order_by("pk")
    regiones = [c.region_id for c in casas]
    if len(regiones) != 2 or not regiones[0] or regiones[0] != regiones[1]:
        raise PermissionDenied
    if not Region.objects.select_for_update().filter(pk=regiones[0], activa=True).exists():
        raise PermissionDenied
    acceso = Membresia.objects.select_for_update(of=("self",)).filter(
        pk=miembro.pk, user_id=miembro.user_id, organizacion_id=local, activa=True,
        user__is_active=True, user__debe_cambiar_clave=False).first()
    if not acceso or not acceso.tiene_permiso("administrar"):
        raise PermissionDenied
    return regiones[0]


def cuenta_local(casa, pk, moneda):
    cuenta = cuentas(casa).select_for_update().filter(pk=pk, moneda=moneda).first()
    if not cuenta:
        raise ValidationError("Seleccione una cuenta local activa en la misma moneda.")
    return cuenta


def registrar(t, miembro, tipo, fecha, cuenta, motivo=""):
    ejercicio = Ejercicio.objects.select_for_update().filter(organizacion_id=miembro.organizacion_id,
        cerrado=False, fecha_inicio__lte=fecha, fecha_fin__gte=fecha).first()
    if not ejercicio or fecha > timezone.localdate():
        raise ValidationError("La fecha debe pertenecer a un ejercicio abierto y no ser futura.")
    evento = EventoTransferencia(transferencia=t, tipo=tipo, fecha=fecha, cuenta=cuenta,
        usuario_id=miembro.user_id, ejercicio=ejercicio, motivo=motivo)
    evento.full_clean(exclude=["cuenta"] if not cuenta else [])
    evento.save()
    RegistroAuditoria.objects.create(organizacion_id=miembro.organizacion_id, usuario_id=miembro.user_id,
        accion=RegistroAuditoria.Accion.REGISTRAR_TRASLADO, modelo="Transferencia", objeto_id=t.pk,
        descripcion=f"Transferencia {t.uuid_cliente} · {tipo} · {motivo}")


@transaction.atomic
def enviar(miembro, *, destino, cuenta, moneda, monto, referencia, fecha, uuid_cliente, revierte=None):
    origen = miembro.organizacion_id
    region = autorizar(miembro, destino)
    anterior = Transferencia.objects.filter(uuid_cliente=uuid_cliente).first()
    if anterior:
        if (anterior.origen_id, anterior.destino_id, anterior.moneda, anterior.monto, anterior.referencia,
            anterior.revierte_id) == (origen, destino, moneda, monto, referencia, revierte) and anterior.eventos.filter(
                tipo="enviada", cuenta_id=cuenta, usuario_id=miembro.user_id, fecha=fecha).exists():
            return anterior
        raise ValidationError("Identificador ya utilizado con otros datos.")
    banco = cuenta_local(origen, cuenta, moneda)
    if not referencia.strip():
        raise ValidationError("Debe indicar la referencia o el motivo de reversión.")
    if revierte:
        original = Transferencia.objects.filter(pk=revierte, region_id=region,
            origen_id=destino, destino_id=origen, monto=monto, moneda=moneda).first()
        if not original or not original.eventos.filter(tipo="recibida", fecha__lte=fecha, cuenta=banco).exists():
            raise ValidationError("La reversión debe corresponder a la recepción original.")
    t = Transferencia(origen_id=origen, destino_id=destino, region_id=region, moneda=moneda,
                      monto=monto, referencia=referencia, uuid_cliente=uuid_cliente, revierte_id=revierte)
    t.full_clean()
    t.save()
    registrar(t, miembro, "enviada", fecha, banco)
    return t


@transaction.atomic
def resolver(miembro, identificador, tipo, fecha, cuenta=None, motivo=""):
    local = miembro.organizacion_id
    filtro = Q(origen_id=local) if tipo == "devuelta" else Q(destino_id=local)
    t = Transferencia.objects.filter(filtro, uuid_cliente=identificador).first()
    if not t or autorizar(miembro, t.destino_id if tipo == "devuelta" else t.origen_id) != t.region_id:
        raise PermissionDenied
    t = Transferencia.objects.select_for_update().get(pk=t.pk)
    eventos = list(t.eventos.all())
    ultimo = eventos[-1]
    permitidos = {"enviada": ("recibida", "rechazada"), "rechazada": ("devuelta",)}
    if tipo not in permitidos.get(ultimo.tipo, ()) or fecha < ultimo.fecha:
        raise ValidationError("Estado o fecha incompatible con el historial.")
    if tipo != "recibida" and not motivo.strip():
        raise ValidationError("Documente el rechazo o la devolución.")
    if tipo == "devuelta":
        cuenta = eventos[0].cuenta_id
    banco = None if tipo == "rechazada" else cuenta_local(local, cuenta, t.moneda)
    registrar(t, miembro, tipo, fecha, banco, motivo)
