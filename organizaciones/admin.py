"""Panel de plataforma (/admin/), solo para el superadmin.

La asignación inicial de región es explícita. Las altas se gestionan en plataforma.
"""

from django.contrib import admin

from core.auditoria import registrar
from core.models import RegistroAuditoria

from .models import Organizacion
from .services import slug_disponible


@admin.register(Organizacion)
class OrganizacionAdmin(admin.ModelAdmin):
    list_display = ["nombre", "director_nombre", "total_miembros", "director_ve_cuentas_personales", "activa", "creada_en"]
    list_editable = ["activa"]
    list_filter = ["activa", "director_ve_cuentas_personales"]
    search_fields = ["nombre", "slug", "rif"]
    readonly_fields = ["creada_en"]

    def get_readonly_fields(self, request, obj=None):
        return ["creada_en", "region"] if obj and obj.region_id else ["creada_en"]

    def has_add_permission(self, request):
        return False

    fieldsets = [
        (None, {"fields": ["nombre", "slug", "activa", "creada_en", "region"]}),
        ("Suscripción (se maneja mejor desde /plataforma/)", {
            "fields": ["plan", "activa_hasta", "limite_usuarios", "notas"],
        }),
        ("Datos (los puede editar el director)", {
            "fields": ["rif", "direccion", "telefono", "email", "moneda_base", "requiere_aprobacion_egresos"],
        }),
    ]

    @admin.display(description="Director")
    def director_nombre(self, obj):
        director = obj.director
        return f"{director.nombre} ({director.usuario_texto})" if director else "— sin director —"

    @admin.display(description="Miembros activos")
    def total_miembros(self, obj):
        return obj.membresias.filter(activa=True).count()

    def get_changeform_initial_data(self, request):
        return {"moneda_base": "USD"}

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else {"slug": ["nombre"]}

    def save_model(self, request, obj, form, change):
        """La privacidad se administra exclusivamente desde la casa."""
        if not obj.slug:
            obj.slug = slug_disponible(obj.nombre)
        super().save_model(request, obj, form, change)

        if not change:
            registrar(request, RegistroAuditoria.Accion.CREAR_ORGANIZACION, modelo="Organizacion",
                      objeto_id=obj.pk, descripcion=obj.nombre, organizacion=obj)

    def has_delete_permission(self, request, obj=None):
        # La baja definitiva solo pasa por la consola con control de conservación.
        return False
