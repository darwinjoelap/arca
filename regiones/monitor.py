from datetime import timedelta
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection, DatabaseError
from django.db.models import Exists, OuterRef
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from cambio.models import TasaCambio
from finanzas.models import Transferencia, EventoTransferencia
from organizaciones.models import Organizacion
from .models import Respaldo


def conectada():
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except DatabaseError:
        return False


@never_cache
@require_safe
def postgres(request):
    if request.get_host().split(":")[0].lower() != "admin.arcadeo.app":
        raise PermissionDenied
    return HttpResponse(status=204 if conectada() else 503)


def evidencia_valida(copia):
    ahora = timezone.now()
    return bool(copia and copia.restaurado and copia.procedimiento.strip() and
                re.fullmatch("[0-9a-f]{64}", copia.sha256) and
                ahora-timedelta(hours=24) <= copia.fecha <= copia.verificada <= ahora < copia.expira)


def baja_permitida():
    # Solo los ensayos aislados pueden pasar esta barrera.
    if (not getattr(settings, 'ENTORNO_PRUEBAS_AISLADO', False)
            or connection.settings_dict['HOST'] not in ('localhost', '127.0.0.1', '::1') or not getattr(settings, 'ENSAYO_BAJA', False)
            or not connection.settings_dict['NAME'].startswith('test_')):
        return False
    return evidencia_valida(Respaldo.objects.order_by("-fecha").first())


@never_cache
@login_required
@require_safe
def monitor(request):
    if not request.user.is_superuser or request.origen != "admin.arcadeo.app":
        raise PermissionDenied
    eventos = EventoTransferencia.objects.filter(transferencia_id=OuterRef("pk"))
    pendientes = Transferencia.objects.filter(Exists(eventos.filter(tipo="enviada"))).exclude(
        Exists(eventos.filter(tipo__in=["recibida", "devuelta"])))
    rechazadas = pendientes.filter(Exists(eventos.filter(tipo="rechazada"))).count()
    tasa = TasaCambio.objects.filter(organizacion=None, fuente="bcv", cargada_por=None).order_by("-creada_en").first()
    copia = Respaldo.objects.order_by("-fecha").first()
    return render(request, "regiones/monitor.html", dict(recurso="monitor", titulo="Continuidad operativa",
        db=conectada(), tasa=tasa, copia=copia, verificada=evidencia_valida(copia),
        activas=Organizacion.objects.filter(Organizacion.q_vigente()).count(),
        inactivas=Organizacion.objects.exclude(Organizacion.q_vigente()).count(),
        recepcion=pendientes.count()-rechazadas, devolucion=rechazadas, ahora=timezone.localtime()))
