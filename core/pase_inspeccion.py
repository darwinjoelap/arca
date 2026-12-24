"""Autorización efímera de inspección. Solo almacenes de sesión PostgreSQL.

Las dos capacidades opacas usan espacios de claves distintos de las cookies
Django. Ninguna fila de pase contiene una identidad de login reutilizable.
"""
import re
import secrets
from datetime import timedelta
from types import SimpleNamespace

from cryptography.fernet import InvalidToken
from django.conf import settings
from django.contrib.auth import get_user
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from organizaciones.models import Organizacion
from organizaciones.services import RESERVADOS
from regiones.mfa import confirmado, llave
from regiones.middleware import ADMIN, DOMINIO
from regiones.models import AccesoTecnico, Factor

ORIGEN = "https://" + ADMIN
PANEL = "/regional/inspeccion/"
CANJE = "/cuentas/inspeccion/"
PRUEBA = "__Host-arca-prueba"
PASE = "__Host-arca-inspeccion"
VIDA_CODIGO = 60
VIDA_PASE = 300
VIDA_MFA = 900
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def titular(u):
    return (u.is_authenticated and u.pk == 1 and u.is_superuser and u.is_active
            and u.organizacion_cuenta_id is None and not u.debe_cambiar_clave
            and Factor.objects.filter(usuario_id=u.pk).exists())


def vigente(request):
    marca = request.session.get("mfa_admin_en")
    return (titular(request.user) and confirmado(request) and isinstance(marca, int)
            and 0 <= timezone.now().timestamp() - marca < VIDA_MFA)


def casa_de(host):
    slug = host.removesuffix("." + DOMINIO)
    if (host != f"{slug}.{DOMINIO}" or slug in RESERVADOS or not SLUG.fullmatch(slug)
            or not 3 <= len(slug) <= 40):
        return None
    return Organizacion.objects.filter(Organizacion.q_vigente(), slug=slug).first()


def _clave(uso, secreto):
    return salted_hmac("arca.inspeccion." + uso, secreto, algorithm="sha256").hexdigest()[:40]


@sensitive_variables()
def _guardar(uso, datos, segundos):
    valor = secrets.token_urlsafe(32)
    Session.objects.create(session_key=_clave(uso, valor), session_data=SessionStore().encode(datos),
                           expire_date=timezone.now() + timedelta(seconds=segundos))
    return valor


@sensitive_variables()
def _leer(uso, valor, casa, *, bloquear=False):
    if not TOKEN.fullmatch(valor):
        return None
    filas = Session.objects.select_for_update() if bloquear else Session.objects
    fila = filas.filter(pk=_clave(uso, valor)).first()
    if not fila or fila.expire_date <= timezone.now():
        return None
    datos = fila.get_decoded()
    if (datos.get("uso") != uso or datos.get("casa") != casa.pk or datos.get("slug") != casa.slug
            or datos.get("actor") != 1):
        return None
    return fila, datos


@sensitive_variables()
def _identidad(datos):
    # Nunca se entrega el identificador de sesión central a la casa.
    try:
        origen = llave().decrypt(datos["origen"].encode(), ttl=VIDA_MFA).decode()
    except (InvalidToken, ValueError, KeyError):
        return None
    contexto = SimpleNamespace(session=SessionStore(session_key=origen))
    contexto.user = get_user(contexto)
    if vigente(contexto):
        return contexto.user
    return None


@sensitive_variables()
def inspector(request, casa):
    if not _configuracion_segura() or request.user.is_authenticated:
        return None
    pase = _leer("lectura", request.COOKIES.get(PASE, ""), casa)
    return _identidad(pase[1]) if pase else None


def _configuracion_segura():
    return (bool(settings.MFA_KEYS) and not settings.SESSION_COOKIE_DOMAIN
            and not settings.CSRF_COOKIE_DOMAIN
            and settings.SESSION_ENGINE == "django.contrib.sessions.backends.db")


def _seguro(request):
    return (settings.MANTENIMIENTO == "cerrado" and request.is_secure() and _configuracion_segura()
            and not request.META.get("QUERY_STRING"))


@never_cache
@sensitive_variables()
@require_http_methods(["GET", "POST"])
def panel(request):
    if (_seguro(request) and request.get_host() == ADMIN and request.method == "GET"
            and not request.user.is_authenticated):
        return redirect("login")
    if not _seguro(request) or request.get_host() != ADMIN or not titular(request.user):
        return HttpResponse(status=403)
    if not vigente(request):
        # La marca anterior no autoriza el pase. Exigir otra verificación.
        return render(request, "core/pases.html", {"caducada": True}, status=403)
    if request.method == "GET":
        casas = Organizacion.objects.filter(Organizacion.q_vigente()).order_by("nombre")
        respuesta = render(request, "core/pases.html", {"casas": casas})
        respuesta["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self' "
            "https://*.arcadeo.app; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    else:
        if request.headers.get("Origin") != ORIGEN:
            return HttpResponse(status=403)
        destino = request.POST.get("destino", "")
        casa = casa_de(destino)
        reto = request.POST.get("reto", "")
        if not casa or not re.fullmatch("[a-f0-9]{40}", reto):
            return HttpResponse(status=403)
        datos = {"actor": 1, "casa": casa.pk, "slug": casa.slug, "reto": reto, "uso": "codigo",
                 "origen": llave().encrypt(request.session.session_key.encode()).decode()}
        codigo = _guardar("codigo", datos, VIDA_CODIGO)
        AccesoTecnico.objects.create(actor_id=1, casa_id=casa.pk, accion="Autorización de inspección")
        respuesta = JsonResponse({"codigo": codigo})
    respuesta["Referrer-Policy"] = "same-origin"
    return respuesta


def _cookie(respuesta, nombre, valor, vida):
    respuesta.set_cookie(nombre, valor, max_age=vida, path="/", secure=True, httponly=True, samesite="Strict")


@transaction.atomic
@sensitive_variables()
def _canjear(request, casa):
    prueba = request.COOKIES.get(PRUEBA, "")
    if not TOKEN.fullmatch(prueba):
        return HttpResponse(status=403)
    pase = _leer("codigo", request.POST.get("codigo", ""), casa, bloquear=True)
    if not pase:
        return HttpResponse(status=403)
    fila, datos = pase
    if not constant_time_compare(datos["reto"], _clave("prueba", prueba)) or not _identidad(datos):
        return HttpResponse(status=403)
    fila.delete()
    datos.pop("reto")
    datos["uso"] = "lectura"
    valor = _guardar("lectura", datos, VIDA_PASE)
    respuesta = HttpResponse(status=204)
    _cookie(respuesta, PASE, valor, VIDA_PASE)
    _cookie(respuesta, PRUEBA, "", 0)
    AccesoTecnico.objects.create(actor_id=1, casa_id=casa.pk, accion="Inicio de inspección temporal")
    return respuesta


# El intercambio entre orígenes no utiliza la cookie CSRF de la casa.
# Exige Origin exacto, código emitido bajo CSRF en admin y prueba de este navegador.
@csrf_exempt
@never_cache
@sensitive_post_parameters()
@sensitive_variables()
@require_http_methods(["GET", "POST"])
def intercambio(request):
    if (not _seguro(request) or request.headers.get("Origin") != ORIGEN
            or request.user.is_authenticated):
        return HttpResponse(status=403)
    casa = casa_de(request.get_host())
    if not casa:
        return HttpResponse(status=403)
    if request.method == "GET":
        prueba = secrets.token_urlsafe(32)
        respuesta = JsonResponse({"reto": _clave("prueba", prueba)})
        _cookie(respuesta, PRUEBA, prueba, VIDA_CODIGO)
    else:
        respuesta = _canjear(request, casa)
    respuesta["Access-Control-Allow-Origin"] = ORIGEN
    respuesta["Access-Control-Allow-Credentials"] = "true"
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta
