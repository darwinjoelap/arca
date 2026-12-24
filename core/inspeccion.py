"""Consultas durante el cierre. Nunca ejecutar las vistas operativas de la casa."""
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from finanzas import ajustes
from finanzas.models import AjusteCierre, Anticipo, Arqueo, EventoTransferencia, Movimiento, Traslado
from organizaciones.models import Ejercicio, Membresia, Organizacion, TipoMiembro
from personal import reportes as personales
from presupuestos.models import Presupuesto
from regiones.models import AccesoTecnico, Cargo
from regiones.panel import indicadores, periodo, tabla
from reportes import services as informes
from .models import RegistroAuditoria

# Cada entrada representa una proyección. Nunca heredar acciones de una vista nueva.
MENU = {
    "inicio": "Panel",
    "organizaciones:miembro_lista": "Miembros y cargos",
    "organizaciones:tipo_lista": "Tipos de miembro",
    "personal:reporte_cuentas": "Cuentas personales",
    "finanzas:caja_lista": "Cuentas y saldos",
    "finanzas:movimiento_lista": "Movimientos",
    "finanzas:traslado_lista": "Traslados",
    "finanzas:transferencias": "Transferencias",
    "finanzas:arqueo_lista": "Arqueos",
    "finanzas:anticipo_lista": "Anticipos y rendiciones",
    "finanzas:cuota_lista": "Cuotas",
    "presupuestos:lista": "Presupuestos",
    "organizaciones:ejercicio_lista": "Ejercicios",
    "reportes:inicio": "Ingresos y egresos",
    "reportes:analisis": "Análisis",
    "organizaciones:configuracion": "Configuración",
    "organizaciones:bitacora_lista": "Bitácora",
}
RUTAS = {
    **MENU,
    "personal:resumen": "Cuentas personales",
    "personal:cuenta": "Cuentas personales",
    "personal:asignaciones": "Cuentas personales",
    "personal:cuenta_de_miembro": "Estado de cuenta personal",
    "finanzas:movimiento_detalle": "Movimiento",
    "finanzas:arqueo_detalle": "Conciliación",
    "finanzas:anticipo_detalle": "Rendición",
    "presupuestos:detalle": "Ejecución presupuestaria",
    "reportes:presupuesto": "Ejecución presupuestaria",
}
TABLAS = {"finanzas:caja_lista": "cuentas", "finanzas:cuota_lista": "cuotas"}


def _informe(reporte):
    return [col.titulo for col in reporte.columnas], [fila.celdas for fila in reporte.filas]


def _datos(casa, ruta, pk, ctx):
    desde, hasta, moneda = ctx["desde"], ctx["hasta"], ctx["moneda"]
    periodo_local = (casa, desde, hasta, None, moneda)
    miembros = Membresia.objects.filter(organizacion=casa).select_related("user", "tipo")
    if ruta == "inicio":
        ctx.update(indicadores(Organizacion.objects.filter(pk=casa.pk), desde, hasta, moneda,
                               {"finanzas", "anticipos_cuotas"}))
        return tabla(casa, "cuentas", {}, ctx)
    if ruta in TABLAS:
        return tabla(casa, TABLAS[ruta], {}, ctx)
    if ruta == "organizaciones:miembro_lista":
        ctx["cargos"] = Cargo.objects.filter(miembro__organizacion=casa).select_related(
            "miembro__user", "tipo").order_by("-desde")
        return ["Miembro", "Cargo o tipo", "Activo", "Administrador"], [
            (m.nombre, m.rol_visible, m.activa, m.puede_administrar) for m in miembros.order_by("pk")]
    if ruta == "organizaciones:tipo_lista":
        return ["Tipo", "Activo", "Cuenta personal"], TipoMiembro.objects.filter(
            organizacion=casa).order_by("pk").values_list("nombre", "activo", "tiene_cuenta_personal")
    if ruta.startswith("personal:"):
        if pk:
            miembro = get_object_or_404(miembros, pk=pk)
            ctx["titular"] = miembro.nombre
            return _informe(personales.estado_de_cuenta(miembro, desde, hasta, moneda))
        ctx["titulares"] = personales.miembros_con_cuenta(casa)
        return _informe(personales.cuentas_personales(casa, desde, hasta, moneda))
    if ruta in ("finanzas:movimiento_lista", "finanzas:movimiento_detalle"):
        mov = Movimiento.objects.filter(organizacion=casa, cuenta__organizacion=casa)
        if pk:
            original = get_object_or_404(mov, pk=pk)
            ctx["ajustes"] = AjusteCierre.objects.filter(organizacion=casa, original=original)
            mov = mov.filter(pk=pk)
        else:
            mov = mov.filter(fecha__range=(desde, hasta))
            ctx["detalle"] = "finanzas:movimiento_detalle"
        return ["ID", "Fecha", "Vale", "Cuenta", "Concepto", "Tipo", "Estado", "USD", "VES"], (
            mov.order_by("-fecha", "-pk").values_list("pk", "fecha", "numero_vale", "cuenta__nombre",
                "concepto__nombre", "tipo", "estado", "monto_usd", "monto_ves"))
    if ruta == "finanzas:traslado_lista":
        return ["Origen", "Importe", "Destino", "Importe", "Estado"], Traslado.objects.filter(
            organizacion=casa, cuenta_origen__organizacion=casa, cuenta_destino__organizacion=casa
        ).order_by("-pk").values_list("cuenta_origen__nombre", "monto_origen",
                                       "cuenta_destino__nombre", "monto_destino", "estado")
    if ruta == "finanzas:transferencias":
        eventos = EventoTransferencia.objects.filter(
            Q(transferencia__origen=casa) | Q(transferencia__destino=casa)
        ).order_by("-pk")
        return ["Referencia", "Fecha", "Evento", "Importe", "Moneda"], eventos.values_list(
            "transferencia__referencia", "fecha", "tipo", "transferencia__monto", "transferencia__moneda")
    if ruta == "finanzas:arqueo_lista":
        ctx["detalle"] = "finanzas:arqueo_detalle"
        return ["ID", "Fecha", "Cuenta", "Moneda", "Sistema", "Conteo"], Arqueo.objects.filter(
            organizacion=casa, cuenta__organizacion=casa, fecha__range=(desde, hasta)
        ).order_by("-fecha", "-pk").values_list("pk", "fecha", "cuenta__nombre", "cuenta__moneda",
                                                "saldo_sistema", "contado")
    if ruta == "finanzas:anticipo_lista":
        ctx["detalle"] = "finanzas:anticipo_detalle"
        anticipos = Anticipo.objects.filter(organizacion=casa, cuenta__organizacion=casa,
                                            entrega__organizacion=casa, fecha__range=(desde, hasta))
        return ["ID", "Fecha", "Estado", "Moneda", "Entregado", "Pendiente"], (
            ajustes.situacion(anticipos, hasta=hasta).order_by("-fecha", "-pk").values_list(
                "pk", "fecha", "estado_actual", "cuenta__moneda", "monto", "pendiente_actual"))
    if ruta == "finanzas:arqueo_detalle":
        a = get_object_or_404(Arqueo, organizacion=casa, pk=pk, cuenta__organizacion=casa)
        return ["Fecha", "Cuenta", "Moneda", "Sistema", "Conteo", "Diferencia"], [
            (a.fecha, a.cuenta.nombre, a.cuenta.moneda, a.saldo_sistema, a.contado, a.contado-a.saldo_sistema)]
    if ruta == "finanzas:anticipo_detalle":
        a = get_object_or_404(Anticipo, organizacion=casa, pk=pk, entrega__organizacion=casa,
                              cuenta__organizacion=casa)
        ctx["anticipo"] = a
        ctx["ajustes"] = AjusteCierre.objects.filter(organizacion=casa, original=a.entrega)
        return ["Fecha", "Vale", "Gasto USD", "Gasto VES"], a.gastos.filter(
            organizacion=casa).order_by("pk").values_list("fecha", "numero_vale", "monto_usd", "monto_ves")
    if ruta == "organizaciones:ejercicio_lista":
        return ["Ejercicio", "Inicio", "Fin", "Activo", "Cerrado"], Ejercicio.objects.filter(
            organizacion=casa).values_list("nombre", "fecha_inicio", "fecha_fin", "activo", "cerrado")
    if ruta == "presupuestos:lista":
        ctx["detalle"] = "presupuestos:detalle"
        return ["ID", "Ejercicio", "Caja", "Moneda", "Estado"], Presupuesto.objects.filter(
            organizacion=casa).order_by("-pk").values_list("pk", "ejercicio__nombre", "caja__nombre", "moneda", "estado")
    if ruta in ("presupuestos:detalle", "reportes:presupuesto"):
        p = get_object_or_404(Presupuesto, organizacion=casa, pk=pk, ejercicio__organizacion=casa)
        mes = min(max(hasta, p.ejercicio.fecha_inicio), p.ejercicio.fecha_fin)
        return _informe(informes.presupuesto_vs_real(p, mes))
    if ruta == "reportes:inicio":
        return _informe(informes.estado_ingresos_egresos(*periodo_local))
    if ruta == "reportes:analisis":
        return _informe(informes.comparativo_periodos(*periodo_local))
    if ruta == "organizaciones:configuracion":
        return ["Casa", "Subdominio", "Dirección", "Moneda", "Consulta personal local"], [
            (casa.nombre, casa.slug, casa.direccion, casa.moneda_base, casa.director_ve_cuentas_personales)]
    if ruta == "organizaciones:bitacora_lista":
        return ["Fecha", "Acción", "Modelo", "ID"], RegistroAuditoria.objects.filter(
            organizacion=casa).order_by("-pk").values_list("fecha", "accion", "modelo", "objeto_id")
    raise Http404


@require_safe
def consultar(request, ruta, kwargs):
    casa = request.organizacion
    if ruta not in RUTAS or casa != request.casa_host or request.membresia is not None:
        raise Http404
    AccesoTecnico.objects.create(actor_id=request.user.pk, casa_id=casa.pk, region_id=casa.region_id,
                                  accion=f"Inspección {request.method} {ruta}")
    q = request.GET
    pk = kwargs.get("pk")
    if (set(q) - {"desde", "hasta", "moneda", "pagina"} or any(len(q.getlist(k)) != 1 for k in q)
            or (pk is not None and not 0 < pk < 2**63)):
        raise Http404
    try:
        desde, hasta, moneda = periodo(q)
        ctx = dict(casa=casa, titulo=RUTAS[ruta], menu=MENU, desde=desde, hasta=hasta, moneda=moneda)
        columnas, filas = _datos(casa, ruta, pk, ctx)
    except (ValueError, OverflowError):
        raise Http404
    params = q.copy()
    params.pop("pagina", None)
    ctx.update(columnas=columnas, pagina=Paginator(filas, 50).get_page(q.get("pagina")),
               consulta=params.urlencode())
    return render(request, "core/inspeccion.html", ctx)
