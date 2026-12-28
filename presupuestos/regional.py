from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import F, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from core.mixins import requiere_permiso
from organizaciones.models import Organizacion
from regiones.analisis import BASE, tabla, importes
from regiones.models import Region, PartidaRegional
from regiones.services import permisos
from reportes.exportar import a_excel, a_pdf

from .entregas import visibles
from .models import Presupuesto, Plantilla
from .planes import estructura, guardar_plantilla, meses, region_casas, transicion, vigente


def contexto(request, region_id):
    caps = permisos(request.user, region_id)
    if "presupuestos" not in caps:
        raise PermissionDenied
    return dict(region=get_object_or_404(Region, pk=region_id, activa=True), caps=caps,
                recurso="presupuestos", titulo="Presupuestos")


def propuestas():
    return Presupuesto.objects.select_related("organizacion", "ejercicio", "caja", "plantilla").filter(
        caja__organizacion_id=F("organizacion_id"), ejercicio__organizacion_id=F("organizacion_id"))


def tabla_meses(plan, fechas):
    totales = {tipo: [] for tipo in ["ingreso", "egreso"]}
    for tipo in totales:
        for m in fechas:
            totales[tipo].append(sum((Decimal(a["meses"].get(m, a["monto"]))
                                      for a in plan.values() if a["tipo"] == tipo), Decimal(0)))
    return [(m, i, e, i-e) for m, i, e in zip(fechas + ["Total"], *(v+[sum(v)] for v in totales.values()))]


@requiere_permiso()
@require_http_methods(["GET", "POST"])
def local(request, pk):
    return editor(request, pk, {}, {"organizacion": request.organizacion})


@never_cache
@login_required
@sensitive_post_parameters("clave_actual")
@require_http_methods(["GET", "POST"])
def revisar(request, region_id, pk):
    ctx = contexto(request, region_id)
    return editor(request, pk, ctx, {"organizacion__region": ctx["region"]})


def editor(request, pk, ctx, alcance):
    p = get_object_or_404(propuestas(), pk=pk, **alcance)
    region = ctx.get("region")
    if not p.organizacion.region_id or (p.plantilla_id and p.plantilla.region_id != p.organizacion.region_id):
        raise PermissionDenied
    if request.method == "POST":
        try:
            transicion(request, pk, region)
            return redirect(request.path)
        except ValidationError as e:
            ctx["error"] = " ".join(e.messages)
            p.refresh_from_db()
    caps = ctx.get("caps", set())
    abierto = p.organizacion.esta_vigente and not p.ejercicio.cerrado
    local_editable = abierto and not region and p.flujo in ("borrador", "devuelto")
    revisor = abierto and "revisar_plan" in caps
    editable = local_editable or (revisor and p.flujo == "revision")
    filas, reglas = estructura(p)
    fechas = meses(p)
    plan = p.propuesta if p.revision else vigente(p)
    ctx["precargado"] = p.historial.filter(numero=p.revision, accion="distribuir").exists()
    if not region and not p.revision and not p.plantilla_id:
        ctx["aviso"] = "Para iniciar el plan use conceptos asociados por Dirección al catálogo regional."
    if set(plan) - filas.keys():
        ctx["aviso"] = "Hay conceptos del plan sin clasificación vigente. Revise las asociaciones antes de editar."
    campos = []
    sugerencias = {}
    if ctx["precargado"]:
        incluidas = {v["partida"] for v in plan.values()}
        for k, (_, r, regla) in sorted(filas.items(), key=lambda par: int(par[0])):
            if regla.get("referencia") and r.pk not in incluidas:
                sugerencias[k] = regla["referencia"]
                incluidas.add(r.pk)
    for k, (c, r, regla) in filas.items():
        v = plan.get(k, {})
        campos.append((k, c, r, regla, v, [(m, v.get("meses", {}).get(m, "")) for m in fechas], sugerencias.get(k, "")))
    campos.sort(key=lambda x: (x[3].get("orden", 1000000), x[1].nombre))
    permiso = "modificar_plan" if p.estado == "aprobado" else "aprobar_plan"
    ctx.update(p=p, campos=campos, reglas=reglas, plan=plan, totales=tabla_meses(plan, fechas),
               versiones=p.historial.select_related("actor"), editar=editable, revisor=revisor,
               enviar=local_editable and request.membresia.es_dueno and not ctx["precargado"], aprobar=abierto and permiso in caps,
               modificar=abierto and not region and p.flujo == "aprobado",
               base="regiones/base.html" if region else "base.html")
    return render(request, "presupuestos/plan.html", ctx, status=400 if ctx.get("error") else 200)


@never_cache
@login_required
@sensitive_post_parameters("clave_actual")
@require_http_methods(["GET", "POST"])
def plantilla(request, region_id, pk=None):
    ctx = contexto(request, region_id)
    if "plantillas" not in ctx["caps"]:
        raise PermissionDenied
    region = ctx["region"]
    t = get_object_or_404(Plantilla, region=region, pk=pk) if pk else Plantilla(region=region)
    if request.method == "POST":
        try:
            nueva = guardar_plantilla(request, region, pk)
            return redirect("plan_plantilla", region_id, nueva.pk)
        except ValidationError as e:
            ctx["error"] = " ".join(e.messages)
    if t.publicada and "comparar" in ctx["caps"]:
        ctx["entregas"] = visibles(region_id).filter(plantilla=t)
    filas = {a["id"]: a for a in t.lineas}
    catalogo = PartidaRegional.objects.filter(region=region, activa=True).order_by("tipo", "nombre")
    ctx.update(t=t, casas=region_casas(region), seleccion=list(t.casas.all()) if pk else [],
               filas=[(a, filas.get(a.pk)) for a in catalogo])
    return render(request, "presupuestos/plantilla.html", ctx, status=400 if ctx.get("error") else 200)


def seguimiento(planes, region, moneda, filtro, partidas, caps):
    """Agregar el libro una vez. La ejecución se clasifica a fecha del movimiento."""
    from django.db.models import Sum
    from finanzas.models import Movimiento
    from regiones.services import clasificar
    from regiones.models import VinculoConcepto
    from .services import meses_del_ejercicio

    filas, resumen, alertas = [], [], []
    totales = defaultdict(lambda: [Decimal(0)]*3)
    importes_por_plan = defaultdict(dict)
    por_caja = {(p.organizacion_id, p.caja_id, p.ejercicio_id): p for p in planes}
    if "finanzas" in caps and por_caja:
        casas = {o for o, _, _ in por_caja}
        movimientos = clasificar(Movimiento.objects.ordinarios().filter(
            estado="confirmado", ejercicio_id__in={e for _, _, e in por_caja},
            fecha__gte=F("ejercicio__fecha_inicio"), fecha__lte=F("ejercicio__fecha_fin")),
            casas=casas, region=region)
        for o, caja, ej, tipo, pid, total in movimientos.order_by().values_list(
                "organizacion_id", "caja_id", "ejercicio_id", "tipo", "partida_regional"
                ).annotate(total=Sum("monto_" + moneda.lower())):
            p = por_caja.get((o, caja, ej))
            if p:
                importes_por_plan[p.pk][tipo, pid] = total
    historial = defaultdict(list)
    for c, inicio, partida in VinculoConcepto.objects.filter(
            partida__region=region, concepto__organizacion__region=region
            ).order_by("-desde").values_list("concepto_id", "desde", "partida_id"):
        historial[c].append((inicio, partida))

    for p in planes:
        eventos = list(p.historial.all())
        actual = {str(a.concepto_id): dict(partida=a.clasificacion_id, nombre=a.concepto.nombre,
                  tipo=a.concepto.tipo, meses=a.calendario, monto=a.monto_mensual) for a in p.partidas.all()
                  if a.organizacion_id == p.organizacion_id and a.concepto.organizacion_id == p.organizacion_id}
        original = next((v.datos for v in reversed(eventos) if v.accion == "enviar"),
                        p.propuesta if p.revision else actual)
        valores = defaultdict(lambda: [Decimal(0)]*3)
        for clave, monto in importes_por_plan[p.pk].items():
            valores[clave][2] += monto
        for i, plan in enumerate((original, actual if p.estado == "aprobado" else {})):
            for k, a in plan.items():
                for mes in meses_del_ejercicio(p.ejercicio):
                    pid = a["partida"] or next((r for d, r in historial[int(k)]
                                                if d <= max(mes, p.ejercicio.fecha_inicio)), None)
                    cantidad = a["meses"].get(mes.strftime("%Y-%m"), a["monto"])
                    valores[a["tipo"], pid][i] += Decimal(cantidad)
        visible = not filtro or any(str(a["partida"]) == filtro for a in p.propuesta.values())
        ejercicio = f"{p.ejercicio.nombre} ({p.ejercicio.fecha_inicio:%d/%m/%y}–{p.ejercicio.fecha_fin:%d/%m/%y})"
        casa = p.organizacion.nombre + ("" if p.organizacion.esta_vigente else " · Inactiva")
        for (tipo, pid), v in sorted(valores.items(), key=str):
            if filtro and filtro != str(pid):
                continue
            visible = True
            nombre = partidas.get(str(pid), "Sin clasificación")
            if "alertas" in caps and v[1] < v[2] and tipo == "egreso" and p.estado == "aprobado":
                alertas.append(f"{p.organizacion.nombre} · {p.caja.nombre} · {nombre}")
            base = [casa, p.caja.nombre, ejercicio, tipo, nombre]
            filas.append(base + (v+[v[1]-v[2]] if "finanzas" in caps else v[:2]))
            grupos = [f"{casa} (#{p.organizacion_id})"]
            if "comparar" in caps:
                grupos.append("Consolidado")
            for grupo in grupos:
                suma = totales[grupo, ejercicio, tipo]
                for i, valor in enumerate(v):
                    suma[i] += valor
        if visible:
            resumen.append((p, p.Etapa(p.flujo).label, eventos[:1]))
    consolidados = [[g, "", e, t, "Total"] + (v+[v[1]-v[2]] if "finanzas" in caps else v[:2])
                    for (g, e, t), v in sorted(totales.items())]
    return resumen, alertas, consolidados + filas


@never_cache
@login_required
@require_http_methods(["GET"])
def panel(request, region_id):
    ctx = contexto(request, region_id)
    caps, region, q = ctx["caps"], ctx["region"], request.GET
    formato = q.get("formato")
    if formato and (formato not in ("pdf", "excel") or not {"exportar_plan", "reportes", formato} <= caps):
        raise PermissionDenied
    if not BASE <= caps:
        caps = caps - {"finanzas"}
    casas = region_casas(region)
    planes = propuestas().filter(organizacion__region=region)
    moneda = q.get("moneda", "USD")
    if moneda not in ("USD", "VES"):
        raise Http404
    ejercicios = list(planes.order_by("ejercicio__nombre").values_list("ejercicio__nombre", flat=True).distinct())
    if not q.get("ejercicio"):
        casas = casas.filter(Organizacion.q_vigente())
    elegidas = set(q.getlist("casa"))
    if elegidas:
        ids = [x.pk for x in casas if str(x.pk) in elegidas]
        if len(ids) != len(elegidas):
            raise PermissionDenied
        casas = casas.filter(pk__in=ids)
    if "comparar" not in caps:
        if len(elegidas) > 1:
            raise PermissionDenied
        if not elegidas:
            casas = casas.none()
        if formato and not elegidas:
            raise PermissionDenied
    if q.get("q"):
        casas = casas.filter(nombre__icontains=q["q"])
    planes = planes.filter(organizacion__in=casas, moneda=moneda).filter(
        Q(plantilla=None) | Q(plantilla__region=region))
    if q.get("estado") and q["estado"] not in Presupuesto.Etapa.values:
        raise Http404
    if q.get("ejercicio"):
        planes = planes.filter(ejercicio__nombre=q["ejercicio"])
    faltan = casas.exclude(pk__in=planes.values("organizacion_id"))
    partidas = {str(r.pk): r.nombre for r in PartidaRegional.objects.filter(region=region)}
    filtro = q.get("partida")
    if filtro and filtro not in partidas:
        raise Http404
    seleccion = [p for p in planes.prefetch_related("historial", "partidas__concepto")
                 if not q.get("estado") or p.flujo == q["estado"]]
    resumen, alertas, filas = seguimiento(seleccion, region, moneda, filtro, partidas, caps)
    importes_plan = ["Propuesta", "Aprobado"]
    if "finanzas" in caps:
        importes_plan += ["Ejecutado", "Plan − real"]
    columnas = ["Casa", "Caja", "Ejercicio", "Tipo", "Partida", *importes_plan]
    if formato:
        rep = tabla("presupuestos", "Presupuestos · " + moneda, [*columnas[:5], *importes(*importes_plan)],
                    filas)
        rep.subtitulo = region.nombre + " · " + (q.get("ejercicio") or "Todos los ejercicios")
        rep.notas.extend(["Casas: " + ", ".join(casas.values_list("nombre", flat=True)),
                          "Estado: " + (q.get("estado") or "Todos"), "Partida: " + partidas.get(filtro, "Todas")])
        generar, mime, ext = (a_pdf, "application/pdf", "pdf") if formato == "pdf" else (
            a_excel, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx")
        return HttpResponse(generar(rep, SimpleNamespace(nombre=region.nombre, rif="", telefono=""),
                                    request.user.username), content_type=mime,
                            headers={"Content-Disposition": f'attachment; filename="presupuestos.{ext}"'})
    entregas = visibles(region.pk).filter(organizacion__in=casas, plantilla__moneda=moneda)
    if q.get("ejercicio"):
        entregas = entregas.filter(presupuesto__ejercicio__nombre=q["ejercicio"])
    if q.get("estado"):
        entregas = entregas.filter(presupuesto__etapa=q["estado"])
    if filtro:
        entregas = entregas.filter(plantilla__lineas__contains=[{"id": int(filtro)}])
    ctx["entregas"] = entregas
    ctx.update(casas=region_casas(region), elegidas=q.getlist("casa"), ejercicios=ejercicios,
               estados=Presupuesto.Etapa.choices, partidas=partidas, moneda=moneda, filtros=q.urlencode(),
               resumen=resumen, filas=filas, columnas=columnas, faltan=faltan, alertas=alertas,
               pendientes=sum(p.flujo in ("enviado", "revision") for p, _, _ in resumen),
               plantillas=Plantilla.objects.filter(region=region).order_by("-pk"))
    ctx["indicadores"] = [("Presupuestos", len(resumen)), ("Pendientes de revisión", ctx["pendientes"]),
                          ("Sin presupuesto", len(faltan))]
    if {"finanzas", "alertas"} <= caps:
        ctx["indicadores"].append(("Excesos", len(alertas)))
    return render(request, "presupuestos/panel.html", ctx)
