"""Ajustes de un cierre. La entrega anterior nunca se sustituye."""
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from cambio.services import convertir, SinTasaError
from core.models import RegistroAuditoria, Usuario
from organizaciones.models import Membresia, Organizacion
from .models import AjusteCierre, Anticipo, Concepto, Movimiento
from .services import _bloquear_cuentas, ejercicio_para, tasa_para

Clase = AjusteCierre.Clase
Estado = AjusteCierre.Estado
RENDICION = (Clase.JUSTIFICAR, Clase.REINTEGRAR)
SIN_CAJA = (Clase.JUSTIFICAR, Clase.RECLASIFICAR)
PRECISION = Decimal("0.0001")


def aprobados():
    return AjusteCierre.objects.filter(
        estado=Estado.APROBADO, original__organizacion_id=F("organizacion_id"),
        original__cuenta__organizacion_id=F("organizacion_id"), ejercicio__organizacion_id=F("organizacion_id"))


def netos(cuentas, campo="original__cuenta_id", hasta=None):
    qs = aprobados().filter(original__cuenta__in=cuentas)
    if hasta:
        qs = qs.filter(fecha__lte=hasta)
    return qs.order_by().values_list(campo).annotate(total=Sum("neto"))


def situacion(anticipos, hasta=None):
    """Estado a la fecha de los anticipos con liquidaciones posteriores al cierre."""
    filtro = Q(entrega__ajustes_cierre__estado=Estado.APROBADO,
               entrega__ajustes_cierre__clase__in=RENDICION,
               entrega__ajustes_cierre__organizacion_id=F("organizacion_id"))
    if hasta:
        filtro &= Q(entrega__ajustes_cierre__fecha__lte=hasta)
    origen = "entrega__ajustes_cierre__monto"
    qs = anticipos.annotate(
        justificado=Sum(origen, filter=filtro & Q(entrega__ajustes_cierre__clase=Clase.JUSTIFICAR), default=0),
        reintegrado=Sum(origen, filter=filtro & Q(entrega__ajustes_cierre__clase=Clase.REINTEGRAR), default=0),
    )
    return qs.annotate(
        pendiente_actual=Case(
            When(estado="pendiente", then=F("monto") - F("justificado") - F("reintegrado")),
            default=Value(0), output_field=DecimalField()),
    ).annotate(estado_actual=Case(
        When(estado="pendiente", pendiente_actual=0, then=Value("rendido")),
        default=F("estado")))


def pendientes(**campos):
    return situacion(Anticipo.objects.filter(estado="pendiente", **campos)).filter(pendiente_actual__gt=0)


def autorizado(m):
    return bool(m and m.activa and m.user_id and m.user.is_active and not m.user.debe_cambiar_clave
                and not m.user.is_superuser and not m.user.is_staff
                and m.user.organizacion_cuenta_id == m.organizacion_id and (
                    m.es_dueno or (m.es_administrador and m.tipo_id and m.tipo.activo
                                   and m.tipo.compartido_id and m.tipo.compartido.region_id == m.organizacion.region_id
                                   and m.tipo.compartido.codigo in ("subdirector", "secretario"))))


@sensitive_variables("clave")
def _actor(request, clave):
    casa = Organizacion.objects.select_for_update().get(pk=request.organizacion.pk)
    usuario = Usuario.objects.select_for_update().get(pk=request.user.pk)
    m = Membresia.objects.select_for_update(of=("self",)).select_related("tipo__compartido").filter(
        pk=request.membresia.pk, organizacion=casa, user=usuario).first()
    if (not casa.esta_vigente or not autorizado(m) or usuario.version_sesion != request.user.version_sesion
            or usuario.password != request.user.password):
        raise PermissionDenied
    if not clave or not usuario.check_password(clave):
        raise ValidationError("Reautenticación incorrecta.")
    request.clave_correcta = True
    return m


def _origen(casa_id, pk):
    m = Movimiento.objects.select_for_update(of=("self",)).select_related(
        "ejercicio", "cuenta", "anticipo_entregado").filter(
        organizacion_id=casa_id, pk=pk, estado="confirmado", ejercicio__cerrado=True,
        ejercicio__organizacion_id=casa_id, cuenta__organizacion_id=casa_id).first()
    if not m:
        raise PermissionDenied
    if hasattr(m, "asignacion_personal") or m.anticipos_rendidos.exists() or hasattr(m, "arqueo_ajustado"):
        raise ValidationError("El movimiento está vinculado a otra operación y requiere revisión específica.")
    return m


def _validar(a):
    m = a.original
    if a.fecha > timezone.localdate() or a.fecha <= m.ejercicio.fecha_fin:
        raise ValidationError("Indique una fecha posterior al cierre y no futura.")
    _bloquear_cuentas(m.organizacion, m.cuenta)
    ejercicio = ejercicio_para(m.organizacion, a.fecha, bloquear=True)
    if not ejercicio or ejercicio.fecha_inicio <= m.ejercicio.fecha_fin or (
            a.ejercicio_id and a.ejercicio_id != ejercicio.pk):
        raise ValidationError("El ejercicio de destino no está abierto para la fecha indicada.")
    a.ejercicio = ejercicio
    if (a.clase not in Clase.values or not a.monto.is_finite() or a.monto <= 0
            or a.monto != a.monto.quantize(PRECISION) or not a.motivo.strip() or not a.comprobante.strip()):
        raise ValidationError("Revise importe, clase, motivo y comprobante.")
    if a.clase in SIN_CAJA:
        concepto = Concepto.objects.filter(pk=a.concepto_id, organizacion=m.organizacion, activo=True,
                                           tipo=m.tipo).filter(Q(caja=None) | Q(caja=m.caja)).first()
        if not concepto or concepto.pk == m.concepto_id:
            raise ValidationError("Seleccione un concepto de destino válido de esta casa y caja.")
    elif a.concepto_id:
        raise ValidationError("Este ajuste no requiere un concepto de destino.")
    previos = aprobados().filter(original=m)
    anticipo = getattr(m, "anticipo_entregado", None)
    if anticipo:
        if (anticipo.estado != "pendiente" or anticipo.organizacion_id != m.organizacion_id
                or anticipo.cuenta_id != m.cuenta_id or anticipo.monto != m.monto
                or a.clase not in RENDICION or m.es_ingreso):
            raise ValidationError("La entrega solo admite justificación o reintegro de un anticipo pendiente.")
    elif a.clase in RENDICION:
        raise ValidationError("Se requiere la entrega de un anticipo.")
    elif previos.exists():
        raise ValidationError("Ya hay una corrección aplicada a este movimiento. Requiere revisión.")
    aplicado = previos.aggregate(total=Sum("monto", default=0))["total"]
    if a.clase != Clase.AUMENTAR and aplicado + a.monto > m.monto:
        raise ValidationError("El importe supera el saldo por compensar.")
    if a.clase == Clase.ANULAR and a.monto != m.monto:
        raise ValidationError("La compensación completa exige el importe original.")
    if a.clase not in SIN_CAJA and (not m.cuenta.activa or not m.cuenta.caja.activa):
        raise ValidationError("La cuenta original no está activa.")
    return aplicado


def _efectos(a, aplicado):
    m = a.original
    signo = 1 if m.es_ingreso else -1
    if a.clase == Clase.REINTEGRAR:
        a.neto = a.monto
    elif a.clase not in SIN_CAJA:
        a.neto = signo * a.monto * (1 if a.clase == Clase.AUMENTAR else -1)

    def tramo(total):
        # Redondear el acumulado evita residuos en la última rendición parcial.
        def hasta(valor):
            return (total * valor / m.monto).quantize(PRECISION, rounding=ROUND_HALF_UP)
        return hasta(aplicado + a.monto) - hasta(aplicado)

    a.monto_ves, a.monto_usd = tramo(m.monto_ves), tramo(m.monto_usd)
    a.tasa_aplicada = m.tasa_aplicada
    if a.clase == Clase.REINTEGRAR:
        try:
            tasa, _ = tasa_para(a.fecha, m.organizacion)
        except SinTasaError:
            raise ValidationError("Sin tasa para la fecha del reintegro.")
        ves, usd = convertir(a.monto, m.moneda, tasa.valor)
        a.diferencia_cambio = ves - a.monto_ves if m.moneda == "USD" else usd - a.monto_usd
        a.tasa_aplicada, a.monto_ves, a.monto_usd = tasa.valor, ves, usd


def _registrar(a, usuario):
    RegistroAuditoria.objects.create(
        organizacion_id=a.organizacion_id, usuario=usuario, modelo="AjusteCierre", objeto_id=a.pk,
        accion=RegistroAuditoria.Accion.AJUSTE_CIERRE,
        descripcion=f"{a.get_estado_display()} · {a.get_clase_display()} · movimiento #{a.original_id}")


@sensitive_variables("clave")
@transaction.atomic
def solicitar(request, pk, *, clave, uuid_cliente, fecha, clase, monto, motivo, comprobante, concepto=None):
    actor = _actor(request, clave)
    m = _origen(actor.organizacion_id, pk)
    datos = dict(organizacion_id=actor.organizacion_id, original_id=m.pk, solicitante_id=actor.user_id,
                 fecha=fecha, clase=clase, monto=monto, motivo=motivo.strip(), comprobante=comprobante.strip(),
                 concepto_id=concepto.pk if concepto else None)
    previo = AjusteCierre.objects.filter(uuid_cliente=uuid_cliente).first()
    if previo:
        if all(getattr(previo, k) == v for k, v in datos.items()):
            return previo
        raise ValidationError("Identificador de solicitud ya utilizado.")
    a = AjusteCierre(uuid_cliente=uuid_cliente, **datos)
    a.original = m
    _validar(a)
    if AjusteCierre.objects.filter(original=m, clase=clase, comprobante__iexact=a.comprobante).exclude(
            estado=Estado.RECHAZADO).exists():
        raise ValidationError("El comprobante ya está registrado para esta operación.")
    a.save(force_insert=True)
    _registrar(a, actor.user)
    return a


@sensitive_variables("clave")
@transaction.atomic
def resolver(request, pk, *, clave, aprobar, observacion):
    actor = _actor(request, clave)
    a = AjusteCierre.objects.select_for_update().filter(pk=pk, organizacion_id=actor.organizacion_id).first()
    if not a or a.solicitante_id == actor.user_id:
        raise PermissionDenied
    if a.estado != Estado.PENDIENTE or not observacion.strip():
        raise ValidationError("La solicitud debe estar pendiente y la revisión documentada.")
    solicitante = Membresia.objects.select_for_update(of=("self",)).filter(
        organizacion_id=actor.organizacion_id, user_id=a.solicitante_id, activa=True).first()
    if aprobar:
        if not getattr(settings, "APROBAR_AJUSTES_CIERRE", False):
            raise ValidationError("La política de autorización de ajustes está pendiente de aprobación.")
        if not autorizado(solicitante) or not (actor.es_dueno or solicitante.es_dueno):
            raise PermissionDenied
        a.original = _origen(actor.organizacion_id, a.original_id)
        aplicado = _validar(a)
        _efectos(a, aplicado)
    a.estado = Estado.APROBADO if aprobar else Estado.RECHAZADO
    a.observacion, a.revisor, a.revisado = observacion.strip(), actor.user, timezone.now()
    a.save(update_fields=["estado", "revisor", "observacion", "revisado", "neto", "monto_usd",
                          "monto_ves", "tasa_aplicada", "diferencia_cambio"])
    _registrar(a, actor.user)
    return a
