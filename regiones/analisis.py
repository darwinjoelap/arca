"""Proyecciones de lectura para el centro regional."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.db.models import F, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from finanzas import ajustes
from finanzas.models import Concepto, Cuenta, Movimiento, Traslado
from organizaciones.models import Ejercicio, Organizacion
from presupuestos.models import PartidaPresupuestaria, Presupuesto
from presupuestos.services import fin_de_mes, meses_del_ejercicio
from reportes.estructura import Columna, Fila, Reporte, MONTO, PORCENTAJE, TOTAL
from reportes.exportar import a_excel, a_pdf
from .models import PartidaRegional, Region, VinculoConcepto
from .panel import periodo
from .services import clasificar, permisos

BASE = {"observar", "finanzas", "estadisticas", "comparar", "reportes"}
PERIODOS = {"rango": "Personalizado", "mes": "Mes", "trimestre": "Trimestre",
            "anio": "Año", "ejercicio": "Ejercicio común"}


def intervalo(q, ids):
    modo = q.get("periodo", "rango")
    if modo not in PERIODOS:
        raise ValueError
    params = q.copy()
    if modo != "rango":
        params["hasta"] = params.get("desde", "")
    inicio, fin, moneda = periodo(params)
    ejercicios = Ejercicio.objects.filter(organizacion_id__in=ids)
    opciones = sorted(set(ejercicios.values_list("fecha_inicio", "fecha_fin")))
    if modo == "ejercicio":
        inicio, fin = map(date.fromisoformat, q["ejercicio"].split("/"))
        ejercicios = ejercicios.filter(fecha_inicio=inicio, fecha_fin=fin)
        if ejercicios.count() != len(ids) or set(ejercicios.values_list("organizacion_id", flat=True)) != set(ids):
            raise ValueError
    else:
        ejercicios = None
        if modo != "rango":
            n = {"mes": 1, "trimestre": 3, "anio": 12}[modo]
            mes = (inicio.month - 1) // n * n + 1
            inicio = inicio.replace(month=mes, day=1)
            fin = fin_de_mes(inicio.replace(month=mes+n-1))
    return inicio, fin, moneda, ejercicios, opciones


def fondos(ids, moneda):
    cuentas = Cuenta.objects.filter(organizacion_id__in=ids, activa=True, caja__activa=True,
                                    caja__organizacion_id=F("organizacion_id"), moneda=moneda)
    mov = Movimiento.objects.caja_efectiva().filter(organizacion_id__in=ids, cuenta__in=cuentas,
                                    cuenta__organizacion_id=F("organizacion_id"), estado="confirmado")
    tr = Traslado.objects.filter(organizacion_id__in=ids, estado="confirmado",
                                 cuenta_origen__organizacion_id=F("organizacion_id"),
                                 cuenta_destino__organizacion_id=F("organizacion_id"))
    saldos = defaultdict(Decimal)
    for qs, campo, signo in [(cuentas, "saldo_inicial", 1), (mov.filter(tipo="ingreso"), "monto", 1),
                             (mov.filter(tipo="egreso"), "monto", -1),
                             (tr.filter(cuenta_destino__in=cuentas), "monto_destino", 1),
                             (tr.filter(cuenta_origen__in=cuentas), "monto_origen", -1)]:
        for casa, valor in qs.order_by().values_list("organizacion_id").annotate(s=Sum(campo)):
            saldos[casa] += valor * signo
    from finanzas.transferencias import netos
    for casa, total in netos(cuentas, "cuenta__organizacion_id"):
        saldos[casa] += total
    for casa, total in ajustes.netos(cuentas, "organizacion_id"):
        saldos[casa] += total
    return saldos


def tabla(clave, titulo, campos, filas):
    columnas = [Columna(c, ancho=2) if isinstance(c, str) else c for c in campos]
    return Reporte(clave, titulo, columnas=columnas, filas=[Fila(list(f)) for f in filas], horizontal=True)


def importes(*nombres):
    return [Columna(n, MONTO, 1.4) for n in nombres]


def ejecutar(ctx, grupos, avisos):
    ids, inicio, fin = ctx["ids"], ctx["desde"], ctx["hasta"]
    aprobados = Presupuesto.objects.filter(
        organizacion_id__in=ids, estado="aprobado", ejercicio__fecha_inicio__lte=fin,
        ejercicio__fecha_fin__gte=inicio, ejercicio__organizacion_id=F("organizacion_id"),
        caja__organizacion_id=F("organizacion_id"))
    if ctx["ejercicios"] is not None:
        aprobados = aprobados.filter(ejercicio__in=ctx["ejercicios"])
    cubiertas = set(aprobados.values_list("organizacion_id", flat=True))
    for i in ids:
        if i not in cubiertas:
            avisos.append([ids[i], "Sin presupuesto aprobado para el intervalo", "ejecucion"])
    planes = {p.pk: p for p in aprobados.filter(moneda=ctx["moneda"]).select_related("ejercicio")}
    lineas = PartidaPresupuestaria.objects.filter(
        presupuesto_id__in=planes, organizacion_id=F("presupuesto__organizacion_id"),
        concepto__organizacion_id=F("organizacion_id"))
    eventos = defaultdict(list)
    for c, d, p in VinculoConcepto.objects.filter(
            concepto__organizacion_id__in=ids, partida__region=ctx["region"], desde__lte=fin
    ).order_by("-desde").values_list("concepto_id", "desde", "partida_id"):
        eventos[c].append((d, p))
    # Un presupuesto mensual no tiene fecha diaria. Separar meses con cambios de vigencia.
    cobertura = set()
    ambiguos = set()
    plan = defaultdict(Decimal)
    for linea in lineas.select_related("concepto"):
        pid, c, tipo = linea.presupuesto_id, linea.concepto_id, linea.concepto.tipo
        if ctx["concepto"] and c != ctx["concepto"]:
            continue
        pres = planes[pid]
        for mes in meses_del_ejercicio(pres.ejercicio):
            a = max(mes, pres.ejercicio.fecha_inicio)
            b = min(fin_de_mes(mes), pres.ejercicio.fecha_fin)
            if a > fin or b < inicio:
                continue
            partida = next((p for d, p in eventos[c] if d <= a), None)
            if any(a < d <= b for d, p in eventos[c]):
                ambiguos.update((pres.organizacion_id, p, tipo) for d, p in eventos[c] if d <= b)
                ambiguos.add((pres.organizacion_id, None, tipo))
                partida = -1
            if linea.clasificacion_id and linea.clasificacion_id in ctx["nombres"]:
                partida = linea.clasificacion_id
            if ctx["partida"] is None or ctx["partida"] == (partida or 0):
                cobertura.add((pres.organizacion_id, pres.caja_id, pres.ejercicio_id, mes, c, tipo))
                plan[pres.organizacion_id, partida, tipo] += linea.previsto(mes)
    real = defaultdict(Decimal)
    for (i, mes, tipo, c, p, caja, ej), valor in grupos.items():
        if (i, caja, ej, mes, c, tipo) not in cobertura:
            ambiguos.add((i, p, tipo))
        real[i, p, tipo] += valor
    filas = []
    totales = defaultdict(lambda: [Decimal(), Decimal()])
    for key in sorted(real.keys() | plan.keys(), key=str):
        i, p, tipo = key
        valor, meta = real[key], plan.get(key)
        nombre = ctx["nombres"][p]
        comparable = meta is not None and p != -1 and key not in ambiguos
        filas.append([ids[i], nombre, tipo, meta, valor,
                      valor-meta if comparable else None,
                      valor*100/meta if comparable and meta else None])
        totales[tipo][0] += meta or 0
        totales[tipo][1] += valor
        if comparable and valor != meta:
            motivo = "Exceso de gasto" if tipo == "egreso" and valor > meta else "Desviación"
            avisos.append([ids[i], f"{motivo} · {tipo} · {nombre} · {valor-meta:+.2f}", "ejecucion"])
    rep = tabla("ejecucion", "Ejecución por partida", ["Casa", "Partida", "Tipo",
                *importes("Plan", "Real", "Real − plan"), Columna("Ejecución", PORCENTAJE)], filas)
    for tipo, (meta, valor) in sorted(totales.items()):
        comparable = not any(k[2] == tipo and (k in ambiguos or k[1] == -1) for k in real.keys() | plan.keys())
        rep.filas.append(Fila(["Conjunto", "", tipo, meta, valor, valor-meta if comparable and meta else None,
                               valor*100/meta if comparable and meta else None], TOTAL))
    rep.notas = ["Plan mensual completo por mes incluido, solo presupuestos aprobados en la moneda elegida.",
                 "Real incluye toda caja, incluso sin plan comparable. Vacío indica falta de referencia.",
                 "Los cambios dentro del mes se separan sin repartir el plan. El real sigue la fecha de cada movimiento.",
                 "Los ajustes de ejercicios anteriores se presentan por separado, fuera de la ejecución ordinaria."]
    return rep


def transferencias(ctx, avisos):
    from django.db.models import Prefetch, Q
    from finanzas.models import EventoTransferencia, Transferencia

    ids, inicio, fin = ctx["ids"], ctx["desde"], ctx["hasta"]
    region = ctx["region"]
    eventos = EventoTransferencia.objects.filter(fecha__lte=fin).order_by("pk")
    ordenes = Transferencia.objects.filter(
        Q(origen_id__in=ids.keys()) | Q(destino_id__in=ids.keys()), region=region,
        origen__region=region, destino__region=region, moneda=ctx["moneda"]
    ).exclude(pk__in=EventoTransferencia.objects.filter(
        tipo__in=["recibida", "devuelta"], fecha__lt=inicio).values("transferencia_id")
    ).prefetch_related(Prefetch("eventos", queryset=eventos, to_attr="historial")).order_by("pk")
    filas = []
    detalle = "movimientos" in ctx["caps"]
    agrupados = defaultdict(lambda: [Decimal()] * 5)
    pendientes = set()
    totales = [Decimal()] * 5
    for t in ordenes:
        if not t.historial:
            continue
        inicial, ultimo = t.historial[0], t.historial[-1]
        sale, entra = t.origen_id in ids, t.destino_id in ids
        pendiente = ultimo.tipo in ("enviada", "rechazada")
        if ultimo.fecha < inicio and not pendiente:
            continue
        valores = [
            t.monto if sale and inicial.fecha < inicio else 0,
            t.monto if sale and inicial.fecha >= inicio else 0,
            t.monto if entra and ultimo.tipo == "recibida" else 0,
            t.monto if sale and ultimo.tipo == "devuelta" else 0,
            t.monto if sale and pendiente else 0,
        ]
        clase = "Interna" if sale and entra else "Salida externa" if sale else "Entrada externa"
        if t.revierte_id:
            clase += " · reversión"
        extremo = "Fuera de selección"
        etiqueta = f"{ids.get(t.origen_id, extremo)} → {ids.get(t.destino_id, extremo)}"
        estado = f"{ultimo.get_tipo_display()} · {ultimo.fecha}"
        if detalle:
            etiqueta += f" · {t.uuid_cliente} · {inicial.fecha}"
            filas.append([etiqueta, clase, estado, *valores])
        else:
            grupo = (etiqueta, clase, ultimo.get_tipo_display())
            agrupados[grupo] = [a+b for a, b in zip(agrupados[grupo], valores)]
        totales = [a+b for a, b in zip(totales, valores)]
        if pendiente:
            casa = t.destino_id if ultimo.tipo == "enviada" else t.origen_id
            motivo = "Recepción pendiente" if ultimo.tipo == "enviada" else "Devolución pendiente"
            if casa in ids:
                pendientes.add((ids[casa], f"{motivo} al {fin}", "transferencias"))
    avisos.extend(sorted(pendientes))
    filas.extend([*clave, *valores] for clave, valores in agrupados.items())
    rep = tabla("transferencias", "Transferencias entre casas", ["Trayecto", "Alcance", "Estado al corte",
        *importes("Tránsito inicial", "Envíos", "Recibido", "Devuelto", "Tránsito final")], filas)
    if filas:
        rep.filas.append(Fila(["Conjunto", "", "", *totales], TOTAL))
    rep.notas = ["Importes en moneda original, fuera del resultado ordinario. Sin concepto ni partida.",
                 "El tránsito se atribuye al origen hasta la recepción o devolución. Un rechazo mantiene el tránsito.",
                 "Externa indica que solo una casa pertenece a la selección. Cada columna cuenta solo su extremo incluido."]
    return rep


def comparar_intervalos(ctx, casas, mov, campo):
    a, b = ctx["otro_desde"], ctx["otro_hasta"]
    datos = mov.filter(fecha__range=(a, b)).order_by().values_list("organizacion_id", "tipo").annotate(s=Sum(campo))
    anterior = {(i, tipo): valor for i, tipo, valor in datos}
    filas = []
    for i, (ing, egr) in casas.items():
        x, y = anterior.get((i, "ingreso"), 0), anterior.get((i, "egreso"), 0)
        filas.append([ctx["ids"][i], x, y, x-y, ing, egr, ing-egr, ing-egr-x+y])
    rep = tabla("intervalos", "Comparación de intervalos", ["Casa", *importes("Ingreso A", "Egreso A",
        "Resultado A", "Ingreso B", "Egreso B", "Resultado B", "Diferencia B − A")], filas)
    if filas:
        rep.filas.append(Fila(["Conjunto", *(sum(col) for col in list(zip(*filas))[1:])], TOTAL))
    rep.notas = [f"A · {a} a {b}. B · período principal. Importes absolutos sin ajuste por duración."]
    return rep


def construir(ctx):
    ids, caps, moneda = ctx["ids"], ctx["caps"], ctx["moneda"]
    inicio, fin = ctx["desde"], ctx["hasta"]
    campo = "monto_" + moneda.lower()
    mov = clasificar(Movimiento.objects.ordinarios().filter(estado="confirmado"),
                     casas=ids.keys(), region=ctx["region"])
    if ctx["concepto"]:
        mov = mov.filter(concepto_id=ctx["concepto"])
    if ctx["partida"] is not None:
        mov = mov.filter(partida_regional=ctx["partida"] or None)
    universo = mov
    mov = universo.filter(fecha__range=(inicio, fin))
    if ctx["ejercicios"] is not None:
        mov = mov.filter(ejercicio__in=ctx["ejercicios"])
    agregados = mov.order_by().annotate(mes=TruncMonth("fecha")).values_list(
        "organizacion_id", "mes", "tipo", "concepto_id", "partida_regional", "caja_id", "ejercicio_id").annotate(total=Sum(campo))
    grupos = {tuple(k): v for *k, v in agregados}
    casas = {i: [Decimal(), Decimal()] for i in ids}
    meses = defaultdict(lambda: [Decimal(), Decimal()])
    conceptos = defaultdict(Decimal)
    nombres = ctx["nombres"]
    for (i, mes, tipo, c, p, caja, ej), valor in grupos.items():
        indice = int(tipo == "egreso")
        casas[i][indice] += valor
        meses[mes, i][indice] += valor
        conceptos[i, tipo, c, p] += valor
    vigentes = ctx["vigentes"]
    saldos = fondos(vigentes, moneda)
    filas = [[ids[i], a, b, a-b, saldos.get(i)] for i, (a, b) in casas.items()]
    resumen = tabla("resumen", "Estado consolidado", ["Casa", *importes("Ingresos", "Egresos", "Resultado",
                                                                        "Fondos actuales")], filas)
    total = [sum(f[j] for f in filas) for j in (1, 2, 3)]
    total.append(sum(saldos.values()) if saldos else None)
    resumen.filas.append(Fila(["Conjunto", *total], TOTAL))
    resumen.notas = ["Fondos actuales de cuentas y cajas activas en moneda original de casas vigentes. "
                     "Independientes del intervalo, concepto y partida. Sin dato cuando no hay cuentas aplicables."]
    ctx["tarjetas"] = list(zip([c.titulo for c in resumen.columnas[1:]], total))
    ctx["escala"] = max([1] + [max(a, b) for a, b in casas.values()])
    ctx["barras"] = filas
    mensual = tabla("mensual", "Evolución mensual", ["Mes", "Casa", *importes("Ingresos", "Egresos", "Resultado")],
                    [(str(m)[:7], ids[i], a, b, a-b) for (m, i), (a, b) in sorted(meses.items())])
    mensual.notas = ["Solo meses con movimientos confirmados. Los meses extremos pueden ser parciales."]
    cat = ctx["conceptos"]
    detalle = tabla("conceptos", "Conceptos y partidas", ["Casa", "Tipo", "Concepto", "Partida", *importes("Monto")],
                    [(ids[i], t, cat.get(c, "Sin concepto"), nombres[p], v)
                     for (i, t, c, p), v in sorted(conceptos.items(), key=str)])
    cambios = []
    for (mes, i), (a, b) in sorted(meses.items()):
        anterior = date(mes.year - (mes.month == 1), (mes.month - 2) % 12 + 1, 1)
        if anterior >= inicio and fin_de_mes(mes) <= fin:
            x, y = meses.get((anterior, i), (0, 0))
            cambios.append([ids[i], str(anterior)[:7], str(mes)[:7], a-x, b-y, a-b-x+y])
    variacion = tabla("comparacion", "Comparación mensual",
        ["Casa", "Anterior", "Actual", *importes("Dif. ingresos", "Dif. egresos", "Dif. resultado")], cambios)
    variacion.notas = ["Mes actual con actividad menos mes anterior completo del intervalo, sin registros equivale a cero."]
    informes = [resumen, mensual, variacion, detalle]
    if ctx["otro_desde"]:
        informes.append(comparar_intervalos(ctx, casas, universo, campo))
    ctx["serie"] = mensual.filas
    ctx["maximo"] = max([1] + [max(f.celdas[2:4]) for f in mensual.filas])
    avisos = [[ids[i], "Casa inactiva", "resumen"] for i in ids if i not in vigentes]
    if "transferencias" in caps:
        informes.append(transferencias(ctx, avisos))
    if "presupuestos" in caps:
        informes.append(ejecutar(ctx, grupos, avisos))
    if "anticipos_cuotas" in caps:
        pendientes = ajustes.pendientes(organizacion_id__in=vigentes,
            cuenta__organizacion_id=F("organizacion_id"), cuenta__moneda=moneda).order_by("fecha", "pk")
        anticipos = tabla("anticipos", "Por justificar", ["Casa", "Fecha", *importes(
            "Entrega", "Justificado", "Recibido", "Por justificar", "Por recibir", "Pendiente")],
            [(ids[a.organizacion_id], a.fecha.isoformat(), a.monto, a.justificado, a.reintegrado,
              a.por_justificar, a.por_devolver, a.pendiente_actual) for a in pendientes])
        anticipos.notas = ["Pendientes actuales en moneda original de casas vigentes, sin filtro de fecha o categoría.",
                           "Pendiente suma lo que falta justificar y las devoluciones por recibir. No sumar a caja."]
        if anticipos.filas:
            resumen.notas.append(
                f"Pendientes actuales en {moneda} · Por justificar {sum(f.celdas[5] for f in anticipos.filas):.2f}"
                f" · Devoluciones por recibir {sum(f.celdas[6] for f in anticipos.filas):.2f}. Fuera de caja.")
        informes.append(anticipos)
        for nombre in sorted({f.celdas[0] for f in anticipos.filas}):
            avisos.append([nombre, "Anticipos pendientes de rendición", "anticipos"])
    if "movimientos" in caps:
        from reportes.ajustes import detalle as detalle_ajustes
        registros = ajustes.aprobados().filter(organizacion_id__in=ids, fecha__range=(inicio, fin))
        if "anticipos_cuotas" not in caps:
            registros = registros.exclude(original__anticipo_entregado__isnull=False)
        if ctx["ejercicios"] is not None:
            registros = registros.filter(ejercicio__in=ctx["ejercicios"])
        if ctx["concepto"] or ctx["partida"] is not None:
            registros = registros.filter(original__in=universo)
        if ctx["clave"] != "ajustes":
            registros = registros.none()
        rep_ajustes = detalle_ajustes(registros, moneda, ids)
        rep_ajustes.notas.append("Fecha y ejercicio del ajuste. Concepto y partida de la operación original.")
        informes.append(rep_ajustes)
        resumen.notas.append("Consulte los ajustes de cierre por separado. Sus efectos en caja integran los fondos actuales.")
        datos = mov.order_by("-fecha", "-pk").values_list(
            "organizacion_id", "fecha", "numero_vale", "tipo", "concepto_id", "partida_regional", campo)
        if ctx["clave"] != "movimientos":
            datos = ()
        elif not ctx["exportando"]:
            datos = ctx["pagina"] = Paginator(datos, 50).get_page(ctx["numero_pagina"])
        informes.append(tabla("movimientos", "Movimientos confirmados",
            ["Casa", "Fecha", "Vale", "Tipo", "Concepto", "Partida", *importes("Monto")],
            [(ids[i], d.isoformat(), str(n), t, cat.get(c, "Sin concepto"), nombres[p], v)
             for i, d, n, t, c, p, v in datos]))
    if "alertas" in caps:
        if "presupuestos" in caps and not ctx["concepto"]:
            catalogo = PartidaRegional.objects.filter(region=ctx["region"], activa=True).prefetch_related("casas")
            vinculos = VinculoConcepto.objects.filter(concepto__organizacion_id__in=ids,
                partida__region=ctx["region"], desde__lte=fin).order_by("concepto_id", "-desde").distinct("concepto_id")
            usados = set(vinculos.values_list("concepto__organizacion_id", "partida_id"))
            for item in catalogo:
                if ctx["partida"] not in (None, item.pk):
                    continue
                alcance = ids if item.todas else ids.keys() & {c.pk for c in item.casas.all()}
                for i in alcance:
                    if (i, item.pk) not in usados:
                        avisos.append([ids[i], f"Sin asociación al cierre · {item.nombre}", "conceptos"])
        informes.append(tabla("alertas", "Alertas", ["Casa", "Motivo", "Detalle"], avisos))
    for fila, i in zip(resumen.filas, ids):
        fila.enlace = i
    return {r.clave: r for r in informes}


@never_cache
@login_required
@require_safe
def analisis(request, formato=None):
    q = request.GET
    try:
        otro_desde = otro_hasta = None
        if q.get("otro_desde") or q.get("otro_hasta"):
            otro_desde = date.fromisoformat(q["otro_desde"])
            otro_hasta = date.fromisoformat(q["otro_hasta"])
            if otro_desde > otro_hasta:
                raise ValueError
        rid = int(q["region"])
        caps = permisos(request.user, rid)
        if not BASE <= caps or (formato and (formato not in ("pdf", "excel") or formato not in caps)):
            raise PermissionDenied
        region = get_object_or_404(Region, pk=rid)
        estado = q.get("estado", "activa")
        if estado not in ("activa", "inactiva", "todas"):
            raise ValueError
        disponibles = Organizacion.objects.filter(region=region).order_by("nombre", "pk")
        if estado == "activa":
            disponibles = disponibles.filter(Organizacion.q_vigente())
        elif estado == "inactiva":
            disponibles = disponibles.exclude(Organizacion.q_vigente())
        seleccion = set(map(int, q.getlist("casa")))
        opciones = {c.pk: c for c in disponibles}
        if seleccion - opciones.keys():
            raise PermissionDenied
        ids = {i: c.nombre + ("" if c.esta_vigente else " (inactiva)")
               for i, c in opciones.items() if not seleccion or i in seleccion}
        vigentes = [i for i in ids if opciones[i].esta_vigente]
        desde, hasta, moneda, ejercicios, fechas = intervalo(q, ids)
        conceptos = {c: f"{ids[i]} · {n}" for c, i, n in Concepto.objects.filter(
            organizacion_id__in=ids).values_list("pk", "organizacion_id", "nombre")}
        nombres = dict(PartidaRegional.objects.filter(region=region).values_list("pk", "nombre"))
        nombres[None] = "Sin asociación"
        nombres[-1] = "Cambio intramensual"
        concepto = int(q["concepto"]) if q.get("concepto") else None
        partida = int(q["partida"]) if q.get("partida") else None
        if (concepto is not None and concepto not in conceptos) or (partida not in (None, 0) and
                (partida < 0 or partida not in nombres)):
            raise PermissionDenied
    except (KeyError, ValueError, OverflowError):
        return HttpResponseBadRequest("Revise fechas, moneda y ejercicio común a todas las casas.")
    ctx = dict(region=region, caps=caps, ids=ids, vigentes=vigentes, desde=desde, hasta=hasta,
               ejercicios=ejercicios, fechas=fechas, moneda=moneda, opciones=opciones, seleccion=seleccion,
               estado=estado, conceptos=conceptos, nombres=nombres, concepto=concepto, partida=partida,
               periodos=PERIODOS, modo=q.get("periodo", "rango"), recurso="analisis")
    ctx.update(exportando=bool(formato), numero_pagina=q.get("pagina"))
    ctx.update(otro_desde=otro_desde, otro_hasta=otro_hasta)
    clave = ctx["clave"] = q.get("informe", "resumen")
    if clave == "intervalos" and not otro_desde:
        clave = ctx["clave"] = "resumen"
    informes = construir(ctx)
    if clave not in informes:
        raise PermissionDenied
    rep = informes[clave]
    rep.subtitulo = f"{desde} a {hasta} · {moneda} · {PERIODOS[ctx['modo']]} · Estado {estado}"
    rep.notas.extend(["Casas incluidas · " + (", ".join(ids.values()) or "Ninguna"),
                      "Concepto · " + conceptos.get(concepto, "Todos"),
                      "Partida · " + (nombres[partida or None] if partida is not None else "Todas")])
    if formato:
        exportar, extension, mime = (a_pdf, "pdf", "application/pdf") if formato == "pdf" else (
            a_excel, "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        cabecera = SimpleNamespace(nombre=region.nombre, rif="", telefono="")
        return HttpResponse(exportar(rep, cabecera, request.user.username), content_type=mime,
                            headers={"Content-Disposition": f'attachment; filename="ARCA-{clave}.{extension}"'})
    ctx.update(informes=informes, rep=rep, generado=timezone.localtime(), titulo="Análisis financiero")
    return render(request, "regiones/analisis.html", ctx)
