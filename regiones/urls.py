from django.urls import path
from . import panel, views
from .analisis import analisis

urlpatterns = [
    path("", panel.inicio),
    path("analisis/", analisis),
    path("analisis/<str:formato>/", analisis),
    path("casas/<int:casa_id>/informe/<str:formato>/", views.informe),
    path("casas/<int:casa_id>/<str:seccion>/", panel.observar),
    path("<int:region_id>/<str:recurso>/", views.gestionar),
    path("<int:region_id>/<str:recurso>/<int:pk>/", views.gestionar),
]
