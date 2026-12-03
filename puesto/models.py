import calendar

from django.db import models
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.utils import timezone

from .pisos import etiqueta_piso


def desplazar_fecha_meses(fecha, meses):
    mes_total = fecha.month - 1 + meses
    anio = fecha.year + mes_total // 12
    mes = mes_total % 12 + 1
    dia = min(fecha.day, calendar.monthrange(anio, mes)[1])
    return fecha.replace(year=anio, month=mes, day=dia)


# --- 1. CONFIGURACIÓN DE ROLES Y EDIFICIOS ---
class Edificio(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    def __str__(self):
        return self.nombre

class PuestoSeguridad(models.Model):
    nombre = models.CharField(max_length=100)
    edificio = models.ForeignKey(Edificio, on_delete=models.CASCADE)
    edificios_adicionales = models.ManyToManyField(
        Edificio,
        blank=True,
        related_name='puestos_adicionales',
        verbose_name='Edificios adicionales atendidos',
    )
    modulo_llaves = models.BooleanField(default=False)
    modulo_bicicletero = models.BooleanField(default=False)
    modulo_automotor = models.BooleanField(default=False)
    modulo_actas = models.BooleanField(default=False)
    modulo_visitas = models.BooleanField(default=False)
    modulo_fajas = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.nombre} ({self.edificio.nombre})"

# --- 2. USUARIOS DEL SISTEMA (Agentes y Admins) ---
class UsuarioManager(BaseUserManager):
    def create_user(self, dni, first_name, last_name, password=None, **extra_fields):
        user = self.model(dni=dni, first_name=first_name, last_name=last_name, **extra_fields)
        user.set_password(password) # El DNI es la password por defecto
        user.save(using=self._db)
        return user

    def create_superuser(self, dni, first_name, last_name, password=None, **extra_fields):
        extra_fields.update({'is_staff': True, 'is_superuser': True, 'es_admin': True})
        return self.create_user(dni, first_name, last_name, password, **extra_fields)

class Usuario(AbstractUser):
    NIVEL_JERARQUICO_CHOICES = [
        ('SUBDIRECTOR', 'Subdirector/a'),
        ('JEFE_DEPARTAMENTO', 'Jefe/a de departamento'),
        ('JEFE_DIVISION', 'Jefe/a de división'),
        ('AGENTE', 'Agente (sin jefatura)'),
    ]
    DEPARTAMENTO_CHOICES = [
        ('SEGURIDAD', 'Seguridad'),
        ('TURNOS_ESPECIALES', 'Turnos Especiales'),
    ]
    DIVISION_CHOICES = [
        ('SEGURIDAD_MANANA', 'Jefe de división — Turno mañana'),
        ('SEGURIDAD_TARDE', 'Jefe de división — Turno tarde'),
        ('SEGURIDAD_NOCHE_1', 'Jefe de división — Turno noche 1'),
        ('SEGURIDAD_NOCHE_2', 'Jefe de división — Turno noche 2'),
        ('ESPECIALES_MANANA', 'Jefe de división — Turnos especiales mañana'),
        ('ESPECIALES_NOCHE', 'Jefe de división — Turnos especiales noche'),
    ]
    DIVISION_DEPARTAMENTO = {
        'SEGURIDAD_MANANA': 'SEGURIDAD',
        'SEGURIDAD_TARDE': 'SEGURIDAD',
        'SEGURIDAD_NOCHE_1': 'SEGURIDAD',
        'SEGURIDAD_NOCHE_2': 'SEGURIDAD',
        'ESPECIALES_MANANA': 'TURNOS_ESPECIALES',
        'ESPECIALES_NOCHE': 'TURNOS_ESPECIALES',
    }

    TURNO_CHOICES = [
        ('MANANA', 'Mañana'),
        ('TARDE', 'Tarde'),
        ('NOCHE_1', 'Noche 1'),
        ('NOCHE_2', 'Noche 2'),
        ('ESPECIAL_DIURNO', 'Turno Especial Diurno'),
        ('ESPECIAL_TARDE', 'Turno Especial Tarde'),
        ('ESPECIAL_NOCTURNO', 'Turno Especial Nocturno'),
    ]
    DEPARTAMENTO_TURNOS = {
        'SEGURIDAD': ('MANANA', 'TARDE', 'NOCHE_1', 'NOCHE_2'),
        'TURNOS_ESPECIALES': (
            'ESPECIAL_DIURNO',
            'ESPECIAL_TARDE',
            'ESPECIAL_NOCTURNO',
        ),
    }

    username = None 
    dni = models.CharField(max_length=20, unique=True)
    legajo = models.CharField(max_length=50, unique=True, null=True, blank=True)
    es_admin = models.BooleanField(default=False) # True = Administrativo, False = Agente
    turno = models.CharField(max_length=20, choices=TURNO_CHOICES, blank=True, null=True)
    nivel_jerarquico = models.CharField(
        max_length=24, choices=NIVEL_JERARQUICO_CHOICES, default='AGENTE'
    )
    departamento = models.CharField(
        max_length=24, choices=DEPARTAMENTO_CHOICES, blank=True, default=''
    )
    division = models.CharField(
        max_length=32, choices=DIVISION_CHOICES, blank=True, default=''
    )
    
    @property
    def puede_operar_globalmente(self):
        return self.es_admin or self.nivel_jerarquico == 'SUBDIRECTOR'

    @property
    def es_jefatura_operativa(self):
        return not self.es_admin and self.nivel_jerarquico in [
            'SUBDIRECTOR', 'JEFE_DEPARTAMENTO', 'JEFE_DIVISION',
        ]

    @property
    def puede_ver_estados_globalmente(self):
        return self.es_admin or self.es_jefatura_operativa

    @property
    def puede_descargar_historial(self):
        return self.es_admin or self.nivel_jerarquico in [
            'SUBDIRECTOR', 'JEFE_DEPARTAMENTO',
        ]

    @property
    def puede_operar_automotor_globalmente(self):
        return self.es_admin or self.nivel_jerarquico in [
            'SUBDIRECTOR', 'JEFE_DEPARTAMENTO', 'JEFE_DIVISION',
        ]

    USERNAME_FIELD = 'dni'
    REQUIRED_FIELDS = ['first_name', 'last_name']
    objects = UsuarioManager()

# --- 3. GESTIÓN DE OFICINAS Y LLAVES ---
class Oficina(models.Model):
    nombre = models.CharField(max_length=100)
    piso = models.CharField(max_length=50, blank=True, default='')
    edificio = models.ForeignKey(Edificio, on_delete=models.CASCADE)
    activo= models.BooleanField(default=True)

    @property
    def piso_display(self):
        return etiqueta_piso(self.piso)

    def __str__(self):
        if self.piso:
            return f"{self.nombre} - {self.piso_display} ({self.edificio.nombre})"
        return f"{self.nombre} - {self.edificio.nombre}"

class Llave(models.Model):
    codigo_nfc = models.CharField(max_length=100, unique=True)
    oficina = models.ForeignKey(Oficina, on_delete=models.CASCADE)
    estado = models.CharField(max_length=20, choices=[('Disponible','Disponible'),('En Uso','En Uso')], default='Disponible')
    tiene_copia = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    def __str__(self): return f"Llave: {self.oficina.nombre}"


# --- 4. AUTORIZADOS (Personal, Maestranza, etc.) ---
class Autorizado(models.Model):
    TIPO_CHOICES = [
        ('PERSONAL', 'Personal de Oficina'),
        ('MAESTRANZA', 'Maestranza'),
        ('EXTERNO', 'Contratado'),
    ]
    nombre_completo = models.CharField(max_length=150)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='PERSONAL')
    oficina = models.ForeignKey(
        Oficina, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='autorizados',
        help_text='Oficina a la que pertenece; opcional para Personal de Oficina.'
    )
    acceso_todas_las_oficinas = models.BooleanField(default=False)
    legajo = models.CharField(max_length=50, unique=True, null=True, blank=True)
    dni = models.CharField(max_length=20, null=True, blank=True)
    es_chofer = models.BooleanField(default=False)
    destino_libre = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    def __str__(self): return f"{self.nombre_completo} ({self.tipo})"

    @property
    def es_maestranza(self):
        return self.tipo == 'MAESTRANZA'

    @property
    def es_contratado(self):
        return self.tipo == 'EXTERNO'

    @property
    def puede_acceder_todas_las_oficinas(self):
        return self.tipo == 'MAESTRANZA' or self.acceso_todas_las_oficinas

# --- 5. AUDITORÍA (Aquí queda registrado todo) ---
class RegistroMovimiento(models.Model):
    llave = models.ForeignKey(Llave, on_delete=models.PROTECT)
    autorizado = models.ForeignKey(Autorizado, on_delete=models.CASCADE)
    agente_entrega = models.ForeignKey(Usuario, related_name='entregas', on_delete=models.SET_NULL, null=True)
    puesto_entrega = models.ForeignKey(
        PuestoSeguridad, related_name='movimientos_entregados',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    autorizado_devolucion = models.ForeignKey(Autorizado, related_name='devoluciones', on_delete=models.SET_NULL, null=True, blank=True)
    agente_recibe = models.ForeignKey(Usuario, related_name='recepciones', on_delete=models.SET_NULL, null=True, blank=True)
    puesto_recibe = models.ForeignKey(
        PuestoSeguridad, related_name='movimientos_recibidos',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_retiro = models.DateTimeField(auto_now_add=True)
    fecha_devolucion = models.DateTimeField(null=True, blank=True)


class ReporteLlave(models.Model):
    llave = models.ForeignKey(
        Llave, on_delete=models.PROTECT, related_name='reportes'
    )
    reportante = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reportes_llave_generados',
    )
    reportante_nombre = models.CharField(max_length=150)
    motivo = models.TextField()
    fecha_reporte = models.DateTimeField(auto_now_add=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reportes_llave_cerrados',
    )
    motivo_cierre = models.TextField(blank=True)

    class Meta:
        ordering = ['-fecha_reporte']
        verbose_name = 'reporte de llave'
        verbose_name_plural = 'reportes de llaves'

    def __str__(self):
        return f'{self.llave.codigo_nfc} — {self.motivo}'


class RevisionReporteLlave(models.Model):
    reporte = models.ForeignKey(
        ReporteLlave, on_delete=models.CASCADE, related_name='revisiones'
    )
    revisor = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='revisiones_reportes_llave',
    )
    revisor_nombre = models.CharField(max_length=150)
    fecha_revision = models.DateTimeField(
        default=timezone.now, editable=False
    )
    comentario = models.TextField(blank=True)

    class Meta:
        ordering = ['fecha_revision']
        verbose_name = 'revisión de reporte de llave'
        verbose_name_plural = 'revisiones de reportes de llaves'


class ActaHallazgo(models.Model):
    ESTADO_PENDIENTE = 'PENDIENTE_ENTREGA'
    ESTADO_ENTREGADO_ADMIN = 'ENTREGADO_ADMIN'
    ESTADO_RESGUARDADO = 'RESGUARDADO'
    ESTADO_ENTREGADO = 'ENTREGADO'
    ESTADO_CHOICES = [
        (ESTADO_PENDIENTE, 'Pendiente de entrega a Div. Administrativa'),
        (ESTADO_ENTREGADO_ADMIN, 'Entregado a Div. Administrativa'),
        (ESTADO_RESGUARDADO, 'Objeto resguardado'),
        (ESTADO_ENTREGADO, 'Objeto entregado'),
    ]

    numero = models.PositiveIntegerField()
    anio = models.PositiveSmallIntegerField()
    fecha_hallazgo = models.DateTimeField(default=timezone.now)
    agente = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actas_hallazgo',
    )
    agente_nombre = models.CharField(max_length=150)
    agente_legajo = models.CharField(max_length=50, blank=True)
    agente_turno = models.CharField(max_length=30, blank=True)
    descripcion = models.TextField()
    lugar = models.CharField(max_length=250)
    estado = models.CharField(
        max_length=24, choices=ESTADO_CHOICES, default=ESTADO_PENDIENTE
    )
    fecha_entrega_administracion = models.DateTimeField(null=True, blank=True)
    entregado_administracion_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actas_hallazgo_recibidas_por_jefatura',
    )
    fecha_resguardo = models.DateTimeField(null=True, blank=True)
    resguardado_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actas_hallazgo_resguardadas',
    )
    fecha_entrega_objeto = models.DateTimeField(null=True, blank=True)
    entregado_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actas_hallazgo_entregadas',
    )
    receptor_nombre = models.CharField(max_length=150, blank=True)
    receptor_dni = models.CharField(max_length=20, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-anio', '-numero']
        constraints = [
            models.UniqueConstraint(
                fields=['anio', 'numero'],
                name='acta_hallazgo_numero_anual_unico',
            ),
        ]
        verbose_name = 'acta de hallazgo'
        verbose_name_plural = 'actas de hallazgo'

    def __str__(self):
        return f'{self.numero:04d}/{self.anio}'

    @property
    def fecha_vencimiento(self):
        if not self.fecha_resguardo:
            return None
        fecha = timezone.localtime(self.fecha_resguardo).date()
        return desplazar_fecha_meses(fecha, 2)

    @property
    def vencida(self):
        fecha_vencimiento = self.fecha_vencimiento
        return bool(
            self.estado == self.ESTADO_RESGUARDADO
            and fecha_vencimiento
            and timezone.localdate() >= fecha_vencimiento
        )


class RegistroBicicletero(models.Model):
    numero = models.PositiveSmallIntegerField()
    puesto_entrega = models.ForeignKey(
        PuestoSeguridad, related_name='entregas_bicicletero',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    nombre_entrega = models.CharField(max_length=100)
    apellido_entrega = models.CharField(max_length=100)
    dni_entrega = models.CharField(max_length=20)
    es_personal_entrega = models.BooleanField()
    sector_entrega = models.CharField(max_length=150, blank=True)
    agente_entrega = models.ForeignKey(
        Usuario, related_name='entregas_bicicletero',
        on_delete=models.SET_NULL, null=True
    )
    fecha_entrega = models.DateTimeField(auto_now_add=True)
    nombre_devolucion = models.CharField(max_length=100, blank=True)
    apellido_devolucion = models.CharField(max_length=100, blank=True)
    dni_devolucion = models.CharField(max_length=20, blank=True)
    es_personal_devolucion = models.BooleanField(null=True, blank=True)
    sector_devolucion = models.CharField(max_length=150, blank=True)
    agente_recibe = models.ForeignKey(
        Usuario, related_name='recepciones_bicicletero',
        on_delete=models.SET_NULL, null=True, blank=True
    )
    fecha_devolucion = models.DateTimeField(null=True, blank=True)
    puesto_recibe = models.ForeignKey(
        PuestoSeguridad, related_name='devoluciones_bicicletero',
        on_delete=models.SET_NULL, null=True, blank=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(numero__gte=1, numero__lte=8),
                name='bicicletero_numero_entre_1_y_8',
            ),
            models.UniqueConstraint(
                fields=['numero'],
                condition=models.Q(fecha_devolucion__isnull=True),
                name='bicicletero_numero_activo_unico',
            ),
        ]


class RegistroVisita(models.Model):
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    dni = models.CharField(max_length=20)
    destino = models.CharField(max_length=250)
    autoriza_nombre = models.CharField(max_length=150)
    autoriza_legajo = models.CharField(max_length=50)
    agente_ingreso = models.ForeignKey(
        Usuario, related_name='ingresos_visitas_registrados',
        on_delete=models.SET_NULL, null=True,
    )
    puesto_ingreso = models.ForeignKey(
        PuestoSeguridad, related_name='visitas_ingresadas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_ingreso = models.DateTimeField(auto_now_add=True)
    agente_salida = models.ForeignKey(
        Usuario, related_name='salidas_visitas_registradas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    puesto_salida = models.ForeignKey(
        PuestoSeguridad, related_name='visitas_retiradas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_salida = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-fecha_ingreso']


class RegistroFaja(models.Model):
    ESTADO_COLOCADA = 'COLOCADA'
    ESTADO_RETIRADA = 'RETIRADA'
    ESTADO_VIOLADA = 'VIOLADA'
    ESTADO_CHOICES = [
        (ESTADO_COLOCADA, 'Colocada'),
        (ESTADO_RETIRADA, 'Retirada'),
        (ESTADO_VIOLADA, 'Violada'),
    ]

    numero = models.CharField(max_length=50, unique=True)
    lugar = models.CharField(max_length=250)
    motivo_colocacion = models.TextField()
    solicita_colocacion_nombre = models.CharField(max_length=150)
    solicita_colocacion_legajo = models.CharField(max_length=50)
    agente_colocacion = models.ForeignKey(
        Usuario, related_name='fajas_colocadas',
        on_delete=models.SET_NULL, null=True,
    )
    puesto_colocacion = models.ForeignKey(
        PuestoSeguridad, related_name='fajas_colocadas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_colocacion = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(
        max_length=12, choices=ESTADO_CHOICES, default=ESTADO_COLOCADA
    )
    motivo_apertura = models.TextField(blank=True)
    solicita_apertura_nombre = models.CharField(max_length=150, blank=True)
    solicita_apertura_legajo = models.CharField(max_length=50, blank=True)
    agente_apertura = models.ForeignKey(
        Usuario, related_name='fajas_abiertas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    puesto_apertura = models.ForeignKey(
        PuestoSeguridad, related_name='fajas_abiertas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_apertura = models.DateTimeField(null=True, blank=True)
    reemplaza = models.ForeignKey(
        'self', related_name='reemplazos',
        on_delete=models.PROTECT, null=True, blank=True,
    )

    class Meta:
        ordering = ['-fecha_colocacion']

    def __str__(self):
        return self.numero


class Auto(models.Model):
    numero = models.PositiveSmallIntegerField(unique=True)
    marca = models.CharField(max_length=100, blank=True, default='')
    modelo = models.CharField(max_length=100, blank=True, default='')
    patente = models.CharField(max_length=16, blank=True, default='')
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre_visible

    @property
    def nombre_visible(self):
        identificacion = f'{self.marca} {self.modelo}'.strip()
        return identificacion or f'Vehículo pendiente ({self.numero})'


class Chofer(models.Model):
    autorizado = models.OneToOneField(
        Autorizado, related_name='perfil_chofer',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    nombre_completo = models.CharField(max_length=150)
    destino_libre = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre_completo


class RegistroAutomotor(models.Model):
    auto = models.ForeignKey(
        Auto, related_name='movimientos', on_delete=models.PROTECT
    )
    chofer_salida = models.ForeignKey(
        Chofer, related_name='salidas_automotor', on_delete=models.PROTECT
    )
    destino = models.CharField(max_length=250, blank=True)
    agente_entrega = models.ForeignKey(
        Usuario, related_name='salidas_automotor_registradas',
        on_delete=models.SET_NULL, null=True,
    )
    puesto_entrega = models.ForeignKey(
        PuestoSeguridad, related_name='registros_automotor_entregados',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_salida = models.DateTimeField(auto_now_add=True)
    chofer_devolucion = models.ForeignKey(
        Chofer, related_name='devoluciones_automotor',
        on_delete=models.PROTECT, null=True, blank=True,
    )
    llave_devuelta = models.BooleanField(null=True, blank=True)
    agente_recibe = models.ForeignKey(
        Usuario, related_name='devoluciones_automotor_registradas',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    puesto_recibe = models.ForeignKey(
        PuestoSeguridad, related_name='registros_automotor_recibidos',
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha_devolucion = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['auto'],
                condition=models.Q(fecha_devolucion__isnull=True),
                name='auto_movimiento_activo_unico',
            ),
        ]