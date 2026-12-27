"""Registro de movimientos y cálculo de saldos.

Saldos (decisión A-13): el saldo de una cuenta se suma en SU moneda y es
exacto. «Ver en USD / Ver en Bs.» convierte ese saldo con la tasa vigente:
responde a «¿cuánto tengo hoy?». Los ingresos y egresos de un período, en
cambio, usan el equivalente congelado de cada movimiento: responden a
«¿cuánto entró y salió?» con la tasa del día en que ocurrió.
"""

from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from cambio.services import SinTasaError, convertir, obtener_tasa, tasa_propia
from organizaciones.models import Ejercicio, Membresia

from .models import Caja, Cuenta, CuotaMiembro, Movimiento, Traslado

CERO = Decimal("0")


def ejercicio_para(organizacion, fecha, *, bloquear=False):
    """El ejercicio abierto de la organización que contiene `fecha`, o None."""
    ejercicios = Ejercicio.objects.select_for_update(no_key=True) if bloquear else Ejercicio.objects
    # Incluso un período que sigue abierto puede estar incluido en un saldo posterior ya cerrado.
    cierres = Ejercicio.objects.filter(organizacion=organizacion, cerrado=True, fecha_fin__gte=fecha)
    return ejercicios.filter(
        organizacion=organizacion, cerrado=False, fecha_inicio__lte=fecha, fecha_fin__gte=fecha,
    ).exclude(organizacion_id__in=cierres.values("organizacion_id")).first()


def _bloquear_cuentas(organizacion, *cuentas):
    """Conservar la moneda y la caja validadas hasta terminar la escritura."""
    esperadas = {c.pk: (c.caja_id, c.moneda) for c in cuentas}
    filas = Cuenta.objects.select_for_update(no_key=True).filter(
        organizacion=organizacion, pk__in=esperadas
    ).order_by("pk").values_list("pk", "caja_id", "moneda")
    if {pk: (caja, moneda) for pk, caja, moneda in filas} != esperadas:
        raise ValidationError("La cuenta cambió o no pertenece a la casa. Revise la operación.")


def tasa_para(fecha, organizacion=None):
    """(TasaCambio, es_exacta) para `fecha`.

    Global: prefiere la del BCV; si no hay, cualquier otra global. Si se pasa
    la organización y esta cargó una tasa propia, se usa la más reciente de
    las dos; si son del mismo día, gana la propia (A-47).
    Lanza SinTasaError si no existe ninguna en esa fecha ni antes."""
    try:
        try:
            global_ = obtener_tasa(fecha, fuente="bcv")[0]
        except SinTasaError:
            global_ = obtener_tasa(fecha)[0]
    except SinTasaError:
        global_ = None
    propia = tasa_propia(organizacion, fecha) if organizacion is not None else None
    if propia is not None and (global_ is None or propia.fecha >= global_.fecha):
        return propia, propia.fecha == fecha
    if global_ is None:
        raise SinTasaError(f"No hay ninguna tasa de cambio registrada en o antes de {fecha}.")
    return global_, global_.fecha == fecha


def tasa_vigente(organizacion=None):
    """La tasa para convertir saldos hoy, o (None, False) si no hay ninguna."""
    try:
        return tasa_para(timezone.localdate(), organizacion)
    except SinTasaError:
        return None, False


@transaction.atomic
def registrar_movimiento(movimiento, *, membresia, verificar_envio=False):
    """Guarda un Movimiento nuevo ya validado por su formulario.

    Completa lo que no viene del formulario: ejercicio, tasa, número de vale
    y estado inicial. Devuelve (movimiento, creado); `creado` es False si el
    `uuid_cliente` ya existía (doble envío): se devuelve el original.
    """
    organizacion = movimiento.organizacion

    _bloquear_cuentas(organizacion, movimiento.cuenta)
    ejercicio = ejercicio_para(organizacion, movimiento.fecha, bloquear=True)
    if movimiento.uuid_cliente:
        existente = Movimiento.objects.filter(
            organizacion=organizacion, uuid_cliente=movimiento.uuid_cliente
        ).first()
        if existente:
            if existente.registrado_por_id != membresia.user_id or (verificar_envio and any(
                getattr(existente, campo) != getattr(movimiento, campo)
                for campo in ("tipo", "fecha", "cuenta_id", "concepto_id", "monto", "miembro_id",
                              "descripcion", "tercero", "referencia")
            )):
                raise ValidationError("El identificador ya se utilizó en otro envío. Revise el registro.")
            return existente, False

    if ejercicio is None:
        raise ValidationError({"fecha": "No hay un ejercicio abierto que incluya esa fecha."})
    try:
        tasa, _ = tasa_para(movimiento.fecha, organizacion)
    except SinTasaError:
        raise ValidationError(
            "No hay ninguna tasa de cambio para esa fecha ni antes. El director puede cargarla en Configuración → Tasa de cambio."
        )

    movimiento.ejercicio = ejercicio
    movimiento.tasa = movimiento.liquidacion.entrega.tasa if movimiento.operacion_fondos == 'gasto' else tasa
    movimiento.registrado_por = membresia.user
    movimiento.caja = movimiento.cuenta.caja

    # Un egreso espera aprobación solo si la organización lo exige y quien
    # registra no es director ni administrador.
    espera = (
        movimiento.tipo == Movimiento.Tipo.EGRESO
        and organizacion.requiere_aprobacion_egresos
        and not membresia.puede_administrar
    )
    movimiento.estado = Movimiento.Estado.REGISTRADO if espera else Movimiento.Estado.CONFIRMADO

    # Correlativo por caja y ejercicio. Se bloquea la fila de la caja para
    # que dos registros simultáneos no tomen el mismo número.
    Caja.objects.select_for_update().get(pk=movimiento.caja_id)
    ultimo = Movimiento.objects.filter(caja_id=movimiento.caja_id, ejercicio=ejercicio).aggregate(
        n=Max("numero_vale")
    )["n"]
    movimiento.numero_vale = (ultimo or 0) + 1

    movimiento.full_clean(exclude=["tasa_aplicada", "monto_ves", "monto_usd", "moneda"])
    movimiento.save()
    return movimiento, True


@transaction.atomic
def registrar_traslado(traslado, *, usuario):
    """Guarda un Traslado nuevo. Devuelve (traslado, creado), igual que
    `registrar_movimiento`. Si las cuentas tienen la misma moneda, el monto
    que llega es el mismo que sale, se haya escrito lo que se haya escrito."""
    organizacion = traslado.organizacion
    _bloquear_cuentas(organizacion, traslado.cuenta_origen, traslado.cuenta_destino)
    ejercicio = ejercicio_para(organizacion, traslado.fecha, bloquear=True)
    if traslado.uuid_cliente:
        existente = Traslado.objects.filter(organizacion=organizacion, uuid_cliente=traslado.uuid_cliente).first()
        if existente:
            return existente, False

    if ejercicio is None:
        raise ValidationError({"fecha": "No hay un ejercicio abierto que incluya esa fecha."})

    origen, destino = traslado.cuenta_origen, traslado.cuenta_destino
    if origen.moneda == destino.moneda:
        traslado.monto_destino = traslado.monto_origen
    elif not traslado.monto_destino:
        try:
            tasa, _ = tasa_para(traslado.fecha, organizacion)
        except SinTasaError:
            raise ValidationError({"monto_destino": "No hay tasa de cambio cargada: escribe cuánto se recibió."})
        ves, usd = convertir(traslado.monto_origen, origen.moneda, tasa.valor)
        traslado.monto_destino = usd if destino.moneda == "USD" else ves

    traslado.ejercicio = ejercicio
    traslado.registrado_por = usuario
    traslado.full_clean()
    traslado.save()
    return traslado, True


def _sumas_por_cuenta(organizacion, hasta=None):
    """{cuenta_id: neto de movimientos y traslados confirmados, en la moneda de la cuenta}."""
    qs = Movimiento.objects.caja_efectiva().filter(organizacion=organizacion, estado=Movimiento.Estado.CONFIRMADO)
    if hasta is not None:
        qs = qs.filter(fecha__lte=hasta)
    sumas = {}
    for fila in qs.values("cuenta_id", "tipo").annotate(total=Sum("monto")):
        signo = 1 if fila["tipo"] == Movimiento.Tipo.INGRESO else -1
        sumas[fila["cuenta_id"]] = sumas.get(fila["cuenta_id"], CERO) + signo * fila["total"]

    # Traslados: salen de una cuenta y entran en otra, cada monto en su moneda.
    traslados = Traslado.objects.filter(organizacion=organizacion, estado=Traslado.Estado.CONFIRMADO)
    if hasta is not None:
        traslados = traslados.filter(fecha__lte=hasta)
    for fila in traslados.values("cuenta_origen_id").annotate(total=Sum("monto_origen")):
        sumas[fila["cuenta_origen_id"]] = sumas.get(fila["cuenta_origen_id"], CERO) - fila["total"]
    for fila in traslados.values("cuenta_destino_id").annotate(total=Sum("monto_destino")):
        sumas[fila["cuenta_destino_id"]] = sumas.get(fila["cuenta_destino_id"], CERO) + fila["total"]
    from .transferencias import netos
    for pk, total in netos(Cuenta.objects.filter(organizacion=organizacion), hasta=hasta):
        sumas[pk] = sumas.get(pk, CERO) + total
    from .ajustes import netos as netos_ajustes
    for pk, total in netos_ajustes(Cuenta.objects.filter(organizacion=organizacion), hasta=hasta):
        sumas[pk] = sumas.get(pk, CERO) + total
    return sumas


def saldo_cuenta(cuenta, hasta=None):
    return cuenta.saldo_inicial + _sumas_por_cuenta(cuenta.organizacion, hasta).get(cuenta.pk, CERO)


def resumen_saldos(organizacion, tasa=None):
    """Saldos por caja y cuenta, más el total, para el panel.

    Devuelve {"cajas": [{"caja", "cuentas": [{"cuenta", "saldo", "ves", "usd"}], "ves", "usd"}],
              "ves", "usd", "convertible"}.
    Sin tasa no se puede convertir: `ves` y `usd` suman solo las cuentas de
    esa moneda y `convertible` es False, para que la pantalla lo avise.
    """
    sumas = _sumas_por_cuenta(organizacion)
    cajas, total_ves, total_usd = [], CERO, CERO
    cuentas = Cuenta.objects.filter(organizacion=organizacion, activa=True, caja__activa=True).select_related("caja")
    por_caja = {}
    for cuenta in cuentas:
        saldo = cuenta.saldo_inicial + sumas.get(cuenta.pk, CERO)
        if tasa is not None:
            ves, usd = convertir(saldo, cuenta.moneda, tasa.valor)
        else:
            ves = saldo if cuenta.moneda == "VES" else CERO
            usd = saldo if cuenta.moneda == "USD" else CERO
        bloque = por_caja.setdefault(cuenta.caja_id, {"caja": cuenta.caja, "cuentas": [], "ves": CERO, "usd": CERO})
        bloque["cuentas"].append({"cuenta": cuenta, "saldo": saldo, "ves": ves, "usd": usd})
        bloque["ves"] += ves
        bloque["usd"] += usd
        total_ves += ves
        total_usd += usd
    cajas = sorted(por_caja.values(), key=lambda b: b["caja"].nombre.lower())
    return {"cajas": cajas, "ves": total_ves, "usd": total_usd, "convertible": tasa is not None}


def totales_por_caja(organizacion, desde, hasta):
    """{caja_id: {"ingreso": {"ves","usd"}, "egreso": {...}}} de lo confirmado entre dos fechas."""
    resultado = {}
    filas = (
        Movimiento.objects.ordinarios().filter(
            organizacion=organizacion, estado=Movimiento.Estado.CONFIRMADO, fecha__gte=desde, fecha__lte=hasta,
        )
        .values("caja_id", "tipo")
        .annotate(ves=Sum("monto_ves"), usd=Sum("monto_usd"))
    )
    for fila in filas:
        bloque = resultado.setdefault(fila["caja_id"], {
            "ingreso": {"ves": CERO, "usd": CERO}, "egreso": {"ves": CERO, "usd": CERO}})
        bloque[fila["tipo"]] = {"ves": fila["ves"] or CERO, "usd": fila["usd"] or CERO}
    return resultado


def totales_periodo(organizacion, desde, hasta):
    """Ingresos y egresos confirmados entre dos fechas, con el equivalente
    congelado de cada movimiento. {"ingreso": {"ves","usd"}, "egreso": {...}}"""
    totales = {
        Movimiento.Tipo.INGRESO: {"ves": CERO, "usd": CERO},
        Movimiento.Tipo.EGRESO: {"ves": CERO, "usd": CERO},
    }
    filas = (
        Movimiento.objects.ordinarios().filter(
            organizacion=organizacion, estado=Movimiento.Estado.CONFIRMADO, fecha__gte=desde, fecha__lte=hasta,
        )
        .values("tipo")
        .annotate(ves=Sum("monto_ves"), usd=Sum("monto_usd"))
    )
    for fila in filas:
        totales[fila["tipo"]] = {"ves": fila["ves"] or CERO, "usd": fila["usd"] or CERO}
    return {"ingreso": totales[Movimiento.Tipo.INGRESO], "egreso": totales[Movimiento.Tipo.EGRESO]}


# --- Cuotas de miembros -----------------------------------------------------


def _meses_entre(desde, hasta):
    """Cuántos meses calendario hay de `desde` a `hasta`, ambos incluidos."""
    if hasta < desde:
        return 0
    return (hasta.year - desde.year) * 12 + hasta.month - desde.month + 1


def estado_cuotas(organizacion, ejercicio, hasta=None, membresia=None):
    """Lo esperado contra lo pagado de cada cuota dentro del ejercicio, hasta
    el mes de `hasta` (por defecto hoy). Cada cuota en SU moneda.

    Devuelve una lista de dicts: cuota, meses, esperado, pagado, pendiente
    (positivo = debe; negativo = pagó de más) y ultimo_pago.
    """
    hasta = min(hasta or timezone.localdate(), ejercicio.fecha_fin)
    cuotas = CuotaMiembro.objects.filter(organizacion=organizacion).select_related(
        "membresia", "membresia__user", "membresia__tipo", "concepto")
    if membresia is not None:
        cuotas = cuotas.filter(membresia=membresia)
    resultado = []
    for cuota in cuotas:
        inicio = max(cuota.vigente_desde, ejercicio.fecha_inicio)
        fin = min(cuota.vigente_hasta or hasta, hasta)
        meses = _meses_entre(inicio, fin) if fin >= inicio.replace(day=1) else 0
        campo = "monto_usd" if cuota.moneda == "USD" else "monto_ves"
        pagos = Movimiento.objects.ordinarios().filter(
            organizacion=organizacion, estado=Movimiento.Estado.CONFIRMADO, tipo=Movimiento.Tipo.INGRESO,
            miembro=cuota.membresia_id, concepto=cuota.concepto_id,
            fecha__gte=inicio.replace(day=1), fecha__lte=ejercicio.fecha_fin,
        ).aggregate(total=Sum(campo), ultimo=Max("fecha"))
        esperado, pagado = cuota.monto * meses, pagos["total"] or CERO
        if not meses and not pagado:
            continue  # la cuota todavía no aplica en este ejercicio
        resultado.append({
            "cuota": cuota, "meses": meses, "esperado": esperado, "pagado": pagado,
            "pendiente": esperado - pagado, "ultimo_pago": pagos["ultimo"],
        })
    return resultado


# --- Arqueo y anticipos (Fase 8) ---------------------------------------------


@transaction.atomic
def registrar_arqueo(*, organizacion, cuenta, contado, fecha, nota, usuario):
    from .models import Arqueo

    _bloquear_cuentas(organizacion, cuenta)
    if Ejercicio.objects.select_for_update().filter(
            organizacion=organizacion, fecha_fin__gte=fecha, cerrado=True).exists():
        raise ValidationError("No se puede registrar un arqueo en un ejercicio cerrado.")
    return Arqueo.objects.create(
        organizacion=organizacion, cuenta=cuenta, fecha=fecha, contado=contado, nota=nota,
        saldo_sistema=saldo_cuenta(cuenta, fecha), realizado_por=usuario,
    )


@transaction.atomic
def ajustar_arqueo(arqueo, *, membresia):
    """Lleva la diferencia al libro: sobrante como ingreso, faltante como egreso."""
    from .models import Arqueo

    arqueo.refresh_from_db(from_queryset=Arqueo.objects.select_for_update())
    if arqueo.ajuste_id:
        raise ValidationError("Este arqueo ya tiene su ajuste registrado.")
    if arqueo.cuadra:
        raise ValidationError("El arqueo cuadra: no hay nada que ajustar.")
    sobra = arqueo.diferencia > 0
    movimiento, _ = registrar_movimiento(Movimiento(
        organizacion=arqueo.organizacion, tipo=Movimiento.Tipo.INGRESO if sobra else Movimiento.Tipo.EGRESO,
        fecha=arqueo.fecha, cuenta=arqueo.cuenta, monto=abs(arqueo.diferencia),
        descripcion=f"{'Sobrante' if sobra else 'Faltante'} de arqueo del {arqueo.fecha:%d/%m/%Y}",
    ), membresia=membresia)
    arqueo.ajuste = movimiento
    arqueo.save(update_fields=["ajuste"])
    return movimiento


def _directiva(organizacion, membresia):
    actor = Membresia.objects.select_for_update(of=("self",)).filter(
        pk=membresia.pk, organizacion=organizacion, activa=True, user_id=membresia.user_id,
        user__is_active=True).first()
    if not actor or not actor.puede_administrar:
        raise ValidationError("Se requiere administración vigente de la casa.")
    return actor


@transaction.atomic
def entregar_anticipo(*, organizacion, cuenta, monto, fecha, motivo, miembro, tercero, membresia, comprobante='', uuid_cliente=None):
    from .models import Anticipo

    _bloquear_cuentas(organizacion, cuenta)
    membresia = _directiva(organizacion, membresia)
    if fecha > timezone.localdate() or not cuenta.activa or not cuenta.caja.activa:
        raise ValidationError("Revise la fecha y la cuenta de entrega.")
    if miembro and not Membresia.objects.select_for_update().filter(organizacion=organizacion, pk=miembro.pk, activa=True).exists():
        raise ValidationError("El miembro no está activo en esta casa.")
    if monto > saldo_cuenta(cuenta):
        raise ValidationError({"monto": "La cuenta no tiene saldo suficiente para entregar ese anticipo."})
    entrega, creado = registrar_movimiento(Movimiento(
        operacion_fondos='entrega', referencia=comprobante, uuid_cliente=uuid_cliente,
        organizacion=organizacion, tipo=Movimiento.Tipo.EGRESO, fecha=fecha, cuenta=cuenta, monto=monto,
        descripcion=f"Por justificar: {motivo}"[:200], miembro=miembro, tercero=tercero,
    ), membresia=membresia)
    if not creado:
        raise ValidationError("La entrega ya se registró. Revise el listado.")
    return Anticipo.objects.create(
        organizacion=organizacion, cuenta=cuenta, fecha=fecha, monto=monto, motivo=motivo, miembro=miembro,
        tercero=tercero, entrega=entrega, entregado_por=membresia.user,
    )


@transaction.atomic
def rendir_anticipo(anticipo, *, fecha, lineas, membresia, recibido=CERO, devolver=False,
                     comprobante="", version=None):
    """Bloqueo y revisión del saldo antes de registrar gastos o una recepción real."""
    from .models import Anticipo
    from .ajustes import PRECISION

    a = Anticipo.objects.select_for_update().get(pk=anticipo.pk)
    _bloquear_cuentas(a.organizacion, a.cuenta)
    actor = _directiva(a.organizacion, membresia)
    if a.estado != "pendiente" or a.entrega.estado != "confirmado":
        raise ValidationError("La entrega ya no está pendiente.")
    if a.entrega.ejercicio.cerrado or ejercicio_para(a.organizacion, a.fecha, bloquear=True) != a.entrega.ejercicio:
        raise ValidationError("Ejercicio cerrado. Use los ajustes de cierre.")
    if ejercicio_para(a.organizacion, fecha, bloquear=True) != a.entrega.ejercicio:
        raise ValidationError("La liquidación debe pertenecer al ejercicio abierto de entrega.")
    if fecha < a.fecha or fecha > timezone.localdate() or a.aplicaciones.filter(fecha__gt=fecha).exists():
        raise ValidationError("Revise la fecha de la operación.")
    if not a.cuenta.activa or not a.cuenta.caja.activa:
        raise ValidationError("La cuenta de origen no está activa.")
    if recibido < 0 or (recibido and (lineas or devolver)) or (a.devolver_resto and not recibido):
        raise ValidationError("Confirme la recepción por separado.")
    if not (recibido or lineas or devolver) or any(v <= 0 or (c and not c.activo) for c, _, v in lineas):
        raise ValidationError("Indique gastos válidos o marque el saldo para devolución.")
    usado = a.aplicaciones.aggregate(total=Sum("monto", default=0))["total"]
    if usado + recibido + sum(v for _, _, v in lineas) > a.monto:
        raise ValidationError("El exceso sobre el anticipo requiere justificación y autorización específica.")
    # Los formularios envían el último vale observado. Una segunda petición queda obsoleta.
    if version is not None and version != a.version_fondos:
        raise ValidationError("La entrega cambió. Revise el detalle antes de continuar.")
    if version is None and (usado or a.devolver_resto):
        raise ValidationError("Actualice el detalle de la entrega.")
    otra = "ves" if a.moneda == "USD" else "usd"
    total = getattr(a.entrega, "monto_" + otra)

    def equivalente(valor):
        return (total * valor / a.monto).quantize(PRECISION, rounding=ROUND_HALF_UP)

    for concepto, descripcion, monto in ([(None, "Reintegro recibido", recibido)] if recibido else lineas):
        tramo = equivalente(usado + monto) - equivalente(usado)
        movimiento = Movimiento(
            organizacion=a.organizacion, cuenta=a.cuenta, fecha=fecha, miembro=a.miembro, tercero=a.tercero,
            tipo="ingreso" if recibido else "egreso", concepto=concepto, descripcion=descripcion,
            monto=monto, referencia=comprobante, liquidacion=a,
            operacion_fondos="reintegro" if recibido else "gasto")
        if recibido:
            movimiento._otra, movimiento._base_historica = otra, tramo
        else:
            movimiento._equivalentes_entrega = (a.entrega.tasa_aplicada,
                tramo if otra == "ves" else monto, tramo if otra == "usd" else monto)
        registrar_movimiento(movimiento, membresia=actor)
        if not recibido:
            a.gastos.add(movimiento)
        usado += monto
    a.devolver_resto = devolver or a.devolver_resto
    if usado == a.monto:
        a.estado, a.fecha_rendicion = "rendido", fecha
        a.gastado = a.gastos.aggregate(total=Sum("monto", default=0))["total"]
    a.save(update_fields=["devolver_resto", "estado", "fecha_rendicion", "gastado"])
    return a


@transaction.atomic
def anular_anticipo(anticipo, *, usuario, motivo):
    from .models import Anticipo

    anticipo = Anticipo.objects.select_for_update().get(pk=anticipo.pk)
    actor = Membresia.objects.filter(organizacion=anticipo.organizacion, user=usuario, activa=True).first()
    if not actor:
        raise ValidationError("Se requiere administración vigente de la casa.")
    _directiva(anticipo.organizacion, actor)
    if anticipo.aplicaciones.exists() or anticipo.devolver_resto or anticipo.estado != Anticipo.Estado.PENDIENTE:
        raise ValidationError("Solo se anula un anticipo que sigue por rendir.")
    anticipo.entrega.transicionar(Movimiento.Estado.ANULADO, usuario, motivo=f"Anticipo anulado: {motivo}", anular_entrega=True)
    anticipo.estado = Anticipo.Estado.ANULADO
    anticipo.save(update_fields=["estado"])
    return anticipo
