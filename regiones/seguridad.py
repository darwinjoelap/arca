"""Cuotas de autenticación compartidas por procesos del mismo despliegue."""
from django.db import transaction
from django.http import HttpResponseForbidden
from django.http import HttpResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import Intentos


def admitir(ambito, identidad, limite):
    ventana = int(timezone.now().timestamp()) // 600
    clave = salted_hmac("arca.acceso", f"{ambito}:{identidad}", algorithm="sha256").hexdigest()
    with transaction.atomic():
        fila, _ = Intentos.objects.select_for_update().get_or_create(clave=clave, defaults={"ventana": ventana})
        if fila.ventana != ventana:
            fila.ventana, fila.total = ventana, 0
        if fila.total >= limite:
            return False
        fila.total += 1
        fila.save(update_fields=["ventana", "total"])
        if fila.total == 1:
            Intentos.objects.filter(ventana__lt=ventana-1).delete()
    return True


class LimitarAcceso:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if request.method != "POST":
            return
        if (request.path.startswith("/regional/administracion/") and
                request.POST.get("accion") in ("relevo", "restablecer", "eliminar", "asignar", "responsable")
                and not request.user.is_authenticated):
            return HttpResponseForbidden()
        if request.path in ("/cuentas/login/", "/admin/login/"):
            usuario = request.POST.get("username", "").strip().lower()
            if not admitir("login", usuario, 12) or not admitir("red", request.META.get("REMOTE_ADDR", ""), 120):
                return HttpResponse("Demasiados intentos. Espere diez minutos.", status=429)
        if request.path.startswith("/regional/administracion/") and request.user.is_authenticated:
            if "clave_actual" in request.POST and not admitir("confirmar", request.user.pk, 10):
                return HttpResponse("Límite de confirmaciones. Espere diez minutos.", status=429)
