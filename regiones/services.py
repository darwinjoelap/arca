"""Autorización por petición y lecturas sin contexto de membresía local."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404

from finanzas.models import Anticipo, Arqueo, Concepto, Cuenta, CuotaMiembro, Movimiento
from inventario.models import Articulo
from organizaciones.models import Organizacion
from personal.models import MovimientoPersonal
from presupuestos.models import PartidaPresupuestaria, Presupuesto
from reportes.services import estado_ingresos_egresos
from .models import AccesoRegional, PERMISOS, PartidaRegional, VinculoConcepto

LECTURAS = {
    "movimientos": ("movimientos", Movimiento, ("id", "fecha", "tipo", "estado", "monto_usd", "monto_ves")),
    "cuentas": ("finanzas", Cuenta, ("id", "nombre", "moneda", "saldo_inicial")),
    "arqueos": ("finanzas", Arqueo, ("fecha", "cuenta_id", "saldo_sistema", "contado")),
    "presupuestos": ("presupuestos", Presupuesto, ("id", "ejercicio_id", "moneda", "estado")),
    "partidas": ("presupuestos", PartidaPresupuestaria, ("presupuesto_id", "concepto_id", "monto_mensual")),
    "inventario": ("inventario", Articulo, ("id", "nombre", "codigo", "clase")),
    "personales": ("personales", MovimientoPersonal, ("membresia_id", "fecha", "tipo", "monto_usd", "monto_ves")),
    "cuotas": ("anticipos_cuotas", CuotaMiembro, ("membresia_id", "monto", "moneda")),
    "anticipos": ("anticipos_cuotas", Anticipo, ("fecha", "estado", "monto")),
}


def permisos(usuario, region_id):
    if not usuario.is_active or usuario.debe_cambiar_clave or usuario.organizacion_cuenta_id:
        raise PermissionDenied
    if usuario.is_superuser:
        from .models import GESTION_PLAN
        return set(PERMISOS) - {"catalogo", *GESTION_PLAN} | {"exportar_plan"}
    acceso = AccesoRegional.objects.select_related("tipo").filter(
        usuario=usuario, activo=True, region_id=region_id, region__activa=True).first()
    if not acceso or usuario.is_staff:
        raise PermissionDenied
    if acceso.responsable:
        return {*PERMISOS, "delegar"}
    if acceso.tipo.region_id != region_id or not isinstance(acceso.tipo.permisos, list):
        raise PermissionDenied
    lista = acceso.permisos_propios if acceso.permisos_propios is not None else acceso.tipo.permisos
    if not isinstance(lista, list) or not all(isinstance(p, str) for p in lista):
        raise PermissionDenied
    return set(PERMISOS).intersection(lista)


def autorizar(usuario, region_id, *requeridos):
    if not set(requeridos) <= permisos(usuario, region_id):
        raise PermissionDenied


def casa_visible(usuario, casa_id, *requeridos):
    casa = get_object_or_404(Organizacion, pk=casa_id)
    autorizar(usuario, casa.region_id, "observar", *requeridos)
    if not casa.esta_vigente and not usuario.is_superuser and "personales" not in requeridos:
        raise PermissionDenied
    return casa


def comparar(usuario, region_id, ids, desde, hasta, moneda):
    autorizar(usuario, region_id, "comparar", "finanzas", "reportes")
    ids = set(ids)
    casas = Organizacion.objects.filter(Organizacion.q_vigente(), region_id=region_id, pk__in=ids)
    if len(casas) != len(ids) or moneda not in ("USD", "VES") or desde > hasta:
        raise PermissionDenied
    return {c.pk: estado_ingresos_egresos(c, desde, hasta, None, moneda, incluir_ajustes=False)
            for c in casas}


@transaction.atomic
def vincular(membresia, concepto_id, partida_id, desde=None):
    membresia.refresh_from_db()
    casa = membresia.organizacion
    if not membresia.activa or not membresia.es_dueno or not casa.esta_vigente or not casa.region_id or not casa.region.activa:
        raise PermissionDenied
    concepto = get_object_or_404(Concepto.objects.select_for_update(), pk=concepto_id, organizacion=casa)
    partida = get_object_or_404(PartidaRegional.objects.select_for_update(), pk=partida_id, region=casa.region, activa=True)
    datos = {"desde": desde} if desde else {}
    return VinculoConcepto.objects.create(concepto=concepto, partida=partida, **datos)


def clasificar(movimientos, casa=None, *, casas=None, region=None):
    """Una clasificación por fecha, sin joins que multipliquen importes."""
    from django.db.models import OuterRef, Subquery

    if casa is not None:
        movimientos = movimientos.filter(organizacion=casa)
        region_id = casa.region_id
    else:
        region_id = region.pk
        movimientos = movimientos.filter(organizacion__in=casas, organizacion__region_id=region_id)
    eventos = VinculoConcepto.objects.filter(
        concepto_id=OuterRef("concepto_id"), concepto__organizacion_id=OuterRef("organizacion_id"),
        partida__region_id=region_id, desde__lte=OuterRef("fecha"),
    ).order_by("-desde")
    return movimientos.annotate(
        partida_regional=Subquery(eventos.values("partida_id")[:1]))
