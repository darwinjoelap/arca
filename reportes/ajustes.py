"""Presentación común de los ajustes documentados, sin sumarlos al resultado ordinario."""
from django.db.models import Sum
from django.db.models.functions import TruncMonth

from finanzas.ajustes import aprobados
from .estructura import Columna, Fila, Reporte, FECHA, MONTO


def periodo(casa, desde, hasta, caja):
    qs = aprobados().filter(organizacion=casa, fecha__range=(desde, hasta))
    return qs.filter(original__caja=caja) if caja else qs


def notas(casa, desde, hasta, caja):
    filas = periodo(casa, desde, hasta, caja).annotate(mes=TruncMonth("fecha")).values(
        "mes", "original__moneda").annotate(neto=Sum("neto")).order_by("mes", "original__moneda")
    return [f"Ajustes de cierre · {f['mes']:%Y-%m} · efecto en caja {f['original__moneda']} {f['neto']:.4f}. "
            "Separados de las operaciones ordinarias. Consulte el informe de ajustes." for f in filas]


def detalle(qs, moneda, casas=None):
    columnas = [
        Columna("Fecha", FECHA), Columna("Ajuste / origen / vale", ancho=1.8), Columna("Operación", ancho=2.3),
        Columna("Destino", ancho=1.5), Columna("Moneda"), Columna("Importe", MONTO),
        Columna("Caja ±", MONTO), Columna(f"Equiv. {moneda}", MONTO), Columna("Tasa", MONTO),
        Columna("Dif. cambio", MONTO), Columna("Divisa dif."),
    ]
    if casas is not None:
        columnas.insert(0, Columna("Casa", ancho=1.4))
    filas = []
    for a in qs.select_related("original__ejercicio", "concepto").order_by("fecha", "pk"):
        m = a.original
        datos = [a.fecha, f"#{a.pk} / #{m.pk} / {m.ejercicio.nombre} · {m.numero_vale}", a.get_clase_display(),
                 a.concepto.nombre if a.concepto_id else "", m.moneda, a.monto, a.neto,
                 a.monto_usd if moneda == "USD" else a.monto_ves, a.tasa_aplicada,
                 a.diferencia_cambio, "VES" if m.moneda == "USD" else "USD"]
        if casas is not None:
            datos.insert(0, casas[a.organizacion_id])
        filas.append(Fila(datos))
    return Reporte("ajustes", "Ajustes de cierre", columnas=columnas, filas=filas, horizontal=True,
        notas=["Importe y caja en moneda original. Caja incluye las correcciones documentadas de saldo.",
               "La diferencia cambiaria es informativa. No se suma al efectivo ni al resultado ordinario."])


def ajustes_cierre(organizacion, desde, hasta, caja, moneda):
    rep = detalle(periodo(organizacion, desde, hasta, caja), moneda)
    rep.subtitulo = f"{desde} a {hasta} · {caja or 'Todas las cajas'} · Equivalente {moneda}"
    return rep
