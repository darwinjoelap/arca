"""Ajustes de un cierre. La entrega anterior nunca se sustituye."""
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models.functions import Coalesce
from django.db.models import OuterRef, Subquery, Case, DecimalField, F, Q, Sum, Value, When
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
    anulados = aprobados().filter(rectifica__isnull=False)
    if hasta:
        anulados = anulados.filter(fecha__lte=hasta)
    filtro &= Q(entrega__ajustes_cierre__pk__in=AjusteCierre.objects.exclude(
        pk__in=anulados.values("rectifica_id")).values("pk"))
    origen = "entrega__ajustes_cierre__monto"
    # Consultas separadas para evitar multiplicar gastos por ajustes de cierre.
    def ordinario(tipo):
        filas = Movimiento.objects.filter(liquidacion_id=OuterRef("pk"), estado="confirmado",
                                          organizacion_id=OuterRef("organizacion_id"), tipo=tipo)
        if hasta:
            filas = filas.filter(fecha__lte=hasta)
        total = filas.order_by().values("liquidacion").annotate(s=Sum("monto")).values("s")
        return Coalesce(Subquery(total), Value(Decimal(0)))

    qs = anticipos.annotate(
        justificado=ordinario("egreso") + Sum(origen, filter=filtro & Q(entrega__ajustes_cierre__clase=Clase.JUSTIFICAR), default=0),
        reintegrado=ordinario("ingreso") + Sum(origen, filter=filtro & Q(entrega__ajustes_cierre__clase=Clase.REINTEGRAR), default=0),
    )
    vigente = Q(estado="pendiente")
    if hasta:
        vigente |= Q(provisional=True, estado="rendido", fecha_rendicion__gt=hasta)
    return qs.annotate(
        pendiente_actual=Case(
            When(vigente, then=F("monto") - F("justificado") - F("reintegrado")),
            default=Value(0), output_field=DecimalField()),
    ).annotate(estado_actual=Case(
        When(pendiente_actual__gt=0, then=Value("pendiente")),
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


def _firma(m):
    from regiones.models import Cargo

    ultimo = Cargo.objects.filter(miembro=m).order_by("-pk").values_list("pk", flat=True).first()
    return {"miembro": m.pk, "cargo": ultimo, "version": m.user.version_sesion,
            "rol": "director" if m.es_dueno else m.tipo.compartido.codigo}


def _equipo(casa_id):
    """Un nombramiento sigue contando aunque el acceso o la membresía estén suspendidos."""
    from regiones.models import Cargo

    cargos = ("subdirector", "secretario")
    otro = Membresia.objects.filter(organizacion_id=casa_id, es_dueno=False).filter(
        Q(es_administrador=True) | Q(tipo__compartido__codigo__in=cargos)).exists()
    # Detectar también un nombramiento intermedio retirado antes de la revisión.
    hito = Cargo.objects.filter(miembro__organizacion_id=casa_id, tipo__codigo__in=cargos).order_by(
        "-pk").values_list("pk", flat=True).first()
    return otro, hito


def _individual(m, original, equipo=None):
    if not m.es_dueno:
        return False
    otro, hito = equipo or _equipo(m.organizacion_id)
    if otro:
        return False
    # Reenviar el mismo vale, incluso con otro UUID, no rebaja una revisión en curso.
    anteriores = AjusteCierre.objects.filter(original=original).exclude(estado=Estado.APROBADO)
    return all(f.get("individual") and f.get("hito") == hito for f in anteriores.values_list("firma", flat=True))


def _modo(a, actor, solicitante):
    if not autorizado(solicitante) or not a.firma:
        raise PermissionDenied
    if any(a.firma.get(k) != v for k, v in _firma(solicitante).items()):
        raise PermissionDenied
    if actor.user_id == a.solicitante_id:
        if not _individual(actor, a.original_id):
            raise PermissionDenied
        return AjusteCierre.Modo.INDIVIDUAL
    if actor.es_dueno == solicitante.es_dueno or actor.pk == solicitante.pk:
        raise PermissionDenied
    return AjusteCierre.Modo.DOBLE


def preparar_revision(historial, actor, original):
    individual = _individual(actor, original)
    for a in historial:
        a.revisable = a.estado == Estado.PENDIENTE and (a.solicitante_id != actor.user_id or individual)


def rectificables(original):
    return aprobados().filter(original=original, rectifica=None).exclude(
        clase=Clase.REINTEGRAR).exclude(pk__in=aprobados().filter(
            rectifica__isnull=False).values("rectifica_id"))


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
    if m.liquidacion_id or hasattr(m, "asignacion_personal") or m.anticipos_rendidos.exists() or hasattr(m, "arqueo_ajustado"):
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
    historial = aprobados().filter(original=m)
    if historial.filter(fecha__gt=a.fecha).exists():
        raise ValidationError("Existen ajustes posteriores de la misma operación. Revise la fecha.")
    if a.clase == Clase.RECTIFICAR:
        previo = rectificables(m).filter(pk=a.rectifica_id, fecha__lte=a.fecha).first()
        if not previo or a.monto != previo.monto or (previo.neto and (
                not m.cuenta.activa or not m.cuenta.caja.activa)):
            raise ValidationError("Seleccione un ajuste vigente de este vale y su importe íntegro.")
        a.rectifica = previo
        return
    if a.rectifica_id:
        raise ValidationError("El vínculo debe corresponder a una rectificación.")
    previos = historial.filter(rectifica=None).exclude(pk__in=historial.filter(
        rectifica__isnull=False).values("rectifica_id"))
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
    if anticipo:
        aplicado += anticipo.aplicaciones.aggregate(s=Sum("monto", default=0))["s"]
        if anticipo.devolver_resto and a.clase == Clase.JUSTIFICAR:
            raise ValidationError("El saldo está reservado para devolución.")
    if anticipo and aplicado + a.monto > m.monto:
        raise ValidationError("El exceso sobre el anticipo requiere justificación y autorización específica.")
    if a.clase != Clase.AUMENTAR and aplicado + a.monto > m.monto:
        raise ValidationError("El importe supera el saldo por compensar.")
    if a.clase == Clase.ANULAR and a.monto != m.monto:
        raise ValidationError("La compensación completa exige el importe original.")
    if a.clase not in SIN_CAJA and (not m.cuenta.activa or not m.cuenta.caja.activa):
        raise ValidationError("La cuenta original no está activa.")
    return aplicado, previos


def _efectos(a, acumulado):
    if a.rectifica_id:
        previo = a.rectifica
        a.neto = -previo.neto
        a.monto_ves, a.monto_usd = previo.monto_ves, previo.monto_usd
        a.tasa_aplicada = previo.tasa_aplicada
        return
    aplicado, previos = acumulado
    m = a.original
    signo = 1 if m.es_ingreso else -1
    if a.clase == Clase.REINTEGRAR:
        a.neto = a.monto
    elif a.clase not in SIN_CAJA:
        a.neto = signo * a.monto * (1 if a.clase == Clase.AUMENTAR else -1)

    def tramo(total, campo):
        # Redondear el acumulado evita residuos en la última rendición parcial.
        def hasta(valor):
            return (total * valor / m.monto).quantize(PRECISION, rounding=ROUND_HALF_UP)
        consumido = Decimal(0)
        if hasattr(m, "anticipo_entregado"):
            for pago in m.anticipo_entregado.aplicaciones.all():
                consumido += getattr(pago, campo)
                if campo != "monto_" + m.moneda.lower():
                    consumido -= pago.diferencia_fondos
        for previo in previos:
            consumido += getattr(previo, campo)
            if campo != "monto_" + m.moneda.lower():
                consumido -= previo.diferencia_cambio
        equivalente = hasta(aplicado + a.monto) - consumido
        if equivalente < 0:
            raise ValidationError("Los equivalentes no concilian. Revise los tramos y sus rectificaciones.")
        return equivalente

    a.monto_ves, a.monto_usd = tramo(m.monto_ves, "monto_ves"), tramo(m.monto_usd, "monto_usd")
    a.tasa_aplicada = m.tasa_aplicada
    if a.clase == Clase.REINTEGRAR:
        try:
            tasa, _ = tasa_para(a.fecha, m.organizacion)
        except SinTasaError:
            raise ValidationError("Sin tasa para la fecha del reintegro.")
        ves, usd = convertir(a.monto, m.moneda, tasa.valor)
        a.diferencia_cambio = ves - a.monto_ves if m.moneda == "USD" else usd - a.monto_usd
        a.tasa_aplicada, a.monto_ves, a.monto_usd = tasa.valor, ves, usd


def _registrar(a, actor):
    RegistroAuditoria.objects.create(
        organizacion_id=a.organizacion_id, usuario=actor.user, modelo="AjusteCierre", objeto_id=a.pk,
        accion=RegistroAuditoria.Accion.AJUSTE_CIERRE,
        descripcion=(f"{a.get_estado_display()} · {a.get_clase_display()} · movimiento #{a.original_id}"
                     f" · solicitante #{a.solicitante_id} · {a.firma.get('rol', 'anterior')}"
                     f" · {a.get_modo_display() or 'sin aprobación'} · actuación de {_firma(actor)['rol']}"
                     + (f" · rectifica #{a.rectifica_id}" if a.rectifica_id else "")))


@sensitive_variables("clave")
@transaction.atomic
def solicitar(request, pk, *, clave, uuid_cliente, fecha, clase, monto, motivo, comprobante, concepto=None,
              rectifica=None):
    actor = _actor(request, clave)
    m = _origen(actor.organizacion_id, pk)
    datos = dict(organizacion_id=actor.organizacion_id, original_id=m.pk, solicitante_id=actor.user_id,
                 fecha=fecha, clase=clase, monto=monto, motivo=motivo.strip(), comprobante=comprobante.strip(),
                 concepto_id=concepto.pk if concepto else None, rectifica_id=rectifica.pk if rectifica else None)
    previo = AjusteCierre.objects.filter(uuid_cliente=uuid_cliente).first()
    if previo:
        if all(getattr(previo, k) == v for k, v in datos.items()):
            return previo
        raise ValidationError("Identificador de solicitud ya utilizado.")
    a = AjusteCierre(uuid_cliente=uuid_cliente, **datos)
    a.original = m
    _validar(a)
    equipo = _equipo(m.organizacion_id)
    a.firma = {**_firma(actor), "individual": _individual(actor, m, equipo), "hito": equipo[1]}
    if AjusteCierre.objects.filter(original=m, clase=clase, comprobante__iexact=a.comprobante).exclude(
            estado=Estado.RECHAZADO).exists():
        raise ValidationError("El comprobante ya está registrado para esta operación.")
    a.save(force_insert=True)
    _registrar(a, actor)
    return a


@sensitive_variables("clave")
@transaction.atomic
def resolver(request, pk, *, clave, aprobar, observacion, confirmar=False):
    actor = _actor(request, clave)
    a = AjusteCierre.objects.select_for_update().filter(pk=pk, organizacion_id=actor.organizacion_id).first()
    if not a or (not aprobar and a.solicitante_id == actor.user_id):
        raise PermissionDenied
    if a.estado != Estado.PENDIENTE or not observacion.strip():
        raise ValidationError("La solicitud debe estar pendiente y la revisión documentada.")
    if aprobar:
        if not settings.APROBAR_AJUSTES_CIERRE:
            raise ValidationError("La aprobación de ajustes está suspendida.")
        if confirmar is not True:
            raise ValidationError("Confirme expresamente la aprobación y su efecto contable.")
        solicitante = Membresia.objects.select_for_update(of=("self",)).filter(
            organizacion_id=actor.organizacion_id, user_id=a.solicitante_id, activa=True).first()
        if not solicitante:
            raise PermissionDenied
        solicitante.user = Usuario.objects.select_for_update().get(pk=a.solicitante_id)
        a.modo = _modo(a, actor, solicitante)
        a.original = _origen(actor.organizacion_id, a.original_id)
        aplicado = _validar(a)
        _efectos(a, aplicado)
    a.estado = Estado.APROBADO if aprobar else Estado.RECHAZADO
    a.observacion, a.revisor, a.revisado = observacion.strip(), actor.user, timezone.now()
    a.save(update_fields=["modo", "estado", "revisor", "observacion", "revisado", "neto", "monto_usd",
                          "monto_ves", "tasa_aplicada", "diferencia_cambio"])
    _registrar(a, actor)
    return a
