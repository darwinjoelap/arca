from django.conf import settings
from django.db import models, transaction
from simple_history.models import HistoricalRecords


class ReferenciaEuro(models.Model):
    """Referencia diaria del BCV, sin relaciones con el libro ni conversiones."""

    fecha = models.DateField(unique=True)
    valor = models.DecimalField(max_digits=18, decimal_places=4)
    actualizada_en = models.DateTimeField(auto_now=True)
    history = HistoricalRecords()


class TasaCambio(models.Model):
    """Tasa de cambio Bs./USD de un día y una fuente.

    Es GLOBAL: una sola fila por día y fuente sirve a todas las organizaciones
    (no hereda de ModeloDeOrganizacion). La carga el comando que consulta el
    BCV (`cambio/bcv.py`) o, a mano, el superadmin.

    Regla heredada de Edumia (D-02 revisado): `valor` se puede corregir. Al
    hacerlo, `save()` recalcula las transacciones que usan la tasa y todavía
    no están congeladas; las ya aprobadas o anuladas no se tocan (D-09)."""

    class Fuente(models.TextChoices):
        BCV = "bcv", "BCV"
        PARALELO = "paralelo", "Paralelo"
        MANUAL = "manual", "Manual"

    # Vacío = tasa global (BCV o cargada por la plataforma). Con organización
    # = tasa propia: la cargó su director y solo vale para ella (A-47).
    organizacion = models.ForeignKey(
        "organizaciones.Organizacion", null=True, blank=True, on_delete=models.CASCADE,
        related_name="tasas_propias", verbose_name="organización",
    )
    fecha = models.DateField()
    valor = models.DecimalField(max_digits=18, decimal_places=4, help_text="Bs. por 1 USD.")
    fuente = models.CharField(max_length=10, choices=Fuente.choices)
    cargada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tasas_cargadas",
        null=True, blank=True, help_text="Vacío = la cargó la consulta automática al BCV.",
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = "tasa de cambio"
        verbose_name_plural = "tasas de cambio"
        constraints = [
            models.UniqueConstraint(
                fields=["fecha", "fuente"], condition=models.Q(organizacion__isnull=True),
                name="tasa_unica_por_fecha_y_fuente",
            ),
            models.UniqueConstraint(
                fields=["organizacion", "fecha"], condition=models.Q(organizacion__isnull=False),
                name="tasa_propia_unica_por_dia",
            ),
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="tasa_valor_positivo"),
        ]
        indexes = [
            models.Index(fields=["fuente", "-fecha"]),
        ]
        ordering = ["-fecha", "fuente"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._valor_original = self.valor

    def __str__(self):
        return f"{self.fecha} · {self.origen}: {self.valor}"

    @property
    def origen(self):
        return "Propia" if self.organizacion_id else self.get_fuente_display()

    @property
    def es_propia(self):
        return self.organizacion_id is not None

    def _transacciones_recalculables(self):
        """Conjuntos de transacciones que se recalculan si `valor` cambia:
        solo las que todavía no están congeladas (D-09). Hoy, los movimientos
        del libro que esperan aprobación; la cuenta personal se suma en su fase."""
        from finanzas.models import Movimiento

        from organizaciones.models import Ejercicio

        cierres = Ejercicio.objects.filter(organizacion_id=models.OuterRef("organizacion_id"),
                                          cerrado=True, fecha_fin__gte=models.OuterRef("fecha"))
        return [self.movimientos.select_related("ejercicio").select_for_update(of=("self", "ejercicio")).filter(
            ~models.Exists(cierres), estado=Movimiento.Estado.REGISTRADO, ejercicio__cerrado=False)]

    def tiene_transacciones(self):
        """True si algún movimiento (del libro o personal) quedó con esta tasa."""
        return self.movimientos.exists() or self.movimientos_personales.exists()

    @transaction.atomic
    def save(self, *args, **kwargs):
        valor_cambio = self.pk and self.valor != self._valor_original
        super().save(*args, **kwargs)
        if valor_cambio:
            for conjunto in self._transacciones_recalculables():
                for transaccion in conjunto:
                    transaccion.save()  # dispara calcular_montos() con el nuevo valor
        self._valor_original = self.valor


class MontoBimonedaMixin(models.Model):
    """Abstracto: campos de dinero bimoneda. Toda la aritmética pasa por
    `cambio/services.py`; nada aquí redondea por su cuenta.

    El modelo concreto debe tener una FK `tasa` a TasaCambio."""

    class Moneda(models.TextChoices):
        VES = "VES", "Bolívares"
        USD = "USD", "Dólares"

    monto = models.DecimalField(max_digits=18, decimal_places=4)
    moneda = models.CharField(max_length=3, choices=Moneda.choices)
    tasa_aplicada = models.DecimalField(max_digits=18, decimal_places=4, editable=False)
    monto_ves = models.DecimalField(max_digits=18, decimal_places=4, editable=False)
    monto_usd = models.DecimalField(max_digits=18, decimal_places=4, editable=False)

    class Meta:
        abstract = True

    def calcular_montos(self):
        """Fija `tasa_aplicada` y ambos equivalentes a partir de `self.tasa`.
        Lo llama el `save()` del modelo concreto, salvo que el registro ya
        esté aprobado: lo aprobado no se recalcula (D-09)."""
        from .services import convertir  # import diferido: evita el ciclo models <-> services

        self.tasa_aplicada = self.tasa.valor
        self.monto_ves, self.monto_usd = convertir(self.monto, self.moneda, self.tasa.valor)
