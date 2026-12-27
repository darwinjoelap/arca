from decimal import localcontext

from django import template
from django.utils.html import format_html

from cambio.services import formatear

register = template.Library()


@register.filter
def monto(valor, decimales=2):
    """1234.5 -> '1.234,50' (formato es-VE). Vacío si no hay valor."""
    if valor is None or valor == "":
        return ""
    return formatear(valor, int(decimales))


@register.simple_tag
def importe_panel(datos):
    with localcontext() as ctx:
        ctx.prec = 50
        return format_html(
            '<span data-usd="$ {}" data-ves="Bs. {}" data-eur-usd="{}" data-eur-ves="{}"></span>',
            monto(datos["usd"]), monto(datos["ves"]),
            "$ " + monto(datos["eur_usd"]) if "eur_usd" in datos else "",
            "Bs. " + monto(datos["eur_ves"]) if "eur_ves" in datos else "",
        )


@register.filter
def simbolo(moneda):
    return {"USD": "$", "VES": "Bs."}.get(moneda, moneda)
