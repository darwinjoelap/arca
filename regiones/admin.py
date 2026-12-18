from django.contrib import admin
from .models import Region


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ["nombre", "activa"]

    def has_delete_permission(self, request, obj=None):
        return False
