import types

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import Usuario


def _solo_superusuario(self, request):
    """El panel de Django (/admin/) es el panel de plataforma: solo para el
    superadmin. Los directores administran su organización desde
    /organizacion/configuracion/."""
    return request.user.is_active and request.user.is_superuser


admin.site.has_permission = types.MethodType(_solo_superusuario, admin.site)
admin.site.site_header = "Arca — Plataforma"
admin.site.site_title = "Arca"
admin.site.index_title = "Panel de plataforma"


@admin.register(Usuario)
class UsuarioAdmin(DjangoUserAdmin):
    list_display = ["username", "organizacion_cuenta", "first_name", "is_active", "is_superuser", "debe_cambiar_clave"]
    list_filter = ["organizacion_cuenta", "is_superuser", "is_active"]
    fieldsets = ((None, {"fields": ("username", "password", "is_active", "debe_cambiar_clave")}),)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_superuser=True, organizacion_cuenta=None)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.is_staff = obj.is_superuser = True
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False
