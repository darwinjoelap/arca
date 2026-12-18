from django.urls import path
from . import panel, views
from .analisis import analisis
from .administracion import consola
from .monitor import monitor
from .miembros import miembros

from .identidad import identidad

urlpatterns = [
    path("identidad/<int:region_id>/", identidad),
    path("miembros/<int:region_id>/", miembros),
    path("monitor/", monitor),
    path("administracion/<int:region_id>/", consola),
    path("administracion/<int:region_id>/<int:casa_id>/", consola),
    path("", panel.inicio),
    path("analisis/", analisis),
    path("analisis/<str:formato>/", analisis),
    path("casas/<int:casa_id>/informe/<str:formato>/", views.informe),
    path("casas/<int:casa_id>/<str:seccion>/", panel.observar),
    path("<int:region_id>/<str:recurso>/", views.gestionar),
    path("<int:region_id>/<str:recurso>/<int:pk>/", views.gestionar),
]
