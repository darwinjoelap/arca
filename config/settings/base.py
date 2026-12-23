"""Configuración común a todos los entornos.

Todo lo que cambia según el entorno viene de variables de entorno
(ver .env.example). Nada aquí depende del proveedor de hosting.
"""

from pathlib import Path

import environ

# config/settings/base.py -> raíz del proyecto
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()

# En local se lee .env; en Railway no existe el archivo y las variables
# vienen del panel del servicio.
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    environ.Env.read_env(_env_file)

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
MANTENIMIENTO = env("ARCA_MANTENIMIENTO", default="abierto")
VERIFICADORES = env.list("ARCA_VERIFICADORES", default=[])
PILOTO = env.list("ARCA_PILOTO", default=[])

# --- Aplicaciones ---------------------------------------------------------

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "crispy_forms",
    "crispy_bootstrap5",
    "django_htmx",
    "simple_history",
]

# Las apps de dinero (finanzas, presupuestos, personal, inventario, reportes,
# sync) entran en sus fases; ver docs/ESTADO.md.
LOCAL_APPS = [
    "core",
    "organizaciones",
    "regiones",
    "cambio",
    "finanzas",
    "presupuestos",
    "personal",
    "inventario",
    "reportes",
    "sync",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.mantenimiento.Mantenimiento",
    # Después de la autenticación: resuelve request.organizacion y
    # request.membresia, y obliga a cambiar la clave temporal.
    "regiones.middleware.DominioMiddleware",
    "regiones.seguridad.LimitarAcceso",
    "regiones.mfa.SegundoFactor",
    "core.middleware.OrganizacionActivaMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.organizacion",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Base de datos --------------------------------------------------------
# Sin valor por defecto a propósito: no queremos caer en SQLite sin darnos
# cuenta (select_for_update y varias restricciones se comportan distinto).

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = 60
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Autenticación --------------------------------------------------------
# Usuario propio desde la primera migración: cambiarlo después es muy caro.

AUTH_USER_MODEL = "core.Usuario"
AUTHENTICATION_BACKENDS = ["core.backends.UsuarioPorOrganizacionBackend"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "login"

# Por defecto se imprime en consola (no hay SMTP configurado). Para que el
# correo de restablecimiento de clave llegue de verdad en producción hay que
# definir EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend y las
# variables EMAIL_HOST/EMAIL_PORT/EMAIL_HOST_USER/EMAIL_HOST_PASSWORD/EMAIL_USE_TLS.
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-responder@arca.local")

# --- Idioma, zona horaria y formatos -------------------------------------

LANGUAGE_CODE = env("LANGUAGE_CODE", default="es-ve")
TIME_ZONE = env("TIME_ZONE", default="America/Caracas")
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True

# --- Archivos estáticos ---------------------------------------------------
# Arca no guarda archivos subidos (solo datos): no hay MEDIA_ROOT.

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- Formularios ----------------------------------------------------------

CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

# --- Registro de errores ---------------------------------------------------
# Sin esto, una excepción no manejada con DEBUG=False no deja rastro en los
# logs de la plataforma (el handler "console" que trae Django por defecto
# solo imprime si DEBUG=True).

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}
SILENCED_SYSTEM_CHECKS = ["auth.W004"]  # el username es único por organización; lo resuelve core.backends


MFA_KEYS = env.list("ARCA_MFA_KEYS", default=[])
MFA_OBLIGATORIO = env.bool("ARCA_MFA_OBLIGATORIO", default=False)
PROXIES_CONFIABLES = env.list("ARCA_PROXIES_CONFIABLES", default=[])
ENSAYO_BAJA = False
# A-90. Pausa local de emergencia sin desactivar la conservación de cierres.
APROBAR_AJUSTES_CIERRE = True
