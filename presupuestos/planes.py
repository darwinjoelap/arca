"""Planificación. Solo una aprobación sustituye la proyección operativa."""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from organizaciones.models import Membresia, Organizacion
from regiones.equipo import autenticar
from regiones.models import AccesoRegional, Region, VinculoConcepto, PartidaRegional
from regiones.services import permisos
from .models import PartidaPresupuestaria, Plantilla, Presupuesto, VersionPlan
from .services import conceptos_de_la_caja, meses_del_ejercicio


def exigir(condicion, mensaje):
    if not condicion:
        raise ValidationError(mensaje)


def numero(texto):
    try:
        valor = str(texto or "0").strip().replace(",", ".")
        exigir(len(valor) <= 32 and valor.replace(".", "", 1).isdecimal(), "Use un importe sin separador de miles.")
        n = Decimal(valor)
        if n.is_finite() and 0 <= n < 10**14 and n.as_tuple().exponent >= -4:
            return format(n, ".4f")
    except InvalidOperation:
        pass
    raise ValidationError("Importe inválido. Use hasta cuatro decimales y sin separador de miles.")


def registrar(obj, actor, accion, motivo, datos):
    anterior = obj.historial.first()
    previo = anterior.datos if anterior else {}
    cambios = {k: [previo.get(k), datos.get(k)] for k in previo.keys() | datos.keys()
               if previo.get(k) != datos.get(k)}
    obj.revision += 1
    obj.save()
    origen = {"presupuesto": obj} if isinstance(obj, Presupuesto) else {"plantilla": obj}
    VersionPlan.objects.create(**origen, numero=obj.revision, actor=actor, accion=accion,
                               motivo=motivo, datos=datos, cambios=cambios)


def asignar(p):
    if not p.organizacion.region_id:
        return
    Region.objects.select_for_update().get(pk=p.organizacion.region_id)
    opciones = Plantilla.objects.filter(region_id=p.organizacion.region_id, publicada__isnull=False,
        desde=p.ejercicio.fecha_inicio, hasta=p.ejercicio.fecha_fin, moneda=p.moneda)
    # Solo la última publicación de cada serie asigna nuevos presupuestos.
    vistas = set()
    for t in opciones.prefetch_related("casas").order_by("-publicada", "-pk"):
        if t.serie not in vistas and (t.todas or any(c.pk == p.organizacion_id for c in t.casas.all())):
            p.plantilla = t
            break
        vistas.add(t.serie)
    p.etapa = "borrador"
    p.save(update_fields=["etapa", "plantilla"])


def destino(p):
    return Q(todas=True) | Q(casas=p.organizacion_id)


def meses(p):
    return [m.strftime("%Y-%m") for m in meses_del_ejercicio(p.ejercicio)]


def vigente(p):
    return {str(a.concepto_id): dict(nombre=a.concepto.nombre, tipo=a.concepto.tipo,
            modo=a.modalidad, monto=str(a.monto_mensual), meses=a.calendario, nota=a.nota,
            solicitud=a.requiere_solicitud, partida=a.clasificacion_id)
            for a in p.partidas.select_related("concepto")}


def estructura(p):
    conceptos = list(conceptos_de_la_caja(p).filter(activo=True).order_by("tipo", "nombre"))
    vinculos = {}
    for v in VinculoConcepto.objects.filter(concepto__in=conceptos, desde__lte=p.ejercicio.fecha_fin,
            partida__region_id=p.organizacion.region_id).select_related("partida").order_by("desde", "pk"):
        vinculos[v.concepto_id] = v.partida
    catalogo = {r.pk: r for r in PartidaRegional.objects.filter(region_id=p.organizacion.region_id,
                 activa=True).filter(destino(p)).distinct()}
    lineas = p.plantilla.lineas if p.plantilla_id else []
    reglas = {a["id"]: a for a in lineas}
    padres = {a["padre"] for a in lineas if a["padre"]}
    filas = {}
    for c in conceptos:
        r = vinculos.get(c.pk)
        if r and r.pk in catalogo and r.tipo == c.tipo and r.pk not in padres:
            filas[str(c.pk)] = (c, r, reglas.get(r.pk, {}))
    return filas, lineas


def leer(p, datos, filas):
    plan = {}
    for k, (c, partida, _) in filas.items():
        if not datos.get("usar_"+k):
            continue
        modo = datos.get("modo_"+k)
        exigir(modo in ("fijo", "variable", "extraordinario"), "Seleccione la modalidad.")
        monto = numero(datos.get("monto_"+k)) if modo == "fijo" else "0"
        valores = {}
        if modo != "fijo":
            valores = {m: numero(datos.get(f"mes_{k}_{m}")) for m in meses(p)}
            if modo == "extraordinario":
                exigir(sum(Decimal(v) > 0 for v in valores.values()) == 1,
                       "Indique un único mes con importe para el extraordinario.")
        plan[k] = dict(nombre=c.nombre, tipo=c.tipo, modo=modo, monto=monto, meses=valores,
                       nota=datos.get("nota_"+k, "").strip()[:200], solicitud=bool(datos.get("sol_"+k)),
                       partida=partida.pk)
    exigir(all(str(filas[k][0].padre_id) not in plan for k in plan),
           "No sume un concepto principal junto con sus hijos.")
    return plan


def validar(plan, filas, reglas):
    exigir(plan, "Agregue al menos una partida con clasificación regional.")
    for k, linea in plan.items():
        exigir(k in filas and filas[k][1].pk == linea["partida"] and filas[k][0].tipo == linea["tipo"],
               "Cambió una clasificación. Revise la propuesta con la casa.")
        exigir(str(filas[k][0].padre_id) not in plan, "No sume un concepto principal junto con sus hijos.")
    for r in reglas:
        if r["obligatoria"]:
            opciones = {a["id"] for a in reglas if a["padre"] == r["id"]} or {r["id"]}
            exigir(any(x["partida"] in opciones for x in plan.values()), "Falta la partida " + r["nombre"])


def aplicar(p, plan, actor):
    partidas = {str(a.concepto_id): a for a in p.partidas.select_for_update()}
    for k, linea in plan.items():
        a = partidas.pop(k, None) or PartidaPresupuestaria(
            presupuesto=p, organizacion=p.organizacion, concepto_id=int(k))
        a.calendario, a.modalidad = linea["meses"], linea["modo"]
        a.monto_mensual, a.nota = Decimal(linea["monto"]), linea["nota"]
        a.requiere_solicitud, a.clasificacion_id = linea["solicitud"], linea["partida"]
        a.save()
    for a in partidas.values():
        a.delete()
    p.estado = p.etapa = "aprobado"
    p.aprobado_por = actor
    p.fecha_aprobacion = timezone.now()


def autorizar(request, region, permiso):
    if request.user.is_superuser:
        raise PermissionDenied
    acceso = AccesoRegional.objects.select_for_update().filter(
        region=region, usuario=request.user, activo=True).first()
    if acceso and acceso.tipo_id:
        from regiones.models import TipoRegional
        TipoRegional.objects.select_for_update().get(pk=acceso.tipo_id, region=region)
    if not acceso or not {"presupuestos", permiso} <= permisos(request.user, region.pk):
        raise PermissionDenied


@transaction.atomic
def transicion(request, pk, region=None):
    datos = request.POST
    accion = datos.get("accion")
    motivo = datos.get("motivo", "").strip()
    exigir(motivo, "Indique motivo, justificación u observaciones.")
    if region:
        # Mismo orden de bloqueo que al publicar y completar entregas.
        Region.objects.select_for_update().get(pk=region.pk, activa=True)
    alcance = {"organizacion__region": region} if region else {"organizacion": request.organizacion}
    p = Presupuesto.objects.select_related("ejercicio", "organizacion").select_for_update(
        of=("self", "ejercicio", "organizacion")).get(pk=pk, **alcance)
    exigir(p.organizacion.esta_vigente and p.organizacion.region_id and not p.ejercicio.cerrado,
           "Casa o ejercicio no disponible.")
    exigir(not p.plantilla_id or p.plantilla.region_id == p.organizacion.region_id, "Revise la región.")
    exigir(str(p.revision) == datos.get("revision"), "La versión cambió. Recargue la página.")
    estado = p.flujo
    if region:
        permiso = "modificar_plan" if p.estado == "aprobado" else "aprobar_plan"
        autorizar(request, region, permiso if accion == "aprobar" else "revisar_plan")
        if accion not in ("revisar", "corregir", "devolver", "aprobar"):
            raise PermissionDenied
    else:
        m = Membresia.objects.select_for_update().get(pk=request.membresia.pk, organizacion=p.organizacion)
        if (not m.activa or m.user_id != request.user.pk or not m.puede_administrar
                or accion not in ("guardar", "enviar", "modificar") or (accion == "enviar" and not m.es_dueno)):
            raise PermissionDenied
    origenes = {"guardar": ("borrador", "devuelto"), "enviar": ("borrador", "devuelto"),
                "revisar": ("enviado",), "corregir": ("revision",),
                "devolver": ("enviado", "revision"), "aprobar": ("revision",), "modificar": ("aprobado",)}
    exigir(estado in origenes[accion], "Transición no permitida.")
    filas, reglas = estructura(p)
    if not p.revision and p.partidas.exists():
        p.propuesta = vigente(p)
        registrar(p, request.user, "base", "Presupuesto preexistente", p.propuesta)
    if accion == "modificar":
        p.propuesta = vigente(p)
        p.etapa = "borrador"
    elif accion in ("guardar", "corregir"):
        exigir(set(p.propuesta) <= filas.keys(), "Revise las asociaciones de los conceptos anteriores antes de editar.")
        propuesta = leer(p, datos, filas)
        if accion == "corregir":
            validar(propuesta, filas, reglas)
        p.propuesta = propuesta
        p.etapa = "borrador" if accion == "guardar" else "revision"
    elif accion == "aprobar":
        actor = autenticar(request)
        validar(p.propuesta, filas, reglas)
        aplicar(p, p.propuesta, actor)
    else:
        if accion == "enviar":
            exigir(not p.historial.filter(numero=p.revision, accion="distribuir").exists(),
                   "Revise los importes y guarde la propuesta antes de enviarla.")
            validar(p.propuesta, filas, reglas)
        p.etapa = {"enviar": "enviado", "revisar": "revision", "devolver": "devuelto"}[accion]
    registrar(p, request.user, accion, motivo, p.propuesta)
    return p


@transaction.atomic
def guardar_plantilla(request, region, pk):
    region = Region.objects.select_for_update().get(pk=region.pk, activa=True)
    autorizar(request, region, "plantillas")
    d = request.POST
    accion = d.get("accion")
    origen = Plantilla.objects.select_for_update().get(pk=pk, region=region) if pk else None
    exigir(d.get("revision") == str(origen.revision if origen else 0), "Recargue la plantilla.")
    exigir(accion in ("guardar", "publicar", "duplicar", "version"), "Acción desconocida.")
    motivo = d.get("motivo", "").strip()
    exigir(motivo, "Indique el motivo.")
    if accion in ("duplicar", "version"):
        exigir(origen and origen.publicada, "Seleccione una plantilla publicada.")
        t = Plantilla(region=region, nombre=origen.nombre, desde=origen.desde, hasta=origen.hasta,
                      moneda=origen.moneda, lineas=origen.lineas, todas=origen.todas)
        if accion == "version":
            t.serie = origen.serie
            t.version = Plantilla.objects.filter(serie=t.serie).latest("version").version + 1
        casas = list(origen.casas.filter(region=region))
    else:
        from django.utils.dateparse import parse_date
        t = origen or Plantilla(region=region)
        exigir(not t.publicada, "Duplique la plantilla o cree otra versión.")
        t.nombre = d.get("nombre", "").strip()
        t.moneda = d.get("moneda")
        try:
            t.desde, t.hasta = (parse_date(d.get(k, "")) for k in ("desde", "hasta"))
        except ValueError:
            raise ValidationError("Fechas inválidas.")
        exigir(t.desde and t.hasta and t.desde <= t.hasta, "Revise las fechas del ejercicio.")
        t.todas = bool(d.get("todas"))
        ids = set(d.getlist("casas"))
        casas = [] if t.todas else [o for o in region_casas(region) if str(o.pk) in ids]
        exigir(t.todas or (casas and len(casas) == len(ids)), "Seleccione casas de esta región.")
        if t.version > 1:
            anterior = Plantilla.objects.filter(serie=t.serie, publicada__isnull=False).latest("version")
            exigir((t.desde, t.hasta, t.moneda) == (anterior.desde, anterior.hasta, anterior.moneda),
                   "Para otro ejercicio o moneda, duplique la plantilla.")
        lineas = {}
        for r in PartidaRegional.objects.filter(region=region, activa=True):
            k = str(r.pk)
            if not d.get("usar_"+k):
                continue
            codigo = d.get("codigo_"+k, "").strip().upper()
            orden = d.get("orden_"+k, "0") or "0"
            exigir(codigo and len(codigo) <= 32 and codigo not in lineas and orden.isdecimal()
                   and len(orden) <= 6, "Código repetido o inválido, o posición inválida.")
            exigir(r.todas or (not t.todas and set(o.pk for o in casas) <= set(r.casas.values_list("pk", flat=True))),
                   "La partida no está publicada para todas las casas seleccionadas.")
            ref = d.get("ref_"+k)
            lineas[codigo] = dict(id=r.pk, nombre=r.nombre, tipo=r.tipo, codigo=codigo, orden=int(orden),
                superior=d.get("superior_"+k, "").strip().upper(), descripcion=d.get("desc_"+k, "")[:500],
                obligatoria=bool(d.get("ob_"+k)), referencia=numero(ref) if ref else "")
        exigir(lineas, "Seleccione partidas del catálogo.")
        for a in lineas.values():
            padre = lineas.get(a["superior"])
            exigir(not a["superior"] or (padre and not padre["superior"] and padre["tipo"] == a["tipo"]),
                   "La partida principal debe ser del mismo tipo y no tener superior.")
            a["padre"] = padre["id"] if padre else None
            if padre:
                exigir(not padre["referencia"], "Las partidas con hijos son agrupadores sin importe.")
        if t.version > 1:
            anteriores = Plantilla.objects.filter(serie=t.serie, publicada__isnull=False)
            for previa in anteriores:
                for viejo in previa.lineas:
                    for nuevo in lineas.values():
                        exigir((viejo["id"] == nuevo["id"]) == (viejo["codigo"] == nuevo["codigo"]),
                               "Conserve los códigos de la serie.")
        t.lineas = sorted(lineas.values(), key=lambda x: (x["orden"], x["codigo"]))
        t.full_clean()
        if accion == "publicar":
            autenticar(request)
            otras = Plantilla.objects.filter(region=region, desde=t.desde, hasta=t.hasta,
                        publicada__isnull=False, moneda=t.moneda)
            series = set()
            for otra in otras.order_by("-publicada", "-pk"):
                if otra.serie in series:
                    continue
                series.add(otra.serie)
                if otra.serie == t.serie:
                    exigir(otra.version < t.version, "Ya existe una versión posterior.")
                else:
                    exigir(not (otra.todas or t.todas or otra.casas.filter(pk__in=ids).exists()),
                           "Ya hay una plantilla para esa selección. Cree una versión.")
            t.publicada = timezone.now()
    t.save()
    t.casas.set(casas)
    registrar(t, request.user, accion, motivo, dict(nombre=t.nombre, desde=str(t.desde), hasta=str(t.hasta),
              moneda=t.moneda, lineas=t.lineas, todas=t.todas, casas=[o.pk for o in casas]))
    if accion == "publicar":
        from .entregas import distribuir
        distribuir(t, request.user)
    return t


def region_casas(region):
    return Organizacion.objects.filter(region=region).order_by("nombre")
