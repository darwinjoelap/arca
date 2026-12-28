"""Multi-organización: una sola base de datos y una FK `organizacion` en cada
tabla con datos de una organización (decisión A-01, docs/DECISIONES.md).

Todo modelo que guarde datos de una organización hereda de
`ModeloDeOrganizacion`. El test de aislamiento (organizaciones/tests.py)
recorre esos modelos, así que heredar de aquí es lo que los mete en la prueba.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

# Los permisos que una organización puede encender en un tipo de miembro.
# Es la única lista: formularios, plantillas y `Membresia.tiene_permiso` leen de aquí.
PERMISOS = [
    ("puede_registrar_ingresos", "Registrar ingresos", "Registrar ingresos de la organización."),
    ("puede_registrar_egresos", "Registrar egresos", "Registrar egresos de la organización."),
    ("puede_ver_presupuesto", "Ver presupuesto", "Ver partidas, topes y lo ejecutado."),
    ("puede_ver_movimientos", "Ver movimientos", "Ver el libro completo, no solo lo propio."),
    ("puede_gestionar_inventario", "Gestionar inventario", "Altas, bajas y traslados de bienes."),
    ("puede_ver_reportes", "Ver reportes", "Reportes y análisis de la organización, con Excel y PDF."),
    ("tiene_cuenta_personal", "Cuenta personal", "Recibir asignaciones y llevar su propio control."),
    ("puede_supervisar", "Supervisión total",
     "Ver todo lo que ve el director, en solo lectura: libro, reportes, inventario, cuotas, anticipos, arqueos, "
     "configuración y bitácora. No registra ni cambia nada."),
]
# Lo que la supervisión total da por sí sola (A-49).
PERMISOS_DE_LECTURA = {"puede_ver_presupuesto", "puede_ver_movimientos", "puede_ver_reportes"}
NOMBRES_PERMISOS = [nombre for nombre, _, _ in PERMISOS]


class Organizacion(models.Model):
    region = models.ForeignKey("regiones.Region", null=True, blank=True, on_delete=models.PROTECT)

    def clean(self):
        super().clean()
        from .services import validar_enlace
        if self.slug and not Organizacion.objects.filter(pk=self.pk, slug=self.slug).exists():
            self.slug = validar_enlace(self.slug, self.pk)

    class Moneda(models.TextChoices):
        VES = "VES", "Bolívares"
        USD = "USD", "Dólares"

    class Plan(models.TextChoices):
        PRUEBA = "prueba", "Prueba"
        BASICO = "basico", "Básico"
        PRO = "pro", "Pro"

    nombre = models.CharField(max_length=200)
    slug = models.SlugField(max_length=60, unique=True)
    rif = models.CharField("RIF", max_length=20, blank=True)
    direccion = models.TextField("dirección", blank=True)
    telefono = models.CharField("teléfono", max_length=30, blank=True)
    email = models.EmailField("correo", blank=True)
    referencia_bcv = models.CharField(
        "tasa de referencia", max_length=3, choices=[("USD", "Dólar BCV"), ("EUR", "Euro BCV")],
        default="USD", db_default="USD",
        help_text="Solo para la barra y el panel de esta casa. No cambia la contabilidad ni los reportes.",
    )
    moneda_base = models.CharField(
        max_length=3, choices=Moneda.choices, default=Moneda.USD,
        help_text="Moneda en la que se muestran primero los saldos y se arman los presupuestos.",
    )
    requiere_aprobacion_egresos = models.BooleanField(
        "requiere aprobación de egresos", default=False,
        help_text="Si está encendido, un egreso registrado queda pendiente hasta que "
        "el director o un administrador lo apruebe.",
    )
    revision_privacidad = models.PositiveIntegerField(default=0, editable=False)
    director_ve_cuentas_personales = models.BooleanField(
        "consulta local de cuentas ajenas", default=False, editable=False,
        help_text="El director habilita la consulta local y autoriza a cada titular de cargo.",
    )
    activa = models.BooleanField(
        default=True, help_text="Apagada, nadie de la organización puede entrar.",
    )
    suspendida_region = models.BooleanField(default=False)
    # --- Suscripción: lo maneja solo el superadmin, desde /plataforma/ ---
    plan = models.CharField(max_length=10, choices=Plan.choices, default=Plan.PRUEBA)
    activa_hasta = models.DateField(
        "activa hasta", null=True, blank=True, help_text="Vacío = sin vencimiento. Pasada la fecha, nadie entra.",
    )
    limite_usuarios = models.PositiveSmallIntegerField(
        "límite de usuarios con acceso", null=True, blank=True,
        help_text="Vacío = sin límite. Los miembros sin acceso al sistema no cuentan.",
    )
    notas = models.TextField("notas internas", blank=True, help_text="Solo las ve la plataforma.")
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "organización"
        verbose_name_plural = "organizaciones"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @transaction.atomic
    def save(self, *args, **kwargs):
        previa = None
        if self.pk and not self._state.adding:
            previa = Organizacion.objects.select_for_update().get(pk=self.pk)
            # Las escrituras de privacidad solo se hacen desde el servicio específico.
            self.revision_privacidad = previa.revision_privacidad
            self.director_ve_cuentas_personales = previa.director_ve_cuentas_personales
        super().save(*args, **kwargs)
        if self.region_id and (not previa or not previa.region_id):
            from regiones.models import TipoCompartido, Region
            from regiones.catalogo import publicar
            Region.objects.select_for_update().get(pk=self.region_id)
            for tipo in TipoCompartido.objects.filter(region_id=self.region_id):
                publicar(self, tipo, TipoMiembro)
        if previa and previa.esta_vigente and not self.esta_vigente:
            self.usuarios_propios.update(version_sesion=models.F("version_sesion")+1)

    @staticmethod
    def q_vigente(prefijo=""):
        """Filtro de organizaciones que dejan entrar hoy: no suspendidas ni vencidas.
        `prefijo` para usarlo desde otro modelo: q_vigente("organizacion__")."""
        return Q(**{f"{prefijo}activa": True, f"{prefijo}suspendida_region": False}) & (
            Q(**{f"{prefijo}activa_hasta__isnull": True}) | Q(**{f"{prefijo}activa_hasta__gte": timezone.localdate()})
        )

    @property
    def dias_para_vencer(self):
        if not self.activa_hasta:
            return None
        return (self.activa_hasta - timezone.localdate()).days

    @property
    def vencida(self):
        return self.activa_hasta is not None and self.activa_hasta < timezone.localdate()

    @property
    def esta_vigente(self):
        return self.activa and not self.suspendida_region and not self.vencida

    @property
    def estado_texto(self):
        return "Suspendida" if not self.activa else "Vencida" if self.vencida else "Pausa regional" if self.suspendida_region else "Activa"

    def usuarios_con_acceso(self):
        """Membresías activas que pueden entrar: es lo que cuenta para el límite del plan."""
        return self.membresias.filter(activa=True, user__isnull=False).count()

    @property
    def director(self):
        """La membresía dueña (hay una sola por organización), o None."""
        return self.membresias.filter(es_dueno=True).select_related("user").first()


class ModeloDeOrganizacion(models.Model):
    """Abstracto: todo dato que pertenece a una organización."""

    organizacion = models.ForeignKey(
        Organizacion, on_delete=models.PROTECT, related_name="%(class)ss",
        verbose_name="organización",
    )

    class Meta:
        abstract = True


class TipoMiembro(ModeloDeOrganizacion):
    """Proyección del tipo compartido o perfil local heredado."""

    compartido = models.ForeignKey("regiones.TipoCompartido", null=True, editable=False, on_delete=models.PROTECT)
    nombre = models.CharField(max_length=60)
    puede_registrar_ingresos = models.BooleanField("registrar ingresos", default=False)
    puede_registrar_egresos = models.BooleanField("registrar egresos", default=False)
    puede_ver_presupuesto = models.BooleanField("ver presupuesto", default=False)
    puede_ver_movimientos = models.BooleanField("ver movimientos", default=False)
    puede_gestionar_inventario = models.BooleanField("gestionar inventario", default=False)
    puede_ver_reportes = models.BooleanField("ver reportes", default=False)
    tiene_cuenta_personal = models.BooleanField("cuenta personal", default=True)
    puede_supervisar = models.BooleanField("supervisión total (solo lectura)", default=False)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "tipo de miembro"
        verbose_name_plural = "tipos de miembro"
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(fields=["organizacion", "compartido"], name="tipo_compartido_unico"),
            models.UniqueConstraint(fields=["organizacion", "nombre"], name="tipo_unico_por_organizacion"),
        ]

    def __str__(self):
        return self.nombre

    def permisos_activos(self):
        return [etiqueta for nombre, etiqueta, _ in PERMISOS if getattr(self, nombre)]


class Membresia(ModeloDeOrganizacion):
    """La pertenencia de un usuario a una organización.

    Hay un único rol fijo: el director, que es el dueño (`es_dueno`) y tiene
    control total. Puede nombrar administradores (`es_administrador`), con los
    mismos permisos salvo tocar al dueño o nombrar a otros. Todo lo demás lo
    decide el `tipo`."""

    # Vacío = miembro de la comunidad que no entra al sistema (aporta, recibe,
    # tiene cuotas), pero figura en el libro y en los reportes. Se le puede
    # dar acceso después sin perder su historia.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="membresias",
        verbose_name="usuario",
    )
    tipo = models.ForeignKey(
        TipoMiembro, null=True, blank=True, on_delete=models.PROTECT, related_name="membresias",
        help_text="Obligatorio salvo para el director y los administradores.",
    )
    consulta_personal_ajena = models.BooleanField(default=False, editable=False)
    es_dueno = models.BooleanField("es el director (dueño)", default=False)
    es_administrador = models.BooleanField("es administrador", default=False)
    nombre_visible = models.CharField(
        max_length=120, blank=True,
        help_text="Cómo aparece esta persona dentro de la organización. Vacío: su nombre de usuario.",
    )
    activa = models.BooleanField(default=True)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "membresía"
        verbose_name_plural = "membresías"
        ordering = ["-es_dueno", "-es_administrador", "nombre_visible", "user__username"]
        constraints = [
            models.UniqueConstraint(fields=["user", "organizacion"], condition=Q(activa=True),
                                    name="una_membresia_activa_por_usuario_y_casa"),
            models.UniqueConstraint(
                fields=["organizacion"], condition=Q(es_dueno=True), name="un_solo_dueno_por_organizacion",
            ),
            models.CheckConstraint(
                condition=Q(es_dueno=True) | Q(es_administrador=True) | Q(tipo__isnull=False),
                name="miembro_comun_con_tipo",
            ),
            # Sin usuario no hay de dónde sacar el nombre, ni puede administrar.
            models.CheckConstraint(
                condition=Q(user__isnull=False) | (~Q(nombre_visible="") & Q(es_dueno=False) & Q(es_administrador=False)),
                name="miembro_sin_usuario_con_nombre_y_sin_mando",
            ),
        ]

    def __str__(self):
        return f"{self.nombre} — {self.organizacion}"

    @property
    def nombre(self):
        if self.nombre_visible or not self.user_id:
            return self.nombre_visible
        return self.user.nombre_para_mostrar()

    @property
    def tiene_acceso(self):
        """True si la persona puede entrar al sistema con esta membresía."""
        return self.user_id is not None

    @property
    def activacion_pendiente(self):
        return bool(not self.user_id and self.tipo_id and self.tipo.compartido_id
                    and self.tipo.compartido.permite_pendiente)

    @property
    def usuario_texto(self):
        return self.user.username if self.user_id else "sin acceso"

    @property
    def puede_administrar(self):
        return self.es_dueno or self.es_administrador

    @property
    def rol_visible(self):
        if self.es_dueno:
            return "Director"
        if self.tipo_id and self.tipo.compartido_id:
            return self.tipo.compartido.nombre
        if self.es_administrador:
            return "Administrador"
        return self.tipo.nombre if self.tipo_id else "—"

    @property
    def supervisa(self):
        """Ve todo como el director, sin poder cambiar nada (A-49)."""
        return bool(self.activa and not self.puede_administrar and self.tipo_id and self.tipo.activo
                    and self.tipo.puede_supervisar)

    @property
    def consulta_ajenas(self):
        return self.tiene_permiso("consulta_personal_ajena")

    def tiene_permiso(self, permiso):
        """`permiso` es "administrar", "supervisar", "ver_inventario" o uno de NOMBRES_PERMISOS."""
        if not self.activa:
            return False
        if permiso == "consulta_personal_ajena":
            from personal.privacidad import autorizado
            return autorizado(self, self.organizacion)
        if self.puede_administrar:
            return permiso in ("administrar", "supervisar", "ver_inventario") or permiso in NOMBRES_PERMISOS
        if permiso == "supervisar" or (permiso in PERMISOS_DE_LECTURA and self.supervisa):
            return self.supervisa
        if permiso == "ver_inventario":
            return self.supervisa or self.tiene_permiso("puede_gestionar_inventario")
        if permiso not in NOMBRES_PERMISOS or not self.tipo_id or not self.tipo.activo:
            return False
        return bool(getattr(self.tipo, permiso))

    def clean(self):
        if self.tipo_id and self.organizacion_id and self.tipo.organizacion_id != self.organizacion_id:
            raise ValidationError({"tipo": "Ese tipo de miembro es de otra organización."})
        if not (self.es_dueno or self.es_administrador or self.tipo_id):
            raise ValidationError({"tipo": "Elige un tipo de miembro."})
        if not self.user_id:
            if not (self.nombre_visible or "").strip():
                raise ValidationError({"nombre_visible": "Un miembro sin acceso necesita un nombre."})
            if self.es_dueno or self.es_administrador:
                raise ValidationError("El director y los administradores necesitan un usuario para entrar.")

    @property
    def es_residente(self):
        return bool(self.es_dueno or (self.tipo_id and self.tipo.compartido_id and self.tipo.compartido.residente))

    @transaction.atomic
    def save(self, *args, **kwargs):
        from regiones.models import Cargo, TipoCompartido, AccesoRegional
        anterior = None
        if self.pk or self.es_dueno or self.es_administrador:
            # Serializar también los nombramientos con la autorización de ajustes.
            Organizacion.objects.select_for_update().only("pk").get(pk=self.organizacion_id)
        if self.pk:
            anterior = Membresia.objects.select_for_update(of=("self",)).get(pk=self.pk)
        self.consulta_personal_ajena = bool(anterior and anterior.consulta_personal_ajena)
        cambia_acceso = anterior and any(
            getattr(self, k) != getattr(anterior, k)
            for k in ("tipo_id", "activa", "es_administrador", "user_id", "es_dueno", "organizacion_id")
        )
        if cambia_acceso and self.consulta_personal_ajena:
            self.consulta_personal_ajena = False
            if kwargs.get("update_fields"):
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"consulta_personal_ajena"}
            from personal.privacidad import registrar_revocacion
            registrar_revocacion(anterior)
        elif cambia_acceso and (anterior.es_administrador or self.es_administrador):
            # Un formulario de autorización abierto no debe aceptar un cargo o usuario sustituto.
            Organizacion.objects.filter(pk=anterior.organizacion_id).update(
                revision_privacidad=models.F("revision_privacidad")+1)
        if anterior and anterior.es_dueno and not self.es_dueno:
            from personal.privacidad import revocar_equipo
            revocar_equipo(anterior)
        cargo = self.tipo.compartido if self.tipo_id else None
        if not self.user_id and self.puede_administrar:
            raise ValidationError("La directiva requiere un usuario.")
        if anterior and anterior.user_id and self.activacion_pendiente:
            raise ValidationError("No se puede desvincular un acceso existente.")
        if self.es_dueno and self.organizacion.region_id:
            cargo = TipoCompartido.objects.get(region_id=self.organizacion.region_id, codigo="director")
        elif cargo:
            if (cargo.region_id != self.organizacion.region_id or cargo.codigo == "director"
                    or not cargo.admite_acceso(bool(self.user_id)) or cargo.administrativo != self.es_administrador):
                raise ValidationError("El acceso o el cargo no corresponde al tipo regional.")
        if anterior and (not self.activa or not self.es_residente or not self.tiene_permiso("tiene_cuenta_personal")):
            if AccesoRegional.objects.filter(residencia=self).exists():
                raise ValidationError("Revise primero el vínculo de residencia regional.")
        if self.pk:
            from regiones.models import TrasladoMiembro
            if TrasladoMiembro.objects.filter(origen_id=self.pk).exists():
                raise ValidationError("La membresía histórica de un traslado no puede reactivarse.")
        # Segunda barrera además de clean(): el tipo nunca cruza de organización,
        # aunque el guardado no venga de un formulario.
        if self.tipo_id and self.tipo.organizacion_id != self.organizacion_id:
            raise ValidationError("El tipo de miembro es de otra organización.")
        # Cada organización tiene sus propias cuentas: una cuenta no cruza a otra.
        if self.user_id:
            cuenta = self.user
            if AccesoRegional.objects.filter(usuario=cuenta).exists():
                raise ValidationError("Vincule la residencia sin reutilizar credenciales regionales.")
            if cuenta.is_superuser:
                raise ValidationError("Una cuenta de plataforma no puede ser miembro de una organización.")
            if cuenta.organizacion_cuenta_id is None:
                cuenta.organizacion_cuenta_id = self.organizacion_id     # cuenta suelta: queda como propia
                cuenta.save(update_fields=["organizacion_cuenta"])
            elif cuenta.organizacion_cuenta_id != self.organizacion_id:
                raise ValidationError("Ese usuario es de otra organización.")
        super().save(*args, **kwargs)
        if self.organizacion.region_id and (not anterior or any(
            getattr(anterior, k) != getattr(self, k) for k in ("tipo_id", "es_dueno", "activa", "es_administrador")
        )):
            Cargo.objects.create(miembro=self, tipo=cargo, activo=self.activa)


class Ejercicio(ModeloDeOrganizacion):
    """Período contable (normalmente un año). Adaptado de PeriodoEscolar de Edumia."""

    nombre = models.CharField(max_length=30, help_text="Ej: 2026")
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    activo = models.BooleanField(default=False)
    cerrado = models.BooleanField(default=False)
    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ejercicios_cerrados",
    )
    fecha_cierre = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "ejercicio"
        verbose_name_plural = "ejercicios"
        ordering = ["-fecha_inicio"]
        constraints = [
            models.UniqueConstraint(fields=["organizacion", "nombre"], name="ejercicio_unico_por_organizacion"),
            models.UniqueConstraint(
                fields=["organizacion"], condition=Q(activo=True), name="un_solo_ejercicio_activo_por_organizacion",
            ),
            models.CheckConstraint(
                condition=Q(fecha_inicio__lt=models.F("fecha_fin")), name="ejercicio_inicio_antes_de_fin",
            ),
        ]

    def __str__(self):
        return self.nombre

    def clean(self):
        if self.fecha_inicio and self.fecha_fin and self.fecha_inicio >= self.fecha_fin:
            raise ValidationError("La fecha de inicio debe ser anterior a la fecha de fin.")
        if self.fecha_inicio and self.fecha_fin and self.organizacion_id:
            traslapes = Ejercicio.objects.filter(
                organizacion_id=self.organizacion_id,
                fecha_inicio__lte=self.fecha_fin,
                fecha_fin__gte=self.fecha_inicio,
            ).exclude(pk=self.pk)
            if traslapes.exists():
                raise ValidationError("Las fechas se traslapan con otro ejercicio existente.")
