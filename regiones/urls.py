from django.urls import path
from . import views

urlpatterns = [
    path("", views.inicio),
    path("casas/<int:casa_id>/informe/<str:formato>/", views.informe),
    path("casas/<int:casa_id>/<str:seccion>/", views.observar),
    path("<int:region_id>/<str:recurso>/", views.gestionar),
    path("<int:region_id>/<str:recurso>/<int:pk>/", views.gestionar),
]
