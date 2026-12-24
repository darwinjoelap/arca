"""Barrera de corte. Solo reduce el acceso, sin sustituir los permisos de ARCA."""
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.urls import Resolver404, resolve

from organizaciones.models import Membresia, Organizacion
from regiones.middleware import ADMIN, DOMINIO
from .pase_inspeccion import CANJE, PANEL, PASE, casa_de, inspector, titular


LECTURA = ("GET", "HEAD")
PANELES = ("/", "/plataforma/", "/regional/", "/regional/monitor/")
AUTENTICACION = ("/cuentas/mfa/", "/cuentas/logout/", "/cuentas/password_change/")


def _casa(host):
    if settings.MANTENIMIENTO == "piloto" and host.endswith("." + DOMINIO) and host != ADMIN:
        slug = host.removesuffix("." + DOMINIO)
        if slug and "." not in slug and any(item.startswith(slug + ":") for item in settings.PILOTO):
            return slug
    return None


def admitido(host, usuario):
    """Comprobar antes de iniciar sesión y de nuevo en cada petición."""
    if settings.MANTENIMIENTO == "abierto":
        return True
    if settings.MANTENIMIENTO == "cerrado":
        return host == ADMIN and titular(usuario)
    if settings.MANTENIMIENTO not in ("verificacion", "piloto") or not usuario.is_active:
        return False
    if host == ADMIN:
        return (usuario.is_superuser and not usuario.organizacion_cuenta_id
                and str(usuario.pk) in settings.VERIFICADORES)
    slug = _casa(host or "")
    if not slug or usuario.is_superuser or f"{slug}:{usuario.pk}" not in settings.PILOTO:
        return False
    return Membresia.objects.filter(
        Organizacion.q_vigente("organizacion__"), organizacion__slug=slug,
        organizacion_id=usuario.organizacion_cuenta_id, user_id=usuario.pk, activa=True,
    ).exists()


def inspeccion_superadmin(request, host):
    """Autorización de lectura limitada al titular de plataforma y a una casa."""
    if (settings.MANTENIMIENTO != "cerrado" or request.method not in LECTURA
            or not request.is_secure() or host != request.get_host() or PASE not in request.COOKIES):
        return None
    from .inspeccion import RUTAS
    try:
        ruta = resolve(request.path_info)
    except Resolver404:
        return None
    if ruta.view_name not in RUTAS:
        return None
    casa = casa_de(host)
    usuario = inspector(request, casa) if casa else None
    if not usuario:
        return None
    request.user = usuario
    return casa


def _seguridad(request, host):
    if not request.is_secure() or request.get_host() != host or request.method not in ("GET", "POST"):
        return False
    ruta = request.path_info
    if host != ADMIN:
        return ruta == CANJE and host.endswith("." + DOMINIO)
    if ruta == "/cuentas/login/" or (ruta == PANEL and request.method == "GET" and not request.user.is_authenticated):
        return not request.user.is_authenticated
    if ruta not in ("/", PANEL, "/cuentas/mfa/", "/cuentas/logout/") or not titular(request.user):
        return False
    if ruta == "/cuentas/mfa/":
        from regiones.mfa import confirmado
        return not confirmado(request)
    return ruta != "/" or request.method == "GET"


def _permitida(request, host):
    if settings.MANTENIMIENTO == "cerrado":
        return _seguridad(request, host)
    if settings.MANTENIMIENTO not in ("verificacion", "piloto"):
        return False
    ruta = request.path_info
    if not request.user.is_authenticated:
        if request.method not in (*LECTURA, "POST"):
            return False
        if host == ADMIN and settings.VERIFICADORES:
            return ruta == "/cuentas/login/" or (ruta == "/" and request.method in LECTURA)
        slug = _casa(host)
        return slug and (ruta == f"/{slug}/" or (ruta == "/" and request.method in LECTURA))
    if not admitido(host, request.user):
        return False
    if host == ADMIN:
        return ((ruta in PANELES and request.method in LECTURA)
                or (ruta in AUTENTICACION and request.method in (*LECTURA, "POST")))
    return True  # El piloto pasa por dominio, membresía y permisos ordinarios.


def _pausa(request):
    mensaje = "ARCA en mantenimiento. Conserva los pendientes y vuelve a intentarlo más tarde."
    if request.path_info.startswith("/sync/") or "application/json" in request.headers.get("Accept", ""):
        respuesta = JsonResponse({"codigo": "mantenimiento", "detalle": mensaje}, status=503)
    else:
        respuesta = HttpResponse(mensaje, content_type="text/plain; charset=utf-8", status=503)
    respuesta["Retry-After"] = "120"
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


class Mantenimiento:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.MANTENIMIENTO == "abierto":
            return self.get_response(request)
        host = request.get_host().split(":")[0].lower().rstrip(".")
        casa_inspeccion = inspeccion_superadmin(request, host)
        if casa_inspeccion is not None:
            request.inspeccion_administrativa = True
            request.casa_host = casa_inspeccion
            request.organizacion = casa_inspeccion
            request.membresia = None
            respuesta = self.get_response(request)
            respuesta["Cache-Control"] = "private, no-store"
            return respuesta
        # Solo estas dos vistas exactas prescinden de sesión durante la pausa.
        if request.method in LECTURA:
            if request.path_info == "/salud/":
                from .views import salud
                return salud(request)
            if request.path_info == "/salud/postgresql/" and host == ADMIN:
                from regiones.monitor import postgres
                return postgres(request)
        if not _permitida(request, host):
            return _pausa(request)
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if getattr(request, "inspeccion_administrativa", False):
            from .inspeccion import consultar
            return consultar(request, request.resolver_match.view_name, kwargs)
