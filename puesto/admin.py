from django.contrib import admin
from .models import (
    Autorizado, Llave, Oficina, RegistroAutomotor, RegistroBicicletero,
    RegistroMovimiento, Usuario,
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
        'fecha_retiro', 'llave', 'autorizado', 'agente_entrega',
        'fecha_devolucion', 'autorizado_devolucion', 'agente_recibe',
    )
    list_filter = ('fecha_retiro', 'fecha_devolucion', 'llave__oficina')
    search_fields = (
        'llave__codigo_nfc', 'llave__oficina__nombre',
        'autorizado__nombre_completo', 'autorizado__legajo',
        'autorizado__dni', 'autorizado_devolucion__nombre_completo',
    )
    date_hierarchy = 'fecha_retiro'


@admin.register(RegistroBicicletero)
class RegistroBicicleteroAdmin(HistorialAdmin):
    list_display = (
        'fecha_entrega', 'numero', 'nombre_entrega', 'apellido_entrega',
        'fecha_devolucion', 'agente_entrega', 'agente_recibe',
    )
    list_filter = ('numero', 'fecha_entrega', 'fecha_devolucion')
    search_fields = (
        'nombre_entrega', 'apellido_entrega', 'dni_entrega',
        'nombre_devolucion', 'apellido_devolucion', 'dni_devolucion',
    )
    date_hierarchy = 'fecha_entrega'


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