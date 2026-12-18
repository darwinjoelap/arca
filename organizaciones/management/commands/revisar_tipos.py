"""Diagnóstico previo sin modificar credenciales, tipos ni asignaciones."""
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Q

from organizaciones.models import Organizacion, TipoMiembro, NOMBRES_PERMISOS
from regiones.models import TipoCompartido


class Command(BaseCommand):
    help = "Informa coincidencias tentativas. Nunca aplica equivalencias."

    def add_arguments(self, parser):
        parser.add_argument("--slug", required=True)
        parser.add_argument("--region", type=int)

    def handle(self, slug, region, **options):
        casa = Organizacion.objects.filter(slug=slug).first()
        if not casa or (region and casa.region_id and region != casa.region_id):
            raise CommandError("Revise la casa y la región.")
        tipos = TipoCompartido.objects.filter(region_id=casa.region_id or region)
        indice = {t.nombre.casefold(): t for t in tipos}
        self.stdout.write(f"Solo lectura · {slug} · región {casa.region_id or region or 'por definir'}")
        self.stdout.write(f"Sin tipo local: {casa.membresias.filter(tipo=None).count()} · verificar cargos estructurales")
        for local in TipoMiembro.objects.filter(organizacion=casa, compartido=None).annotate(
            total=Count("membresias"), usuarios=Count("membresias", filter=Q(membresias__user__isnull=False)),
            mandos=Count("membresias", filter=Q(membresias__es_administrador=True) | Q(membresias__es_dueno=True))
        ):
            posible = indice.get(local.nombre.strip().casefold())
            permisos = {p for p in NOMBRES_PERMISOS if getattr(local, p)}
            diferencias = sorted(permisos ^ set(posible.permisos)) if posible else sorted(permisos)
            self.stdout.write(f"#{local.pk} {local.nombre} · {local.total} membresías · {local.usuarios} usuarios · "
                              f"{local.mandos} directivos · candidato {posible.codigo if posible else 'sin coincidencia'}"
                              f" · permisos a revisar {diferencias} · confirmar identidad, residencia, cargo y acceso")
