from django.contrib import admin
from django.templatetags.static import static
from django.utils.functional import lazy
from django.urls import include, path
from django.views.generic import RedirectView

from core import views as core_views
from core import pase_inspeccion
from regiones.mfa import mfa
from regiones.monitor import postgres
from regiones.views import asociar, catalogo_local

urlpatterns = [
    path(pase_inspeccion.PANEL[1:], pase_inspeccion.panel, name="inspeccion_panel"),
    path(pase_inspeccion.CANJE[1:], pase_inspeccion.intercambio, name="inspeccion_canje"),
    path("cuentas/mfa/", mfa, name="mfa"),
    path("salud/postgresql/", postgres, name="postgres"),
    path("organizacion/catalogo/", catalogo_local),
    path("regional/", include("regiones.urls")),
    path("organizacion/catalogo/<int:concepto_id>/<int:partida_id>/", asociar),
    path("salud/", core_views.salud, name="salud"),
    # Servido en la raíz (no bajo /static/) para que el scope por defecto
    # del service worker cubra todo el sitio.
    path("sw.js", core_views.service_worker, name="sw_js"),
    # Los navegadores piden /favicon.ico por su cuenta (p. ej. en /admin/).
    path("favicon.ico", RedirectView.as_view(url=lazy(static, str)("img/favicon-32.png"))),
    path("manifest/<slug:slug>.webmanifest", core_views.manifest_organizacion, name="manifest_organizacion"),
    path("admin/", admin.site.urls),
    # Antes del include de auth: esta vista apaga `debe_cambiar_clave`.
    path("cuentas/password_change/", core_views.CambiarClaveView.as_view(), name="password_change"),
    path("cuentas/login/", core_views.EntrarPrincipal.as_view(), name="login"),
    path("cuentas/ir/", core_views.ir_a_organizacion, name="ir_a_organizacion"),
    path("cuentas/", include("django.contrib.auth.urls")),
    path("organizacion/", include("organizaciones.urls")),
    path("plataforma/", include("organizaciones.urls_plataforma")),
    path("cambio/", include("cambio.urls")),
    path("libro/", include("finanzas.urls")),
    path("personal/", include("personal.urls")),
    path("inventario/", include("inventario.urls")),
    path("presupuestos/", include("presupuestos.urls")),
    path("reportes/", include("reportes.urls")),
    path("sync/", include("sync.urls")),
    path("", include("core.urls")),
    path("", core_views.inicio, name="inicio"),
    # Enlace propio de cada organización. Va AL FINAL para no tapar ninguna ruta de Arca
    # (y por eso los primeros segmentos de arriba están en organizaciones.services.RESERVADOS).
    path("<slug:slug>/", core_views.entrada_organizacion, name="entrada_organizacion"),
]
