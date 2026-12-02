from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    ActaHallazgo,
    Auto,
    Autorizado,
    Chofer,
    Edificio,
    Llave,
    Oficina,
    PuestoSeguridad,
    RegistroAutomotor,
    RegistroBicicletero,
    RegistroFaja,
    RegistroMovimiento,
    RegistroVisita,
    ReporteLlave,
    RevisionReporteLlave,
    Usuario,
)


class RevisionReporteInline(admin.TabularInline):
    model = RevisionReporteLlave
    extra = 0
    readonly_fields = ('revisor', 'revisor_nombre', 'fecha_revision', 'comentario')


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ('dni',)
    list_display = (
        'dni',
        'first_name',
        'last_name',
        'legajo',
        'nivel_jerarquico',
        'departamento',
        'division',
        'turno',
        'es_admin',
        'is_active',
    )
    list_filter = (
        'es_admin',
        'is_active',
        'nivel_jerarquico',
        'departamento',
        'division',
        'turno',
    )
    search_fields = ('dni', 'legajo', 'first_name', 'last_name')
    fieldsets = (
        (None, {'fields': ('dni', 'password')}),
        (
            'Datos personales',
            {'fields': ('first_name', 'last_name', 'email', 'legajo')},
        ),
        (
            'Rol y jerarquía',
            {
                'fields': (
                    'es_admin',
                    'nivel_jerarquico',
                    'departamento',
                    'division',
                    'turno',
                )
            },
        ),
        (
            'Permisos',
            {
                'fields': (
                    'is_active',
                    'is_staff',
                    'is_superuser',
                    'groups',
                    'user_permissions',
                )
            },
        ),
        ('Fechas importantes', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': (
                    'dni',
                    'first_name',
                    'last_name',
                    'legajo',
                    'nivel_jerarquico',
                    'departamento',
                    'division',
                    'turno',
                    'es_admin',
                    'is_active',
                    'password1',
                    'password2',
                ),
            },
        ),
    )


@admin.register(Edificio)
class EdificioAdmin(admin.ModelAdmin):
    list_display = ('nombre',)
    search_fields = ('nombre',)
    ordering = ('nombre',)


@admin.register(Oficina)
class OficinaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'piso', 'edificio', 'activo')
    list_filter = ('activo', 'edificio', 'piso')
    search_fields = ('nombre', 'piso', 'edificio__nombre')
    ordering = ('edificio__nombre', 'piso', 'nombre')


@admin.register(PuestoSeguridad)
class PuestoSeguridadAdmin(admin.ModelAdmin):
    list_display = (
        'nombre',
        'edificio',
        'modulo_llaves',
        'modulo_bicicletero',
        'modulo_automotor',
        'modulo_actas',
        'modulo_visitas',
        'modulo_fajas',
    )
    list_filter = (
        'edificio',
        'modulo_llaves',
        'modulo_bicicletero',
        'modulo_automotor',
        'modulo_actas',
        'modulo_visitas',
        'modulo_fajas',
    )
    search_fields = ('nombre', 'edificio__nombre')
    ordering = ('edificio__nombre', 'nombre')


@admin.register(Llave)
class LlaveAdmin(admin.ModelAdmin):
    list_display = ('codigo_nfc', 'oficina', 'edificio_nombre', 'estado', 'activo')
    list_filter = ('estado', 'activo', 'oficina__edificio', 'oficina__piso')
    search_fields = ('codigo_nfc', 'oficina__nombre', 'oficina__edificio__nombre')
    ordering = ('oficina__edificio__nombre', 'oficina__nombre', 'codigo_nfc')

    @admin.display(description='Edificio', ordering='oficina__edificio__nombre')
    def edificio_nombre(self, obj):
        return obj.oficina.edificio.nombre


@admin.register(Autorizado)
class AutorizadoAdmin(admin.ModelAdmin):
    list_display = (
        'nombre_completo',
        'tipo',
        'oficina',
        'legajo',
        'dni',
        'es_chofer',
        'destino_libre',
        'activo',
    )
    list_filter = ('tipo', 'es_chofer', 'destino_libre', 'activo', 'oficina__edificio')
    search_fields = ('nombre_completo', 'legajo', 'dni', 'oficina__nombre')
    ordering = ('nombre_completo',)


class EstadoDevolucionFilter(admin.SimpleListFilter):
    title = 'estado de devolución'
    parameter_name = 'estado_devolucion'

    def lookups(self, request, model_admin):
        return (
            ('pendiente', 'Pendiente de devolución'),
            ('devuelta', 'Devuelta'),
        )

    def queryset(self, request, queryset):
        if self.value() == 'pendiente':
            return queryset.filter(fecha_devolucion__isnull=True)
        if self.value() == 'devuelta':
            return queryset.filter(fecha_devolucion__isnull=False)
        return queryset


@admin.register(RegistroMovimiento)
class RegistroMovimientoAdmin(admin.ModelAdmin):
    list_display = (
        'fecha_retiro',
        'codigo_llave',
        'oficina_llave',
        'autorizado',
        'agente_entrega',
        'puesto_entrega',
        'estado_devolucion',
        'fecha_devolucion',
        'autorizado_devolucion',
        'agente_recibe',
        'puesto_recibe',
    )
    list_filter = (
        EstadoDevolucionFilter,
        'fecha_retiro',
        'fecha_devolucion',
        'llave__oficina__edificio',
        'llave__oficina__piso',
        'puesto_entrega',
        'puesto_recibe',
    )
    search_fields = (
        'llave__codigo_nfc',
        'llave__oficina__nombre',
        'llave__oficina__edificio__nombre',
        'autorizado__nombre_completo',
        'autorizado__legajo',
        'autorizado__dni',
        'autorizado_devolucion__nombre_completo',
        'autorizado_devolucion__legajo',
        'autorizado_devolucion__dni',
        'agente_entrega__dni',
        'agente_entrega__legajo',
        'agente_entrega__first_name',
        'agente_entrega__last_name',
        'agente_recibe__dni',
        'agente_recibe__legajo',
        'agente_recibe__first_name',
        'agente_recibe__last_name',
    )
    ordering = ('-fecha_retiro',)
    list_select_related = (
        'llave__oficina__edificio',
        'autorizado',
        'agente_entrega',
        'puesto_entrega',
        'autorizado_devolucion',
        'agente_recibe',
        'puesto_recibe',
    )

    @admin.display(description='Código de llave', ordering='llave__codigo_nfc')
    def codigo_llave(self, obj):
        return obj.llave.codigo_nfc

    @admin.display(description='Oficina', ordering='llave__oficina__nombre')
    def oficina_llave(self, obj):
        return obj.llave.oficina.nombre

    @admin.display(description='Estado de devolución', ordering='fecha_devolucion')
    def estado_devolucion(self, obj):
        if obj.fecha_devolucion:
            return 'Devuelta'
        return 'Pendiente'


@admin.register(ReporteLlave)
class ReporteLlaveAdmin(admin.ModelAdmin):
    list_display = (
        'fecha_reporte',
        'reportante_nombre',
        'llave',
        'motivo',
        'fecha_cierre',
        'cerrado_por',
    )
    list_filter = ('fecha_reporte', 'fecha_cierre', 'llave__oficina__edificio')
    search_fields = (
        'llave__codigo_nfc',
        'reportante_nombre',
        'motivo',
        'motivo_cierre',
    )
    ordering = ('-fecha_reporte',)
    inlines = [RevisionReporteInline]


@admin.register(ActaHallazgo)
class ActaHallazgoAdmin(admin.ModelAdmin):
    list_display = (
        'numero',
        'anio',
        'fecha_hallazgo',
        'agente_nombre',
        'agente_legajo',
        'lugar',
        'estado',
        'fecha_resguardo',
        'fecha_entrega_objeto',
    )
    list_filter = ('estado', 'anio', 'fecha_hallazgo', 'fecha_resguardo')
    search_fields = (
        'numero',
        'agente_nombre',
        'agente_legajo',
        'descripcion',
        'lugar',
        'receptor_nombre',
        'receptor_dni',
    )
    ordering = ('-anio', '-numero')
    list_select_related = ('agente',)

    def has_add_permission(self, request):
        return False


@admin.register(RegistroVisita)
class RegistroVisitaAdmin(admin.ModelAdmin):
    list_display = (
        'fecha_ingreso',
        'nombre',
        'apellido',
        'dni',
        'destino',
        'autoriza_legajo',
        'fecha_salida',
        'agente_ingreso',
        'agente_salida',
    )
    list_filter = (
        'fecha_ingreso',
        'fecha_salida',
        'puesto_ingreso',
        'puesto_salida',
    )
    search_fields = (
        'nombre',
        'apellido',
        'dni',
        'destino',
        'autoriza_nombre',
        'autoriza_legajo',
        'agente_ingreso__legajo',
        'agente_salida__legajo',
    )
    ordering = ('-fecha_ingreso',)
    list_select_related = ('agente_ingreso', 'agente_salida')


@admin.register(RegistroFaja)
class RegistroFajaAdmin(admin.ModelAdmin):
    list_display = (
        'numero',
        'estado',
        'lugar',
        'fecha_colocacion',
        'solicita_colocacion_legajo',
        'fecha_apertura',
        'solicita_apertura_legajo',
        'reemplaza',
    )
    list_filter = (
        'estado',
        'fecha_colocacion',
        'fecha_apertura',
        'puesto_colocacion',
        'puesto_apertura',
    )
    search_fields = (
        'numero',
        'lugar',
        'motivo_colocacion',
        'solicita_colocacion_nombre',
        'solicita_colocacion_legajo',
        'motivo_apertura',
        'solicita_apertura_nombre',
        'solicita_apertura_legajo',
        'reemplaza__numero',
    )
    ordering = ('-fecha_colocacion',)
    list_select_related = (
        'agente_colocacion',
        'puesto_colocacion',
        'agente_apertura',
        'puesto_apertura',
        'reemplaza',
    )

    def has_add_permission(self, request):
        return False


@admin.register(RegistroBicicletero)
class RegistroBicicleteroAdmin(admin.ModelAdmin):
    list_display = (
        'fecha_entrega',
        'numero',
        'nombre_entrega',
        'apellido_entrega',
        'dni_entrega',
        'es_personal_entrega',
        'sector_entrega',
        'fecha_devolucion',
        'nombre_devolucion',
        'apellido_devolucion',
        'dni_devolucion',
        'es_personal_devolucion',
        'sector_devolucion',
        'agente_recibe',
    )
    list_filter = (
        'numero',
        'es_personal_entrega',
        'es_personal_devolucion',
        'fecha_entrega',
        'fecha_devolucion',
        'puesto_entrega',
        'puesto_recibe',
    )
    search_fields = (
        'nombre_entrega',
        'apellido_entrega',
        'dni_entrega',
        'sector_entrega',
        'nombre_devolucion',
        'apellido_devolucion',
        'dni_devolucion',
        'sector_devolucion',
    )
    ordering = ('-fecha_entrega',)


@admin.register(Auto)
class AutoAdmin(admin.ModelAdmin):
    list_display = ('numero', 'marca', 'modelo', 'patente', 'activo')
    list_filter = ('activo', 'marca')
    search_fields = ('marca', 'modelo', 'patente')
    ordering = ('numero',)


@admin.register(Chofer)
class ChoferAdmin(admin.ModelAdmin):
    list_display = ('nombre_completo', 'autorizado', 'destino_libre', 'activo')
    list_filter = ('destino_libre', 'activo')
    search_fields = ('nombre_completo', 'autorizado__legajo', 'autorizado__dni')
    ordering = ('nombre_completo',)


@admin.register(RegistroAutomotor)
class RegistroAutomotorAdmin(admin.ModelAdmin):
    list_display = (
        'fecha_salida',
        'auto',
        'chofer_salida',
        'destino',
        'agente_entrega',
        'fecha_devolucion',
        'chofer_devolucion',
        'llave_devuelta',
        'agente_recibe',
    )
    list_filter = (
        'llave_devuelta',
        'fecha_salida',
        'fecha_devolucion',
        'auto',
        'puesto_entrega',
    )
    search_fields = (
        'auto__marca',
        'auto__modelo',
        'auto__patente',
        'chofer_salida__nombre_completo',
        'destino',
    )
    ordering = ('-fecha_salida',)