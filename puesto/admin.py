from django.contrib import admin
from django.utils.html import format_html
from .models import (
    Autorizado, Llave, Oficina, RegistroAutomotor, RegistroBicicletero,
    RegistroMovimiento, ReporteLlave, RevisionReporteLlave, Usuario,
)

# Registramos tus modelos para que aparezcan en el panel
admin.site.register(Usuario)
admin.site.register(Oficina)
admin.site.register(Autorizado)
admin.site.register(Llave)


class HistorialAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.es_admin

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.es_admin

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.es_admin


@admin.register(RegistroMovimiento)
class RegistroMovimientoAdmin(HistorialAdmin):
    list_display = (
        'fecha_hora_retiro', 'codigo_llave', 'sector', 'persona_retiro',
        'legajo_retiro', 'agente_entrega_nombre', 'fecha_hora_devolucion',
        'persona_devolucion', 'legajo_devolucion', 'agente_recibe_nombre',
    )
    list_filter = (
        'fecha_retiro', 'fecha_devolucion',
        'llave__oficina__edificio', 'llave__oficina',
    )
    search_fields = (
        'llave__codigo_nfc', 'llave__oficina__nombre',
        'llave__oficina__edificio__nombre',
        'autorizado__nombre_completo', 'autorizado__legajo',
        'autorizado__dni', 'autorizado_devolucion__nombre_completo',
        'autorizado_devolucion__legajo',
    )
    date_hierarchy = 'fecha_retiro'

    @admin.display(description='Fecha y hora de retiro', ordering='fecha_retiro')
    def fecha_hora_retiro(self, obj):
        return obj.fecha_retiro

    @admin.display(description='Código de llave', ordering='llave__codigo_nfc')
    def codigo_llave(self, obj):
        return obj.llave.codigo_nfc

    @admin.display(
        description='Sector',
        ordering='llave__oficina__nombre',
    )
    def sector(self, obj):
        oficina = obj.llave.oficina
        return format_html(
            '{}<br><small>{}</small>',
            oficina.nombre,
            oficina.edificio.nombre,
        )

    @admin.display(description='Retiró')
    def persona_retiro(self, obj):
        nombre = obj.autorizado.nombre_completo
        if obj.autorizado.tipo == 'MAESTRANZA':
            return f'{nombre} (Maestranza)'
        return nombre

    @admin.display(description='Legajo de quien retiró')
    def legajo_retiro(self, obj):
        return obj.autorizado.legajo or 'No registrado'

    @admin.display(description='Agente que entregó')
    def agente_entrega_nombre(self, obj):
        return obj.agente_entrega.get_full_name() if obj.agente_entrega else '—'

    @admin.display(
        description='Fecha y hora de devolución',
        ordering='fecha_devolucion',
    )
    def fecha_hora_devolucion(self, obj):
        return obj.fecha_devolucion

    @admin.display(description='Devuelta por')
    def persona_devolucion(self, obj):
        if not obj.autorizado_devolucion:
            return 'En uso' if not obj.fecha_devolucion else 'No registrado'
        nombre = obj.autorizado_devolucion.nombre_completo
        if obj.autorizado_devolucion.tipo == 'MAESTRANZA':
            return f'{nombre} (Maestranza)'
        return nombre

    @admin.display(description='Legajo de quien devolvió')
    def legajo_devolucion(self, obj):
        if obj.autorizado_devolucion:
            return obj.autorizado_devolucion.legajo or 'No registrado'
        return '—' if not obj.fecha_devolucion else 'No registrado'

    @admin.display(description='Agente que recibió')
    def agente_recibe_nombre(self, obj):
        return obj.agente_recibe.get_full_name() if obj.agente_recibe else '—'


@admin.register(ReporteLlave)
class ReporteLlaveAdmin(HistorialAdmin):
    list_display = (
        'fecha_reporte', 'reportante_nombre', 'codigo_llave', 'sector',
        'motivo', 'estado_revision', 'fecha_cierre', 'cerrado_por',
        'motivo_cierre',
    )
    list_filter = (
        'fecha_reporte', 'fecha_cierre',
        'llave__oficina__edificio', 'llave__oficina',
    )
    search_fields = (
        'reportante_nombre', 'llave__codigo_nfc',
        'llave__oficina__nombre', 'llave__oficina__edificio__nombre',
        'motivo', 'revisiones__revisor_nombre',
        'revisiones__comentario', 'motivo_cierre',
    )
    date_hierarchy = 'fecha_reporte'

    @admin.display(description='Seguimiento')
    def estado_revision(self, obj):
        return 'Visto' if obj.revisiones.exists() else 'Pendiente'

    @admin.display(description='Código de llave', ordering='llave__codigo_nfc')
    def codigo_llave(self, obj):
        return obj.llave.codigo_nfc

    @admin.display(
        description='Sector',
        ordering='llave__oficina__nombre',
    )
    def sector(self, obj):
        oficina = obj.llave.oficina
        return format_html(
            '{}<br><small>{}</small>',
            oficina.nombre,
            oficina.edificio.nombre,
        )


@admin.register(RevisionReporteLlave)
class RevisionReporteLlaveAdmin(HistorialAdmin):
    list_display = (
        'fecha_revision', 'reporte', 'revisor_nombre', 'comentario',
    )
    list_filter = ('fecha_revision',)
    search_fields = (
        'revisor_nombre', 'comentario', 'reporte__llave__codigo_nfc',
        'reporte__motivo',
    )
    date_hierarchy = 'fecha_revision'


@admin.register(RegistroBicicletero)
class RegistroBicicleteroAdmin(HistorialAdmin):
    list_display = (
        'fecha_entrega', 'numero', 'persona_retiro', 'dni_entrega',
        'personal_sector_entrega', 'agente_entrega_nombre',
        'fecha_devolucion', 'persona_devolucion', 'dni_devolucion',
        'personal_sector_devolucion', 'agente_recibe_nombre',
    )
    list_filter = ('numero', 'fecha_entrega', 'fecha_devolucion')
    search_fields = (
        'nombre_entrega', 'apellido_entrega', 'dni_entrega',
        'nombre_devolucion', 'apellido_devolucion', 'dni_devolucion',
    )
    date_hierarchy = 'fecha_entrega'

    @admin.display(description='Quién retiró')
    def persona_retiro(self, obj):
        return f'{obj.nombre_entrega} {obj.apellido_entrega}'.strip()

    @admin.display(description='Personal / sector')
    def personal_sector_entrega(self, obj):
        if obj.es_personal_entrega:
            return f'Sí — {obj.sector_entrega}' if obj.sector_entrega else 'Sí'
        return 'No'

    @admin.display(description='Agente que entregó')
    def agente_entrega_nombre(self, obj):
        return obj.agente_entrega.get_full_name() if obj.agente_entrega else '—'

    @admin.display(description='Quién devolvió')
    def persona_devolucion(self, obj):
        nombre = f'{obj.nombre_devolucion} {obj.apellido_devolucion}'.strip()
        return nombre or 'No registrado'

    @admin.display(description='Personal / sector')
    def personal_sector_devolucion(self, obj):
        if obj.es_personal_devolucion is True:
            return f'Sí — {obj.sector_devolucion}' if obj.sector_devolucion else 'Sí'
        if obj.es_personal_devolucion is False:
            return 'No'
        return '—'

    @admin.display(description='Agente que recibió')
    def agente_recibe_nombre(self, obj):
        return obj.agente_recibe.get_full_name() if obj.agente_recibe else '—'


@admin.register(RegistroAutomotor)
class RegistroAutomotorAdmin(HistorialAdmin):
    list_display = (
        'fecha_salida', 'auto', 'chofer_salida', 'destino',
        'fecha_devolucion', 'chofer_devolucion', 'llave_devuelta',
    )
    list_filter = ('auto', 'llave_devuelta', 'fecha_salida', 'fecha_devolucion')
    search_fields = (
        'auto__marca', 'auto__modelo', 'auto__patente',
        'chofer_salida__nombre_completo',
        'chofer_devolucion__nombre_completo', 'destino',
    )
    date_hierarchy = 'fecha_salida'