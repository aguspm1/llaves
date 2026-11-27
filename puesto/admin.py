from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Auto,
    Autorizado,
    Chofer,
    Edificio,
    Llave,
    Oficina,
    PuestoSeguridad,
    RegistroAutomotor,
    RegistroBicicletero,
    RegistroMovimiento,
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
    )
    list_filter = (
        'edificio',
        'modulo_llaves',
        'modulo_bicicletero',
        'modulo_automotor',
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


@admin.register(RegistroMovimiento)
class RegistroMovimientoAdmin(admin.ModelAdmin):
    list_display = (
        'fecha_retiro',
        'codigo_llave',
        'oficina_llave',
        'autorizado',
        'agente_entrega',
        'puesto_entrega',
        'fecha_devolucion',
        'agente_recibe',
        'puesto_recibe',
    )
    list_filter = (
        'fecha_retiro',
        'fecha_devolucion',
        'llave__oficina__edificio',
        'puesto_entrega',
    )
    search_fields = (
        'llave__codigo_nfc',
        'llave__oficina__nombre',
        'autorizado__nombre_completo',
        'autorizado__legajo',
        'agente_entrega__dni',
        'agente_entrega__first_name',
        'agente_entrega__last_name',
    )
    ordering = ('-fecha_retiro',)

    @admin.display(description='Código de llave', ordering='llave__codigo_nfc')
    def codigo_llave(self, obj):
        return obj.llave.codigo_nfc

    @admin.display(description='Oficina', ordering='llave__oficina__nombre')
    def oficina_llave(self, obj):
        return obj.llave.oficina.nombre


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
        'agente_recibe',
    )
    list_filter = (
        'numero',
        'es_personal_entrega',
        'fecha_entrega',
        'fecha_devolucion',
        'puesto_entrega',
    )
    search_fields = (
        'nombre_entrega',
        'apellido_entrega',
        'dni_entrega',
        'sector_entrega',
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