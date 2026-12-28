"""Inventario, conservación y baja definitiva. Operar solo sobre la casa bloqueada."""
from datetime import timedelta

from django.core import signing
from django.core.exceptions import ValidationError
from django.db.models import Min, Q
from django.utils import timezone
from django.utils.crypto import salted_hmac

from cambio.models import TasaCambio
from core.models import RegistroAuditoria, Usuario
from finanzas.models import (Anticipo, Arqueo, Caja, Concepto, Cuenta, CuotaMiembro, Movimiento,
                             Transferencia, Traslado)
from inventario.models import Articulo, CategoriaArticulo, MovimientoInventario, Ubicacion
from organizaciones.models import Ejercicio, Membresia, TipoMiembro
from personal.models import ConceptoPersonal, MovimientoPersonal
from presupuestos.models import PartidaPresupuestaria, Presupuesto
from .models import AccesoTecnico, PartidaRegional, VinculoConcepto

# Orden de retirada de dependientes a padres. Nunca seguir relaciones hacia otra casa.
ORDEN = (MovimientoPersonal, ConceptoPersonal, MovimientoInventario, Articulo, CategoriaArticulo,
         Ubicacion, Arqueo, Anticipo, CuotaMiembro, PartidaPresupuestaria, Presupuesto,
         Movimiento, Traslado, Cuenta, Concepto, Caja, Ejercicio, Membresia, TipoMiembro,
         TasaCambio, RegistroAuditoria, Usuario)
NOMBRES = {MovimientoPersonal: "Movimientos personales", Movimiento: "Movimientos financieros",
           Articulo: "Inventario · artículos", Membresia: "Miembros", Usuario: "Usuarios locales",
           Presupuesto: "Presupuestos", RegistroAuditoria: "Bitácora local"}


def vinculadas(casa):
    return Transferencia.objects.filter(Q(origen=casa) | Q(destino=casa))


def en_transito(casa):
    return vinculadas(casa).exclude(eventos__tipo__in=("recibida", "devuelta")).exists()


def aniversario(fecha):
    try:
        return fecha.replace(year=fecha.year + 1)
    except ValueError:
        return fecha.replace(year=fecha.year + 1, day=28)


def evaluar(casa, bloquear=False):
    series = {m: m.objects.filter(organizacion=casa) for m in ORDEN if m != Usuario}
    series[Usuario] = Usuario.objects.filter(organizacion_cuenta=casa)
    if bloquear:
        for qs in series.values():
            list(qs.select_for_update().order_by("pk").values_list("pk", flat=True))
    resumen = [(str(NOMBRES.get(m, m._meta.verbose_name_plural)), qs.count()) for m, qs in series.items()]
    personales = series[MovimientoPersonal].order_by().values("membresia_id").distinct().count()
    enlaces = vinculadas(casa)
    resumen += [("Cuentas con historial personal", personales), ("Transferencias vinculadas", enlaces.count())]
    motivos = []
    if series[Ejercicio].filter(cerrado=True).exists():
        motivos.append("El ejercicio cerrado y sus operaciones deben conservarse.")
    if series[Membresia].filter(accesoregional__isnull=False).exists():
        motivos.append("Residencia regional vinculada. Requiere revisión.")
    fechas = [series[m].aggregate(d=Min("fecha"))["d"] for m in
              (Movimiento, MovimientoPersonal, Traslado, Arqueo, Anticipo)]
    fechas.append(series[CuotaMiembro].aggregate(d=Min("vigente_desde"))["d"])
    fechas.append(enlaces.aggregate(d=Min("eventos__fecha"))["d"])
    inicio = min(filter(None, fechas), default=None)
    hoy = timezone.localdate()
    if inicio and (inicio > hoy or aniversario(inicio) <= hoy):
        motivos.append("Actividad de un año o más, o fecha incierta.")
    for a, b in series[Ejercicio].filter(cerrado=True).values_list("fecha_inicio", "fecha_fin"):
        if b < a or b >= aniversario(a) - timedelta(days=1):
            motivos.append("Ejercicio anual cerrado o fechas inconsistentes.")
            break
    from .models import TrasladoMiembro
    if TrasladoMiembro.objects.filter(Q(origen__organizacion=casa) | Q(destino__organizacion=casa)).exists():
        motivos.append("Hay miembros trasladados entre casas.")
    if en_transito(casa):
        motivos.append("Fondos en tránsito. Resolver la recepción o devolución.")
    if enlaces.exists():
        motivos.append("Hay transferencias con otra casa, incluso si ya se liquidaron.")
    if not casa.activa or casa.vencida:
        motivos.append("Restricción de plataforma o suscripción vencida. Requiere revisión.")
    if series[Movimiento].filter(fecha__gt=hoy).exists() or series[Traslado].filter(fecha__gt=hoy).exists():
        motivos.append("Existen fechas financieras futuras que requieren revisión.")
    if series[Cuenta].exclude(saldo_inicial=0).exists():
        motivos.append("Saldo inicial sin fecha financiera verificable.")
    if series[Presupuesto].filter(revision__gt=0).exists():
        motivos.append("Existe historial de planificación presupuestaria.")
    if series[Presupuesto].exclude(estado="borrador").exists():
        motivos.append("Presupuesto aprobado sujeto a conservación.")
    if series[Membresia].filter(tipo__tiene_cuenta_personal=True).exists():
        motivos.append("Miembros con cuenta personal. Revise su cierre antes de continuar.")
    if personales or series[Anticipo].filter(estado="pendiente").exists():
        motivos.append("Historia personal o anticipos pendientes de revisión.")
    if VinculoConcepto.objects.filter(concepto__organizacion=casa).exists() or PartidaRegional.objects.filter(casas=casa).exists():
        motivos.append("Existen asociaciones de catálogo regional.")
    if series[Usuario].filter(Q(is_staff=True) | Q(is_superuser=True)).exists():
        motivos.append("Existen cuentas privilegiadas vinculadas.")
    # Los vínculos externos con SET_NULL o CASCADE tampoco deben modificarse.
    for modelo, qs in series.items():
        if not qs.exists():
            continue
        for rel in modelo._meta.related_objects:
            otro = rel.related_model
            if rel.many_to_many or otro not in series:
                continue
            dependientes = otro.objects.filter(**{rel.field.name + "__in": qs})
            if dependientes.exclude(pk__in=series[otro]).exists():
                motivos.append("Dependencias externas o de plataforma. Revisar antes de continuar.")
                break
    if Anticipo.objects.exclude(organizacion=casa).filter(gastos__organizacion=casa).exists():
        motivos.append("Gastos asociados a otra casa.")
    return resumen, inicio, motivos, series


def huella(casa, actor, resumen, inicio):
    return [casa.pk, casa.nombre, casa.region_id, actor.pk, str(inicio), [list(f) for f in resumen]]


def eliminar(casa, actor, datos):
    """Requiere transacción, autorización, bloqueo y reautenticación en la vista."""
    from .monitor import baja_permitida
    from .models import Respaldo
    evidencia = Respaldo.objects.select_for_update().order_by("-fecha").first()
    if not baja_permitida() or not evidencia or datos.get("respaldo") != evidencia.identificador:
        raise ValidationError("Baja deshabilitada. Falta autorización de ensayo y restauración verificada.")
    resumen, inicio, motivos, series = evaluar(casa, bloquear=True)
    try:
        anterior = signing.loads(datos.get("revision", ""), salt="arca.baja", max_age=600)
    except signing.BadSignature:
        anterior = None
    if motivos or anterior != huella(casa, actor, resumen, inicio):
        raise ValidationError("La revisión caducó, cambió el inventario o existe un bloqueo.")
    if datos.get("nombre") != casa.nombre or datos.get("acepto") != "si" or not datos.get("respaldo", "").strip():
        raise ValidationError("Confirme el nombre exacto, las consecuencias y el respaldo verificado.")
    pk = casa.pk
    for modelo in ORDEN:
        qs = series[modelo]
        if modelo == Concepto:
            qs.filter(padre__isnull=False).delete()
        qs.delete()
    casa.delete()
    referencia = salted_hmac("arca.copia", datos["respaldo"].strip(), algorithm="sha256").hexdigest()[:24]
    AccesoTecnico.objects.create(actor_id=actor.pk, casa_id=pk, accion=f"Baja definitiva · respaldo {referencia}")
