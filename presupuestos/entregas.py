"""Distribución transaccional. Las referencias solo llegan a la propuesta."""
from collections import defaultdict

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from finanzas.models import Caja
from organizaciones.models import Ejercicio, Membresia, Organizacion
from regiones.models import Region
from .models import Entrega, Presupuesto
from .planes import estructura, exigir, leer, registrar


def visibles(region_id):
    return Entrega.objects.filter(
        plantilla__region_id=region_id, organizacion__region_id=region_id, plantilla__publicada__isnull=False,
    ).filter(Q(caja=None) | Q(caja__organizacion_id=F("organizacion_id"))).filter(
        Q(presupuesto=None) | Q(presupuesto__organizacion_id=F("organizacion_id"),
                               presupuesto__plantilla_id=F("plantilla_id"))
    ).select_related("plantilla", "organizacion", "presupuesto__ejercicio", "caja")


def precargar(p):
    """Una sola línea por partida. Los demás conceptos quedan para el desglose local."""
    filas, reglas = estructura(p)
    hijos = defaultdict(list)
    por_partida = defaultdict(list)
    for r in reglas:
        if r["padre"]:
            hijos[r["padre"]].append(r)
    for c, partida, regla in filas.values():
        if regla:
            por_partida[partida.pk].append(c)
    # Una principal local y sus hijos nunca deben sumarse a la vez.
    padres = {c.padre_id for c, _, regla in filas.values() if regla}
    elegidos = {}
    faltan = []
    for r in reglas:
        if not r["obligatoria"]:
            continue
        opciones = hijos[r["id"]] or [r]
        if any(h["obligatoria"] for h in hijos[r["id"]]):
            continue
        for hoja in opciones:
            disponibles = [c for c in por_partida[hoja["id"]] if c.pk not in padres]
            if disponibles:
                elegidos[str(min(disponibles, key=lambda c: c.pk).pk)] = hoja
                break
        else:
            faltan.append(f'{r["codigo"]} · {r["nombre"]}')
    if faltan:
        return "Asociar conceptos a " + ", ".join(faltan)
    datos = {}
    for k, r in elegidos.items():
        datos.update({"usar_"+k: "on", "modo_"+k: "fijo", "monto_"+k: r["referencia"] or "0"})
    p.propuesta = leer(p, datos, filas)
    return ""


def anotar(entrega, actor):
    evento = dict(estado=entrega.estado, detalle=entrega.detalle, caja=entrega.caja_id,
                  presupuesto=entrega.presupuesto_id)
    if entrega.eventos and all(entrega.eventos[-1][k] == v for k, v in evento.items()):
        return
    entrega.eventos.append(dict(evento, actor=actor.pk, fecha=timezone.now().isoformat()))
    entrega.responsable = actor
    entrega.save()


def resolver(entrega, actor, caja_id=None):
    """Con región y casa bloqueadas. No se escriben partidas contables."""
    if entrega.estado != Entrega.Estado.PENDIENTE:
        return
    casa, t = entrega.organizacion, entrega.plantilla
    ejercicios = list(Ejercicio.objects.select_for_update().filter(
        organizacion=casa, fecha_inicio=t.desde, fecha_fin=t.hasta).order_by("pk"))
    ejercicio = ejercicios[0] if len(ejercicios) == 1 else None
    cajas = list(Caja.objects.select_for_update().filter(organizacion=casa, activa=True).order_by("pk"))
    opciones = {str(c.pk): c for c in cajas}
    if caja_id:
        exigir(caja_id in opciones, "Seleccione una caja activa de esta casa.")
    seleccion = opciones.get(caja_id or str(entrega.caja_id))
    entrega.caja = seleccion or (cajas[0] if len(cajas) == 1 else None)
    requisitos = []
    entrega.falta_ejercicio = not ejercicio or ejercicio.cerrado
    entrega.falta_asociacion = False
    if not ejercicio:
        requisitos.append("Revisar las fechas del ejercicio" if ejercicios else "Crear el ejercicio coincidente")
    elif ejercicio.cerrado:
        requisitos.append("Ejercicio cerrado. No se puede crear un presupuesto")
    if not cajas:
        requisitos.append("Configurar una caja activa")
    elif not entrega.caja:
        requisitos.append("Elegir la caja de destino")
    if ejercicio and not ejercicio.cerrado and cajas:
        ocupadas = set(Presupuesto.objects.filter(ejercicio=ejercicio, caja__in=cajas)
                       .values_list("caja_id", flat=True))
        if len(ocupadas) == len(cajas):
            requisitos.clear()
            entrega.estado = Entrega.Estado.EXISTENTE
            requisitos.append("Se conservan los presupuestos existentes para el ejercicio.")
        elif entrega.caja_id in ocupadas:
            requisitos.append("Esta caja ya tiene presupuesto. Elija otra caja.")
            entrega.caja = None
        elif entrega.caja:
            p = Presupuesto(organizacion=casa, caja=entrega.caja, ejercicio=ejercicio, moneda=t.moneda,
                            plantilla=t, etapa=Presupuesto.Etapa.BORRADOR)
            falta = precargar(p)
            if falta:
                entrega.falta_asociacion = True
                requisitos.append(falta)
            else:
                p.save()
                registrar(p, actor, "distribuir", f"Entrega de plantilla {t.pk} v{t.version}", p.propuesta)
                entrega.presupuesto = p
                entrega.estado = Entrega.Estado.CREADA
    entrega.detalle = " · ".join(requisitos)
    anotar(entrega, actor)


def distribuir(t, actor):
    """Publicar fija los destinatarios. Una edición posterior solo releva pendientes."""
    anteriores = Entrega.objects.select_for_update(of=("self",)).filter(
        plantilla__serie=t.serie, plantilla__region=t.region, organizacion__region=t.region,
        plantilla__version__lt=t.version, estado=Entrega.Estado.PENDIENTE)
    for anterior in anteriores:
        anterior.estado = Entrega.Estado.SUPERADA
        anterior.detalle = f"Publicada v{t.version}"
        anotar(anterior, actor)
    casas = Organizacion.objects.select_for_update().filter(Organizacion.q_vigente(), region=t.region)
    if not t.todas:
        casas = casas.filter(pk__in=t.casas.values("pk"))
    for casa in casas.order_by("pk"):
        entrega, nueva = Entrega.objects.get_or_create(plantilla=t, organizacion=casa,
                                                       defaults={"responsable": actor})
        if nueva:
            resolver(entrega, actor)


@transaction.atomic
def completar(request, pk):
    region_id = request.organizacion.region_id
    if not region_id or not request.membresia.es_dueno:
        raise PermissionDenied
    region = get_object_or_404(Region.objects.select_for_update(), pk=region_id, activa=True)
    casa = get_object_or_404(Organizacion.objects.select_for_update().filter(Organizacion.q_vigente()),
                            pk=request.organizacion.pk, region=region)
    if not Membresia.objects.select_for_update().filter(pk=request.membresia.pk, user=request.user,
                                                        organizacion=casa, activa=True, es_dueno=True).exists():
        raise PermissionDenied
    entrega = get_object_or_404(visibles(region.pk).select_for_update(of=("self",)), pk=pk, organizacion=casa)
    resolver(entrega, request.user, request.POST.get("caja"))
    return entrega
