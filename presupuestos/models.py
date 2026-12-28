"""Presupuestos (Fase 4).

Un presupuesto por caja y ejercicio. El plan vigente admite un monto fijo o
un calendario. La propuesta regional se conserva aparte hasta la aprobación.

Lo ejecutado no se guarda: es la suma de los movimientos confirmados de ese
concepto, en la moneda del presupuesto, con el equivalente congelado de cada
movimiento (presupuestos/services.py).
"""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from organizaciones.models import ModeloDeOrganizacion


class Presupuesto(ModeloDeOrganizacion):
    class Estado(models.TextChoices):
        BORRADOR = "borrador", "Borrador"
        APROBADO = "aprobado", "Aprobado"

    class Moneda(models.TextChoices):
        USD = "USD", "Dólares"
        VES = "VES", "Bolívares"

    class Etapa(models.TextChoices):
        BORRADOR = "borrador", "Borrador"
        ENVIADO = "enviado", "Enviado a revisión"
        REVISION = "revision", "En revisión"
        DEVUELTO = "devuelto", "Devuelto"
        APROBADO = "aprobado", "Aprobado"

    plantilla = models.ForeignKey("Plantilla", null=True, blank=True, on_delete=models.PROTECT)
    etapa = models.CharField(max_length=12, choices=Etapa.choices, blank=True, default="")
    revision = models.PositiveIntegerField(default=0)
    propuesta = models.JSONField(default=dict, blank=True)

    @property
    def flujo(self):
        return self.etapa or self.estado

    @property
    def regional(self):
        return bool(self.organizacion.region_id or self.etapa or self.plantilla_id)

    caja = models.ForeignKey("finanzas.Caja", on_delete=models.PROTECT, related_name="presupuestos")
    ejercicio = models.ForeignKey("organizaciones.Ejercicio", on_delete=models.PROTECT, related_name="presupuestos")
    moneda = models.CharField(
        max_length=3, choices=Moneda.choices, default=Moneda.USD,
        help_text="La moneda en la que se planifica. Lo ejecutado se compara en esta misma moneda.",
    )
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    nota = models.TextField(blank=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="presupuestos_aprobados",
    )
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "presupuesto"
        verbose_name_plural = "presupuestos"
        ordering = ["-ejercicio__fecha_inicio", "caja__nombre"]
        constraints = [
            models.UniqueConstraint(fields=["caja", "ejercicio"], name="un_presupuesto_por_caja_y_ejercicio"),
        ]

    def __str__(self):
        return f"Presupuesto {self.caja.nombre} {self.ejercicio.nombre}"

    @property
    def editable(self):
        return self.estado == self.Estado.BORRADOR and self.flujo in ("borrador", "devuelto") and not self.ejercicio.cerrado

    def clean(self):
        errores = {}
        if self.caja_id and self.caja.organizacion_id != self.organizacion_id:
            errores["caja"] = "Esa caja es de otra organización."
        if self.ejercicio_id and self.ejercicio.organizacion_id != self.organizacion_id:
            errores["ejercicio"] = "Ese ejercicio es de otra organización."
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if self.caja.organizacion_id != self.organizacion_id or self.ejercicio.organizacion_id != self.organizacion_id:
            raise ValidationError("El presupuesto mezcla datos de dos organizaciones.")
        super().save(*args, **kwargs)


class PartidaPresupuestaria(ModeloDeOrganizacion):
    presupuesto = models.ForeignKey(Presupuesto, on_delete=models.CASCADE, related_name="partidas")
    concepto = models.ForeignKey("finanzas.Concepto", on_delete=models.PROTECT, related_name="partidas")
    monto_mensual = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    calendario = models.JSONField(default=dict, blank=True)
    modalidad = models.CharField(max_length=15, default="fijo")
    clasificacion = models.ForeignKey("regiones.PartidaRegional", null=True, blank=True, on_delete=models.PROTECT)

    def previsto(self, mes):
        if not self.calendario:
            return self.monto_mensual
        return Decimal(self.calendario.get(mes.strftime("%Y-%m"), "0"))

    requiere_solicitud = models.BooleanField(
        "se pide con antelación", default=False,
        help_text="Partidas que no tienen un monto fijo y se solicitan indicando el monto exacto.",
    )
    nota = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "partida presupuestaria"
        verbose_name_plural = "partidas presupuestarias"
        ordering = ["concepto__tipo", "concepto__nombre"]
        constraints = [
            models.UniqueConstraint(fields=["presupuesto", "concepto"], name="una_partida_por_concepto"),
            models.CheckConstraint(condition=Q(monto_mensual__gte=0), name="partida_monto_no_negativo"),
        ]

    def __str__(self):
        return f"{self.concepto} — {self.monto_mensual}"

    def save(self, *args, **kwargs):
        if self.presupuesto.organizacion_id != self.organizacion_id or self.concepto.organizacion_id != self.organizacion_id:
            raise ValidationError("La partida mezcla datos de dos organizaciones.")
        if self.concepto.caja_id and self.concepto.caja_id != self.presupuesto.caja_id:
            raise ValidationError("Ese concepto pertenece a otra caja.")
        super().save(*args, **kwargs)

class Plantilla(models.Model):
    region = models.ForeignKey("regiones.Region", on_delete=models.PROTECT)
    nombre = models.CharField(max_length=100)
    desde = models.DateField()
    hasta = models.DateField()
    moneda = models.CharField(max_length=3, choices=Presupuesto.Moneda.choices)
    casas = models.ManyToManyField("organizaciones.Organizacion", blank=True)
    todas = models.BooleanField(default=True)
    lineas = models.JSONField(default=list)
    serie = models.UUIDField(default=uuid.uuid4, editable=False)
    version = models.PositiveIntegerField(default=1)
    revision = models.PositiveIntegerField(default=0)
    publicada = models.DateTimeField(null=True, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["serie", "version"], name="version_plantilla_unica")]

    def __str__(self):
        return f"{self.nombre} · v{self.version}"


class VersionPlan(models.Model):
    presupuesto = models.ForeignKey(Presupuesto, on_delete=models.PROTECT, null=True, related_name="historial")
    plantilla = models.ForeignKey(Plantilla, on_delete=models.PROTECT, null=True, related_name="historial")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True)
    accion = models.CharField(max_length=30)
    motivo = models.TextField()
    datos = models.JSONField()
    cambios = models.JSONField()
    numero = models.PositiveIntegerField()

    class Meta:
        ordering = ["-numero"]
        constraints = [
            models.UniqueConstraint(fields=["presupuesto", "numero"], name="version_plan_unica"),
            models.UniqueConstraint(fields=["plantilla", "numero"], name="evento_plantilla_unico"),
            models.CheckConstraint(condition=Q(presupuesto=None, plantilla__isnull=False) |
                                   Q(plantilla=None, presupuesto__isnull=False), name="version_plan_origen"),
        ]


class Entrega(ModeloDeOrganizacion):
    """Destino efectivo de una publicación. No sustituye el presupuesto por caja."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Configuración pendiente"
        CREADA = "creada", "Borrador creado"
        EXISTENTE = "existente", "Presupuesto existente"
        SUPERADA = "superada", "Sustituida por otra versión"

    plantilla = models.ForeignKey(Plantilla, on_delete=models.PROTECT, related_name="entregas")
    presupuesto = models.OneToOneField(Presupuesto, on_delete=models.PROTECT, null=True, related_name="entrega")
    caja = models.ForeignKey("finanzas.Caja", on_delete=models.SET_NULL, null=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    detalle = models.TextField(blank=True)
    eventos = models.JSONField(default=list, editable=False)
    falta_ejercicio = models.BooleanField(default=False)
    falta_asociacion = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["plantilla", "organizacion"], name="una_entrega_por_casa_version"),
            models.CheckConstraint(condition=Q(estado="creada", presupuesto__isnull=False) |
                                   (~Q(estado="creada") & Q(presupuesto=None)), name="entrega_con_borrador"),
        ]
        ordering = ["-plantilla_id", "organizacion_id"]
