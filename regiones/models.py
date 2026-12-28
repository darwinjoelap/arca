from django.utils import timezone
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q

from finanzas.models import Concepto
from .catalogo import sembrar

GESTION_PLAN = ("plantillas", "revisar_plan", "aprobar_plan", "modificar_plan", "exportar_plan")
PERMISOS = (*GESTION_PLAN,
    "finanzas", "movimientos", "presupuestos", "inventario", "personales",
    "anticipos_cuotas", "reportes", "pdf", "excel", "comparar", "estadisticas",
    "alertas", "observar", "catalogo", "editar_casas", "miembros", "transferencias", "tipos_miembro",
)


PERFILES_INICIALES = ("Administrador regional", "Secretario regional", "Observador regional")


class Region(models.Model):
    titulo_responsable = models.CharField("denominación del titular", max_length=80, default="Responsable regional")
    nombre = models.CharField(max_length=100, unique=True)
    activa = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre

    @transaction.atomic
    def save(self, *args, **kwargs):
        nueva = self._state.adding
        suspender = (not nueva and not self.activa and "activa" in (kwargs.get("update_fields") or {"activa"})
                     and Region.objects.select_for_update().filter(pk=self.pk, activa=True).exists())
        super().save(*args, **kwargs)
        if suspender:
            from .equipo import revocar
            revocar(AccesoRegional.objects.filter(region=self, activo=True).values("usuario_id"))
        if nueva:
            sembrar(self, TipoCompartido)
            for nombre in PERFILES_INICIALES:
                TipoRegional.objects.create(region=self, nombre=nombre)


class TipoCompartido(models.Model):
    region = models.ForeignKey(Region, on_delete=models.PROTECT)
    codigo = models.SlugField(max_length=40)
    nombre = models.CharField(max_length=60)
    residente = models.BooleanField(default=False)
    acceso = models.BooleanField(default=False)
    permisos = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["region", "codigo"], name="codigo_miembro_region"),
            models.UniqueConstraint(models.functions.Lower("nombre"), "region", name="nombre_miembro_region"),
        ]

    def __str__(self):
        return self.nombre

    @property
    def permite_pendiente(self):
        """Solo el perfil residencial estándar puede esperar la creación de usuario."""
        return self.codigo == "residente" and self.residente and self.acceso

    def admite_acceso(self, con_usuario):
        return self.acceso == con_usuario or (not con_usuario and self.permite_pendiente)

    @property
    def administrativo(self):
        return self.codigo in ("director", "subdirector", "secretario")


class Cargo(models.Model):
    miembro = models.ForeignKey("organizaciones.Membresia", on_delete=models.CASCADE)
    tipo = models.ForeignKey(TipoCompartido, null=True, on_delete=models.PROTECT)
    desde = models.DateTimeField(auto_now_add=True)
    activo = models.BooleanField()



class TipoRegional(models.Model):
    region = models.ForeignKey(Region, on_delete=models.PROTECT)
    nombre = models.CharField(max_length=80)
    permisos = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["region", "nombre"], name="tipo_por_region")]

    def __str__(self):
        return self.nombre

    def clean(self):
        if not isinstance(self.permisos, list) or any(p not in PERMISOS for p in self.permisos):
            raise ValidationError("Permiso regional desconocido.")


class AccesoRegional(models.Model):
    # None hereda del cargo. Una lista vacía revoca todas las capacidades.
    permisos_propios = models.JSONField(null=True, blank=True, editable=False)
    revision = models.PositiveIntegerField(default=0, editable=False)
    residencia = models.OneToOneField("organizaciones.Membresia", null=True, blank=True,
                                      on_delete=models.PROTECT, editable=False)
    region = models.ForeignKey(Region, on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    responsable = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    tipo = models.ForeignKey(TipoRegional, null=True, blank=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["region", "usuario"], name="acceso_por_region"),
            models.UniqueConstraint(fields=["region"], condition=Q(responsable=True, activo=True),
                                    name="responsable_regional_activo"),
            models.CheckConstraint(condition=Q(responsable=True, tipo=None) | Q(responsable=False, tipo__isnull=False),
                                   name="rol_regional_exclusivo"),
        ]

    def clean(self):
        if self.permisos_propios is not None and (
            self.responsable or not isinstance(self.permisos_propios, list)
            or any(p not in PERMISOS for p in self.permisos_propios)
        ):
            raise ValidationError("Permisos individuales no válidos.")
        if self.residencia_id:
            m = self.residencia
            if (not m.activa or not m.es_residente or m.organizacion.region_id != self.region_id
                    or not m.user_id or not m.tiene_permiso("tiene_cuenta_personal")):
                raise ValidationError("Residencia no válida para la región.")
        if self.usuario_id and (self.usuario.is_superuser or self.usuario.is_staff or self.usuario.organizacion_cuenta_id):
            raise ValidationError("Se requiere una cuenta regional independiente.")
        if self.tipo_id and self.tipo.region_id != self.region_id:
            raise ValidationError("Tipo de otra región.")


class PartidaRegional(models.Model):
    region = models.ForeignKey(Region, on_delete=models.PROTECT)
    nombre = models.CharField(max_length=80)
    descripcion = models.TextField(blank=True)
    tipo = models.CharField(max_length=10, choices=Concepto.Tipo.choices)
    referencia = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    moneda = models.CharField(max_length=3, choices=[("USD", "USD"), ("VES", "VES")])
    todas = models.BooleanField(default=True)
    casas = models.ManyToManyField("organizaciones.Organizacion", blank=True)
    activa = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["region", "tipo", "nombre"], name="partida_comun_unica"),
            models.CheckConstraint(condition=Q(referencia__gte=0) | Q(referencia=None), name="referencia_positiva"),
        ]


class VinculoConcepto(models.Model):
    desde = models.DateField(default=timezone.localdate)
    concepto = models.ForeignKey(Concepto, on_delete=models.PROTECT)
    partida = models.ForeignKey(PartidaRegional, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-desde"]
        constraints = [
            models.UniqueConstraint(fields=["concepto", "desde"], name="vigencia_unica_por_concepto"),
        ]

    def clean(self):
        if self.pk:
            raise ValidationError("El historial es inmutable.")
        otros = VinculoConcepto.objects.filter(concepto=self.concepto)
        anterior = otros.filter(desde__lt=self.desde).first()
        siguiente = otros.filter(desde__gt=self.desde).last()
        if any(v and v.partida_id == self.partida_id for v in (anterior, siguiente)):
            raise ValidationError("La asociación ya cubre este intervalo.")
        casa = self.concepto.organizacion
        p = self.partida
        if (not p.activa or p.region_id != casa.region_id or p.tipo != self.concepto.tipo
                or not (p.todas or p.casas.filter(pk=casa.pk).exists())):
            raise ValidationError("La partida no está disponible para este concepto.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class AccesoTecnico(models.Model):
    @classmethod
    def historial_visible(cls, actor, region):
        if actor.is_superuser:
            return cls.objects.all()
        # El actor es un identificador técnico sin FK. Excluir también los huérfanos.
        regionales = AccesoRegional.objects.filter(
            region=region, usuario__is_superuser=False, usuario__is_staff=False,
            usuario__organizacion_cuenta__isnull=True,
        ).values("usuario_id")
        return cls.objects.filter(region_id=region.pk, actor_id__in=regionales)

    region_id = models.PositiveBigIntegerField(null=True, db_index=True)
    acceso_id = models.PositiveBigIntegerField(null=True, db_index=True)
    detalle = models.JSONField(default=dict, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)
    actor_id = models.PositiveBigIntegerField()
    casa_id = models.PositiveBigIntegerField(null=True)
    accion = models.CharField(max_length=80)


class Intentos(models.Model):
    clave = models.CharField(max_length=64, primary_key=True)
    ventana = models.PositiveBigIntegerField(db_index=True)
    total = models.PositiveIntegerField(default=0)


class Factor(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    cifrado = models.BinaryField()
    ultimo = models.BigIntegerField(default=-1)
    reservas = models.JSONField(default=list)


class Respaldo(models.Model):
    identificador = models.CharField(max_length=120, unique=True)
    fecha = models.DateTimeField()
    expira = models.DateTimeField()
    sha256 = models.CharField(max_length=64)
    verificada = models.DateTimeField()
    restaurado = models.BooleanField(default=False)
    procedimiento = models.CharField(max_length=120)


class TrasladoMiembro(models.Model):
    origen = models.OneToOneField("organizaciones.Membresia", on_delete=models.PROTECT, related_name="traslado_salida")
    destino = models.OneToOneField("organizaciones.Membresia", on_delete=models.PROTECT, related_name="traslado_entrada")
    region = models.ForeignKey(Region, on_delete=models.PROTECT)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado = models.DateTimeField(auto_now_add=True)
    fecha = models.DateField()
    modalidad = models.CharField(max_length=12, choices=[("cerrar", "Cerrar"), ("trasladar", "Trasladar fondos")])
    motivo = models.CharField(max_length=180)
    destino_fondos = models.CharField(max_length=180)
    saldo_usd = models.DecimalField(max_digits=18, decimal_places=4)
    saldo_ves = models.DecimalField(max_digits=18, decimal_places=4)
    salida = models.OneToOneField("personal.MovimientoPersonal", on_delete=models.PROTECT, null=True,
                                  related_name="cierre_traslado")
    entrada = models.OneToOneField("personal.MovimientoPersonal", on_delete=models.PROTECT, null=True,
                                   related_name="apertura_traslado")
