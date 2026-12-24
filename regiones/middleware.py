"""Separación por origen. El host selecciona contexto, nunca concede permisos."""
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect

from organizaciones.models import Organizacion
from organizaciones.services import RESERVADOS
from .models import AccesoRegional, AccesoTecnico

DOMINIO = "arcadeo.app"
ADMIN = "admin." + DOMINIO


class DominioMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host().split(":")[0].lower().rstrip(".")
        request.origen = host
        path = request.path_info
        u = request.user
        central = host in (DOMINIO, ADMIN)
        if path.startswith(("/cuentas/password_reset", "/cuentas/reset/")):
            raise Http404
        if host.endswith("." + DOMINIO) and not central:
            slug = host.removesuffix("." + DOMINIO)
            if "." in slug or slug in RESERVADOS:
                raise Http404
            casa = getattr(request, "casa_host", None) or get_object_or_404(Organizacion, slug=slug)
            if casa.slug != slug:
                raise PermissionDenied
            if not casa.esta_vigente:
                raise PermissionDenied
            request.casa_host = casa
            if path.startswith(("/admin/", "/plataforma/", "/regional/", "/cuentas/ir/")):
                raise Http404
            if path in ("/", "/cuentas/login/") and not u.is_authenticated:
                return redirect("entrada_organizacion", slug=slug)
            if path == "/cuentas/login/":
                return redirect("inicio")
            if u.is_authenticated and not getattr(request, "inspeccion_administrativa", False):
                if u.organizacion_cuenta_id != casa.pk or request.session.get("organizacion_id", casa.pk) != casa.pk:
                    raise PermissionDenied
                request.session["organizacion_id"] = casa.pk
        if central:
            comunes = ("/cuentas/mfa/", "/cuentas/login/", "/cuentas/logout/", "/cuentas/password_change/",
                       "/static/", "/salud/", "/favicon.ico", "/regional/")
            if host == ADMIN:
                comunes += ("/admin/", "/plataforma/", "/cambio/")
            if path != "/" and not path.startswith(comunes):
                raise Http404
            if u.is_authenticated:
                if u.organizacion_cuenta_id or u.is_superuser != (host == ADMIN):
                    raise PermissionDenied
                if host == DOMINIO and not AccesoRegional.objects.filter(
                        usuario=u, activo=True, region__activa=True).exists():
                    raise PermissionDenied
                if u.debe_cambiar_clave and not path.startswith(("/cuentas/mfa/", "/cuentas/password_change/", "/cuentas/logout/")):
                    return redirect("password_change")
            if path == "/":
                from django.conf import settings
                if settings.MANTENIMIENTO == "cerrado" and host == ADMIN:
                    return redirect("inspeccion_panel")
                return redirect("/regional/" if u.is_authenticated else "/cuentas/login/")
        elif path.startswith("/regional/"):
            raise Http404
        elif u.is_authenticated and AccesoRegional.objects.filter(usuario=u).exists():
            raise PermissionDenied
        if u.is_authenticated and u.debe_cambiar_clave and path.startswith(("/admin/", "/plataforma/", "/cambio/")):
            raise PermissionDenied
        response = self.get_response(request)
        match = getattr(request, "resolver_match", None)
        if u.is_authenticated and match and response.status_code in (403, 404):
            personal = (match.view_name in ("personal:cuenta_de_miembro", "personal:reporte_cuentas")
                        or match.kwargs.get("seccion") == "personales")
            if personal:
                response["Cache-Control"] = "private, no-store"
                AccesoTecnico.objects.create(actor_id=u.pk, accion="Consulta personal denegada",
                    detalle={"origen": "central" if central else "local", "estado": response.status_code},
                    casa_id=getattr(getattr(request, "organizacion", None), "pk", None))
        if u.is_authenticated and u.is_superuser and path.startswith(("/admin/", "/plataforma/", "/regional/")):
            response["Cache-Control"] = "private, no-store"
            if response.status_code < 400 and not getattr(request, "consulta_registrada", False):
                match = request.resolver_match
                nombre = (match.url_name or match.func.__name__) if match else "panel"
                params = match.kwargs if match else {}
                recurso = params.get("seccion") or params.get("formato") or params.get("recurso") or ""
                AccesoTecnico.objects.create(
                    actor_id=u.pk, accion=f"{request.method} {nombre} {recurso}".strip()[:80],
                    casa_id=params.get("casa_id"),
                )
        return response

    def process_view(self, request, view, args, kwargs):
        casa = getattr(request, "casa_host", None)
        if casa and ("slug" in kwargs and kwargs["slug"] != casa.slug):
            raise Http404
        if casa and request.user.is_authenticated and request.organizacion != casa:
            raise PermissionDenied
