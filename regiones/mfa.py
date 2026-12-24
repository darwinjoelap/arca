"""Segundo factor para cuentas centrales. Ninguna semilla sale a servicios externos."""
import base64
import hmac
import secrets
import struct
import time
from io import BytesIO
from urllib.parse import quote, urlencode

import qrcode
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from core.models import Usuario
from .models import AccesoRegional, AccesoTecnico, Factor


def privilegiado(u):
    return u.is_authenticated and u.is_active and not u.organizacion_cuenta_id and (
        u.is_superuser or AccesoRegional.objects.filter(usuario=u, activo=True,
                                                        region__activa=True).exists())


def llave():
    return MultiFernet([Fernet(k) for k in settings.MFA_KEYS])


@sensitive_variables()
def codigo(semilla, paso):
    digest = hmac.digest(semilla, struct.pack(">Q", paso), "sha1")
    offset = digest[-1] & 15
    entero = int.from_bytes(digest[offset:offset+4], "big") & 0x7fffffff
    return f"{entero % 1000000:06d}"


@sensitive_variables()
def verificar(factor, valor, semilla):
    paso = int(time.time()) // 30
    for t in (paso, paso-1, paso+1):
        if t > factor.ultimo and hmac.compare_digest(codigo(semilla, t), valor):
            factor.ultimo = t
            return True
    return False


def confirmado(request):
    return request.session.get("segundo_factor") == [request.user.pk, request.user.version_sesion]


class SegundoFactor:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if path in ("/cuentas/mfa/", "/cuentas/logout/", "/salud/") or path.startswith("/static/"):
            return self.get_response(request)
        u = request.user
        if (u.is_authenticated and not u.organizacion_cuenta_id and not confirmado(request)
                and not getattr(request, "inspeccion_administrativa", False)):
            if Factor.objects.filter(usuario=u).exists() or (
                    (settings.MFA_OBLIGATORIO or settings.MANTENIMIENTO != "abierto")
                    and privilegiado(u) and not u.debe_cambiar_clave):
                return redirect("mfa")
        return self.get_response(request)


@sensitive_variables()
def presentar(request, **contexto):
    return render(request, "regiones/mfa.html", dict(recurso="mfa", titulo="Seguridad", **contexto))


@sensitive_variables()
def inscripcion(request, token):
    semilla = base64.b32encode(llave().decrypt(token.encode(), ttl=600)).decode()
    uri = "otpauth://totp/ARCA:" + quote(request.user.username, safe="") + "?" + urlencode(
        {"secret": semilla, "issuer": "ARCA", "digits": 6, "period": 30})
    imagen = BytesIO()
    qrcode.make(uri).save(imagen, format="PNG")
    return presentar(request, qr=base64.b64encode(imagen.getvalue()).decode())


@sensitive_post_parameters()
@sensitive_variables()
@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def mfa(request):
    u = Usuario.objects.select_for_update().get(pk=request.user.pk)
    f = Factor.objects.select_for_update().filter(usuario=u).first()
    if u.organizacion_cuenta_id or not u.is_active or not (f or privilegiado(u)):
        raise PermissionDenied
    if u.debe_cambiar_clave and not f:
        return redirect("password_change")
    if u.password != request.user.password or u.version_sesion != request.user.version_sesion:
        raise PermissionDenied
    if not settings.MFA_KEYS:
        return HttpResponse("Segundo factor sin configurar. Contacte con la administración.", status=503)
    validado = confirmado(request)
    if settings.MANTENIMIENTO == "cerrado" and (
            not f or validado or (request.method == "POST" and request.POST.get("accion") != "verificar")):
        raise PermissionDenied
    if request.method == "GET":
        return presentar(request, reto=bool(f and not validado), activo=bool(f))
    accion = request.POST.get("accion", "")
    valor = request.POST.get("codigo", "").strip()[:64]
    if not valor.isascii():
        valor = ""
    error = "No se pudo verificar. Revise sus datos o espere un nuevo código."
    try:
        if f and not validado:
            if accion != "verificar":
                raise PermissionDenied
            recuperado = False
            if len(valor) == 6:
                valido = verificar(f, valor, llave().decrypt(bytes(f.cifrado)))
            else:
                indice = next((i for i, cod in enumerate(f.reservas)
                               if len(valor) == 24 and check_password(valor, cod)), None)
                valido = indice is not None
                if valido:
                    f.reservas.pop(indice)
                    recuperado = True
            if not valido:
                return presentar(request, reto=True, error=error)
            f.save()
            if recuperado:
                u.version_sesion += 1
                u.save(update_fields=["version_sesion"])
                update_session_auth_hash(request, u)
            request.session.cycle_key()
            request.session["segundo_factor"] = [u.pk, u.version_sesion]
            if (request.is_secure() and request.get_host() == "admin.arcadeo.app"
                    and u.pk == 1 and u.is_superuser):
                request.session["mfa_admin_en"] = int(time.time())
            request.mfa_correcto = True
            AccesoTecnico.objects.create(actor_id=u.pk, accion="MFA recuperación" if recuperado else "MFA validado")
            if settings.MANTENIMIENTO == "cerrado":
                return redirect("inspeccion_panel")
            return redirect("mfa" if recuperado else "/")
        if accion == "iniciar" and u.check_password(request.POST.get("clave_actual", "")):
            token = llave().encrypt(secrets.token_bytes(20)).decode()
            request.session["alta_mfa"] = [u.pk, token]
            request.mfa_correcto = True
            return inscripcion(request, token)
        pendiente = request.session.get("alta_mfa")
        if accion == "activar" and pendiente and pendiente[0] == u.pk:
            secreto = llave().decrypt(pendiente[1].encode(), ttl=600)
            nuevo = Factor(usuario=u, cifrado=llave().encrypt(secreto))
            if verificar(nuevo, valor, secreto):
                reservas = [secrets.token_hex(12) for _ in range(8)]
                nuevo.reservas = [make_password(x) for x in reservas]
                if f:
                    nuevo.pk = f.pk
                nuevo.save()
                u.version_sesion += 1
                u.save(update_fields=["version_sesion"])
                update_session_auth_hash(request, u)
                request.session.pop("alta_mfa", None)
                request.session["segundo_factor"] = [u.pk, u.version_sesion]
                request.mfa_correcto = True
                AccesoTecnico.objects.create(actor_id=u.pk, accion="MFA inscripción o sustitución")
                return presentar(request, reservas=reservas)
    except (InvalidToken, ValueError):
        pass
    return presentar(request, error=error, activo=bool(f))
