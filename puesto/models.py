from django.db import models
from django.contrib.auth.models import AbstractUser, BaseUserManager

# --- 1. CONFIGURACIÓN DE ROLES Y EDIFICIOS ---
class Edificio(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    def __str__(self): return self.nombre

class PuestoSeguridad(models.Model):
    nombre = models.CharField(max_length=100)
    edificio = models.ForeignKey(Edificio, on_delete=models.CASCADE)
    def __str__(self): return f"{self.nombre} ({self.edificio.nombre})"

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
    TURNO_CHOICES = [
        ('MANANA', 'Mañana'),
        ('TARDE', 'Tarde'),
        ('NOCHE_1', 'Noche 1'),
        ('NOCHE_2', 'Noche 2'),
        ('ESPECIAL_DIURNO', 'Turno Especial Diurno'),
        ('ESPECIAL_TARDE', 'Turno Especial Tarde'),
        ('ESPECIAL_NOCTURNO', 'Turno Especial Nocturno'),
    ]

    username = None 
    dni = models.CharField(max_length=20, unique=True)
    legajo = models.CharField(max_length=50, unique=True, null=True, blank=True)
    es_admin = models.BooleanField(default=False) # True = Administrativo, False = Agente
    turno = models.CharField(max_length=20, choices=TURNO_CHOICES, blank=True, null=True)
    
    USERNAME_FIELD = 'dni'
    REQUIRED_FIELDS = ['first_name', 'last_name']
    objects = UsuarioManager()

# --- 3. GESTIÓN DE OFICINAS Y LLAVES ---
class Oficina(models.Model):
    nombre = models.CharField(max_length=100)
    edificio = models.ForeignKey(Edificio, on_delete=models.CASCADE)
    def __str__(self): return f"{self.nombre} - {self.edificio.nombre}"

class Llave(models.Model):
    codigo_nfc = models.CharField(max_length=100, unique=True)
    oficina = models.ForeignKey(Oficina, on_delete=models.CASCADE)
    estado = models.CharField(max_length=20, choices=[('Disponible','Disponible'),('En Uso','En Uso')], default='Disponible')
    
    def __str__(self): return f"Llave: {self.oficina.nombre}"

# --- 4. AUTORIZADOS (Personal, Maestranza, etc.) ---
class Autorizado(models.Model):
    TIPO_CHOICES = [
        ('PERSONAL', 'Personal de Oficina'),
        ('MAESTRANZA', 'Maestranza'),
        ('EXTERNO', 'Externo/Contratado'),
    ]
    nombre_completo = models.CharField(max_length=150)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='PERSONAL')
    oficina = models.ForeignKey(
        Oficina, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='autorizados',
        help_text='Oficina a la que pertenece (requerido para Personal de Oficina).'
    )
    legajo = models.CharField(max_length=50, unique=True, null=True, blank=True)
    dni = models.CharField(max_length=20, null=True, blank=True)
    activo = models.BooleanField(default=True)

    def __str__(self): return f"{self.nombre_completo} ({self.tipo})"

    @property
    def es_maestranza(self):
        return self.tipo == 'MAESTRANZA'

    @property
    def es_contratado(self):
        return self.tipo == 'EXTERNO'

# --- 5. AUDITORÍA (Aquí queda registrado todo) ---
class RegistroMovimiento(models.Model):
    llave = models.ForeignKey(Llave, on_delete=models.CASCADE)
    autorizado = models.ForeignKey(Autorizado, on_delete=models.CASCADE)
    agente_entrega = models.ForeignKey(Usuario, related_name='entregas', on_delete=models.SET_NULL, null=True)
    autorizado_devolucion = models.ForeignKey(Autorizado, related_name='devoluciones', on_delete=models.SET_NULL, null=True, blank=True)
    agente_recibe = models.ForeignKey(Usuario, related_name='recepciones', on_delete=models.SET_NULL, null=True, blank=True)
    fecha_retiro = models.DateTimeField(auto_now_add=True)
    fecha_devolucion = models.DateTimeField(null=True, blank=True)