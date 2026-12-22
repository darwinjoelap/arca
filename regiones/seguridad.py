"""Reservar intentos antes de autenticar y devolver la cuota de cada éxito."""
from ipaddress import ip_address, ip_network

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.http import HttpResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import Intentos


def cliente(request):
    remoto = request.META.get("REMOTE_ADDR", "")
    try:
        par = ip_address(remoto)
        if any(par in ip_network(red) for red in settings.PROXIES_CONFIABLES):
            # Solo si el último proxy controlado sobrescribe esta cabecera.
            return str(ip_address(request.META.get("HTTP_X_REAL_IP", "")))
        return str(par)
    except ValueError:
        return remoto


@transaction.atomic
def reservar(ambito, identidad, limite):
    ventana = int(timezone.now().timestamp()) // 600
    clave = salted_hmac("arca.acceso", f"{ambito}:{identidad}", algorithm="sha256").hexdigest()
    fila, _ = Intentos.objects.select_for_update().get_or_create(clave=clave, defaults={"ventana": ventana})
    if fila.ventana != ventana:
        fila.ventana, fila.total = ventana, 0
    if fila.total >= limite:
        return None
    fila.total += 1
    fila.save(update_fields=["ventana", "total"])
    if fila.total == 1:
        Intentos.objects.filter(ventana__lt=ventana-1).delete()
    return clave, ventana


def devolver(reservas):
    for clave, ventana in reservas:
        Intentos.objects.filter(pk=clave, ventana=ventana, total__gt=0).update(total=F("total")-1)


class LimitarAcceso:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        tipo = getattr(request, "control_acceso", None)
        correcto = ((tipo == "login" and getattr(request, "login_correcto", False))
                    or (tipo == "mfa" and getattr(request, "mfa_correcto", False))
                    or (tipo == "confirmar" and getattr(request, "clave_correcta", False)))
        if correcto:
            devolver(request.reservas)
        return respuesta

    def process_view(self, request, view, args, kwargs):
        if request.method != "POST":
            return
        path = request.path_info
        if path in ("/cuentas/login/", "/admin/login/") or (
                request.resolver_match.url_name == "entrada_organizacion"):
            usuario = request.POST.get("username", "").strip().lower()
            identidad = f"casa:{kwargs['slug']}:{usuario}" if kwargs.get("slug") else f"central:{usuario}"
            tipo, limite = "login", 12
        elif path == "/cuentas/mfa/" and request.user.is_authenticated:
            tipo, identidad, limite = "mfa", request.user.pk, 8
        elif ((path.startswith("/regional/") or request.resolver_match.url_name in ("privacidad", "ajustes_cierre"))
              and "clave_actual" in request.POST and request.user.is_authenticated):
            tipo, identidad, limite = "confirmar", request.user.pk, 10
        else:
            return
        reservas = []
        for ambito, dato, n in (("red", cliente(request), 120), (tipo, identidad, limite)):
            reserva = reservar(ambito, dato, n)
            if not reserva:
                devolver(reservas)
                return HttpResponse("Demasiados intentos. Espere diez minutos.", status=429)
            reservas.append(reserva)
        request.control_acceso, request.reservas = tipo, reservas
