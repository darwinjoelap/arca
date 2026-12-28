"""Lecturas regionales. Cada agregado parte del conjunto ya autorizado."""
from datetime import date
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from finanzas import ajustes
from finanzas.models import Anticipo, Concepto, Cuenta, Movimiento, Traslado
from finanzas.services import resumen_saldos
from inventario.services import totales_por_articulo
from personal.services import saldo as saldo_personal
from organizaciones.models import Ejercicio, Membresia, Organizacion
from reportes.services import estado_ingresos_egresos
from .models import AccesoTecnico, Region
from .services import LECTURAS, casa_visible, permisos

SECCIONES = {
    "resumen": "Resumen", "finanzas": "Finanzas", "cuentas": "Cuentas y saldos",
    "movimientos": "Movimientos", "presupuestos": "Presupuestos", "partidas": "Partidas",
    "inventario": "Inventario", "anticipos": "Anticipos", "arqueos": "Arqueos",
    "cuotas": "Cuotas", "personales": "Cuentas personales", "reportes": "Reportes",
}


def periodo(params):
    hoy = timezone.localdate()
    desde = date.fromisoformat(params.get("desde") or hoy.replace(day=1).isoformat())
    hasta = date.fromisoformat(params.get("hasta") or hoy.isoformat())
    moneda = params.get("moneda", "USD")
    if desde > hasta or moneda not in ("USD", "VES"):
        raise ValueError
    return desde, hasta, moneda


def indicadores(casas, desde, hasta, moneda, permisos):
    datos = {}
    if "finanzas" in permisos:
        mov = Movimiento.objects.filter(organizacion__in=casas, estado="confirmado")
        campo = "monto_" + moneda.lower()
        flujos = mov.ordinarios().filter(fecha__range=(desde, hasta)).order_by().values("organizacion_id").annotate(
            ingresos=Sum(campo, filter=Q(tipo="ingreso"), default=0),
            egresos=Sum(campo, filter=Q(tipo="egreso"), default=0))
        por_casa = {fila["organizacion_id"]: fila for fila in flujos}
        datos["flujos"] = por_casa
        if por_casa:
            for clave in ("ingresos", "egresos"):
                datos[clave] = sum(f[clave] for f in por_casa.values())
        # Saldo actual de cuentas activas en moneda nativa, sin convertir saldos.
        cuentas = Cuenta.objects.filter(organizacion__in=casas, activa=True, caja__activa=True, moneda=moneda)
        saldo = cuentas.aggregate(s=Sum("saldo_inicial"))["s"]
        if saldo is not None:
            neto = mov.caja_efectiva().filter(cuenta__in=cuentas).aggregate(
                i=Sum("monto", filter=Q(tipo="ingreso"), default=0),
                e=Sum("monto", filter=Q(tipo="egreso"), default=0))
            tr = Traslado.objects.filter(organizacion__in=casas, estado="confirmado").aggregate(
                i=Sum("monto_destino", filter=Q(cuenta_destino__in=cuentas), default=0),
                e=Sum("monto_origen", filter=Q(cuenta_origen__in=cuentas), default=0))
            from finanzas.transferencias import asientos
            saldo += asientos().filter(cuenta__in=cuentas).aggregate(s=Sum("neto", default=0))["s"]
            saldo += ajustes.aprobados().filter(original__cuenta__in=cuentas).aggregate(s=Sum("neto", default=0))["s"]
            datos["saldo"] = saldo + neto["i"] - neto["e"] + tr["i"] - tr["e"]
    if "anticipos_cuotas" in permisos:
        ids = ajustes.pendientes(organizacion__in=casas).order_by().values("pk")
        pendientes = Anticipo.objects.filter(pk__in=ids).order_by()
        datos["por_rendir"] = dict(pendientes.values_list("organizacion_id").annotate(n=Count("id")))
        datos["pendientes"] = sum(datos["por_rendir"].values())
    return datos


@never_cache
@login_required
@require_safe
def inicio(request):
    u, q = request.user, request.GET
    regiones = Region.objects.order_by("nombre")
    if not u.is_superuser:
        regiones = regiones.filter(activa=True, accesoregional__usuario=u, accesoregional__activo=True)
    try:
        region = get_object_or_404(regiones, pk=int(q["region"])) if q.get("region") else regiones.first()
        desde, hasta, moneda = periodo(q)
    except (ValueError, OverflowError):
        return HttpResponseBadRequest("Región, fechas o moneda no válidas.")
    if not region and not u.is_superuser:
        raise PermissionDenied
    caps = permisos(u, region.pk if region else None)
    casas = Organizacion.objects.all()
    if not u.is_superuser or q.get("region"):
        casas = casas.filter(region=region)
    elif u.is_superuser:
        region = None
    if "observar" not in caps:
        casas = casas.none()
    activas = casas.filter(Organizacion.q_vigente())
    total, vigentes = casas.count(), activas.count()
    ctx = {"region": region, "regiones": regiones, "caps": caps, "total": total, "activas": vigentes,
           "inactivas": total - vigentes, "desde": desde, "hasta": hasta, "moneda": moneda}
    if "observar" in caps:
        ctx["usuarios"] = Membresia.objects.filter(organizacion__in=activas, activa=True,
                                                   user__is_active=True).values("user_id").distinct().count()
        ctx.update(indicadores(activas, desde, hasta, moneda, caps))
        if "estadisticas" not in caps:
            for clave in ("ingresos", "egresos", "saldo", "pendientes", "usuarios"):
                ctx.pop(clave, None)
    if q.get("q"):
        casas = casas.filter(nombre__icontains=q["q"].strip())
    if q.get("estado") == "activa":
        casas = casas.filter(Organizacion.q_vigente())
    elif q.get("estado") == "inactiva":
        casas = casas.exclude(Organizacion.q_vigente())
    orden = "-nombre" if q.get("orden") == "desc" else "nombre"
    pagina = Paginator(casas.order_by(orden, "pk"), 9).get_page(q.get("pagina"))
    responsables = {m.organizacion_id: m.nombre for m in Membresia.objects.filter(
        organizacion__in=pagina.object_list, es_dueno=True, activa=True).select_related("user")}
    for casa in pagina:
        casa.responsable = responsables.get(casa.pk) if casa.esta_vigente or u.is_superuser else None
        casa.flujo = ctx.get("flujos", {}).get(casa.pk)
        casa.pendientes = ctx.get("por_rendir", {}).get(casa.pk)
    ctx["pagina"] = pagina
    return render(request, "regiones/inicio.html", ctx)


def tabla(casa, seccion, q, ctx):
    if seccion == "cuentas":
        filas = [(i["cuenta"].nombre, i["cuenta"].moneda, i["saldo"])
                 for bloque in resumen_saldos(casa)["cajas"] for i in bloque["cuentas"]]
        return ["Cuenta", "Moneda", "Saldo"], filas
    _, modelo, campos = LECTURAS[seccion]
    filas = modelo.objects.filter(organizacion=casa)
    if seccion == "anticipos":
        filas = ajustes.situacion(filas, hasta=ctx["hasta"])
    nombres = {f.name for f in modelo._meta.fields}
    if "fecha" in nombres:
        ctx["fechas"] = True
        filas = filas.filter(fecha__range=(ctx["desde"], ctx["hasta"])).order_by("-fecha", "-pk")
    else:
        filas = filas.order_by("pk")
    if "estado" in nombres:
        ctx["estados"] = modelo._meta.get_field("estado").choices
        if q.get("estado_fila"):
            if q["estado_fila"] not in dict(ctx["estados"]):
                raise ValueError
            campo_estado = "estado_actual" if seccion == "anticipos" else "estado"
            filas = filas.filter(**{campo_estado: q["estado_fila"]})
    if seccion in ("movimientos", "presupuestos", "partidas"):
        ctx["ejercicios"] = Ejercicio.objects.filter(organizacion=casa)
        if q.get("ejercicio"):
            ej = get_object_or_404(ctx["ejercicios"], pk=int(q["ejercicio"]))
            campo = "presupuesto__ejercicio" if seccion == "partidas" else "ejercicio"
            filas = filas.filter(**{campo: ej})
    if seccion in ("movimientos", "partidas"):
        ctx["conceptos"] = Concepto.objects.filter(organizacion=casa)
        if q.get("concepto"):
            filas = filas.filter(concepto=get_object_or_404(ctx["conceptos"], pk=int(q["concepto"])))
    if seccion == "inventario":
        stock = totales_por_articulo(casa)
        return ["Artículo", "Código", "Clase", "Existencia", "Unidad"], [
            (a.nombre, a.codigo, a.get_clase_display(), stock.get(a.pk, 0), a.unidad) for a in filas]
    if seccion in ("movimientos", "personales"):
        monto = "monto_" + ctx["moneda"].lower()
        if seccion == "movimientos":
            return ["Fecha", "Vale", "Concepto", "Tipo", "Estado", ctx["moneda"]], filas.values_list(
                "fecha", "numero_vale", "concepto__nombre", "tipo", "estado", monto)
        ctx["miembros"] = Membresia.objects.filter(organizacion=casa).select_related("user")
        filas = filas.filter(membresia__organizacion=casa).filter(
            Q(origen__isnull=True) | Q(origen__organizacion=casa, origen__estado=Movimiento.Estado.CONFIRMADO))
        if q.get("miembro"):
            pk = int(q["miembro"])
            if not 0 < pk < 2**63:
                raise Http404
            miembro = get_object_or_404(ctx["miembros"], pk=pk)
            filas = filas.filter(membresia=miembro)
            ctx["miembro"] = miembro
            ves, usd = saldo_personal(miembro)
            ctx["saldo_miembro"] = ves if ctx["moneda"] == "VES" else usd
        return ["Fecha", "Miembro", "Concepto", "Tipo", ctx["moneda"]], filas.values_list(
            "fecha", "membresia__nombre_visible", "concepto__nombre", "tipo", monto)
    columnas = {
        "partidas": ("presupuesto__ejercicio__nombre", "concepto__nombre", "presupuesto__moneda", "modalidad", "monto_mensual", "calendario"),
        "presupuestos": ("ejercicio__nombre", "caja__nombre", "moneda", "estado", "etapa"),
        "cuotas": ("membresia__nombre_visible", "concepto__nombre", "moneda", "monto"),
        "anticipos": ("fecha", "estado_actual", "cuenta__moneda", "monto", "pendiente_actual"),
        "arqueos": ("fecha", "cuenta__nombre", "cuenta__moneda", "saldo_sistema", "contado"),
    }.get(seccion, campos)
    return [c.replace("__nombre", "").split("__")[-1].replace("_", " ").capitalize()
            for c in columnas], filas.values_list(*columnas)


@never_cache
@login_required
@require_safe
def observar(request, casa_id, seccion):
    if seccion not in SECCIONES:
        raise Http404
    requeridos = ("personales",) if seccion == "personales" else ()
    casa = casa_visible(request.user, casa_id, *requeridos)
    caps = permisos(request.user, casa.region_id)
    menu = {k: v for k, v in SECCIONES.items() if k == "resumen" or
            (k in LECTURAS and LECTURAS[k][0] in caps) or
            (k == "finanzas" and "finanzas" in caps) or
            (k == "reportes" and {"reportes", "finanzas"} <= caps)}
    if not casa.esta_vigente and not request.user.is_superuser:
        menu = {"personales": SECCIONES["personales"]}
    if seccion not in menu:
        raise PermissionDenied
    q = request.GET
    try:
        desde, hasta, moneda = periodo(q)
        ctx = dict(casa=casa, region=casa.region, caps=caps, menu=menu, titulo=menu[seccion],
                   seccion=seccion, desde=desde, hasta=hasta, moneda=moneda)
        if seccion in ("resumen", "finanzas"):
            ctx["fechas"] = "finanzas" in caps
            ctx.update(indicadores(Organizacion.objects.filter(pk=casa.pk), desde, hasta, moneda, caps))
        elif seccion == "reportes":
            ctx["fechas"] = True
            ctx["informe"] = estado_ingresos_egresos(casa, desde, hasta, None, moneda, incluir_ajustes=False)
            ctx["parametros"] = urlencode(dict(desde=desde, hasta=hasta, moneda=moneda))
        else:
            formato = q.get("formato")
            if seccion == "personales" and formato and (
                    formato not in ("pdf", "excel") or not {"reportes", formato} <= caps):
                raise PermissionDenied
            columnas, filas = tabla(casa, seccion, q, ctx)
            if seccion == "personales":
                m = ctx.get("miembro")
                detalle = {"canal": formato or "pantalla"}
                if m and not request.user.is_superuser:
                    detalle["miembro"] = m.pk
                AccesoTecnico.objects.create(actor_id=request.user.pk, region_id=casa.region_id,
                    casa_id=casa.pk, accion="Consulta de cuentas personales", detalle=detalle)
                request.consulta_registrada = True
                if formato:
                    from django.http import HttpResponse
                    from personal.reportes import estado_de_cuenta, cuentas_personales
                    from reportes.exportar import a_excel, a_pdf
                    resultado = (estado_de_cuenta(m, desde, hasta, moneda) if m else
                                 cuentas_personales(casa, desde, hasta, moneda))
                    exportar, mime = ((a_pdf, "application/pdf") if formato == "pdf" else
                        (a_excel, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
                    respuesta = HttpResponse(exportar(resultado, casa, request.user.username), content_type=mime)
                    extension = "pdf" if formato == "pdf" else "xlsx"
                    respuesta["Content-Disposition"] = f'attachment; filename="cuentas-{casa.pk}.{extension}"'
                    return respuesta
            pagina = Paginator(filas, 25).get_page(q.get("fila"))
            pagina.object_list = [list(zip(columnas, fila)) for fila in pagina.object_list]
            ctx.update(columnas=columnas, pagina=pagina)
    except ValueError:
        return HttpResponseBadRequest("Revise las fechas, moneda y filtros seleccionados.")
    return render(request, "regiones/observador.html", ctx)
