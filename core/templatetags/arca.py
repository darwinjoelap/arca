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
def importe_panel(usd, ves, euro):
    """La referencia parte del nominal USD, sin redondear a céntimos antes de multiplicar."""
    referencia = ""
    if euro:
        with localcontext() as ctx:
            ctx.prec = 50
            referencia = "Bs. " + monto(usd * euro.valor)
    return format_html('<span data-usd="$ {}" data-ves="Bs. {}" data-eur="{}"></span>',
                       monto(usd), monto(ves), referencia)


@register.filter
def simbolo(moneda):
    return {"USD": "$", "VES": "Bs."}.get(moneda, moneda)
