from django.urls import path
from django.contrib.auth.views import LoginView, LogoutView
from . import views

urlpatterns = [
    path('login/', LoginView.as_view(template_name='puesto/login.html'), name='login'),
    path('logout/', LogoutView.as_view(next_page='login'), name='logout'),
    # Dashboard y Selección de Puesto
    path('', views.dashboard_guardia, name='dashboard'),
    path('seleccionar-puesto/', views.seleccionar_puesto, name='seleccionar_puesto'),
    path('bicicletero/', views.bicicletero, name='bicicletero'),
    path('historial-bicicletero/', views.historial_bicicletero, name='historial_bicicletero'),
    path('historial-automotor/', views.historial_automotor, name='historial_automotor'),
    path('control-automotor/', views.control_automotor, name='control_automotor'),
    path('control-visitas/', views.control_visitas, name='control_visitas'),
    path('planilla-fajas/', views.planilla_fajas, name='planilla_fajas'),
    path('reporte-fajas/', views.reporte_fajas, name='reporte_fajas'),
    path(
        'reporte-fajas/exportar-pdf/',
        views.exportar_reporte_fajas_pdf,
        name='exportar_reporte_fajas_pdf',
    ),
    path('historial-visitas/', views.historial_visitas, name='historial_visitas'),
    path(
        'historial-visitas/exportar-pdf/',
        views.exportar_historial_visitas_pdf,
        name='exportar_historial_visitas_pdf',
    ),
    path(
        'historial-bicicletero/exportar-pdf/',
        views.exportar_historial_bicicletero_pdf,
        name='exportar_historial_bicicletero_pdf',
    ),
    path(
        'historial-bicicletero/exportar-excel/',
        views.exportar_historial_bicicletero_excel,
        name='exportar_historial_bicicletero_excel',
    ),
    path(
        'historial-automotor/exportar-pdf/',
        views.exportar_historial_automotor_pdf,
        name='exportar_historial_automotor_pdf',
    ),
    path(
        'historial-automotor/exportar-excel/',
        views.exportar_historial_automotor_excel,
        name='exportar_historial_automotor_excel',
    ),
    
    # API para NFC
    path('api/procesar-nfc/', views.procesar_nfc, name='procesar_nfc'),
    path('api/buscar-autorizado/', views.buscar_autorizado, name='buscar_autorizado'),
    path('api/confirmar-retiro/', views.confirmar_retiro, name='confirmar_retiro'),
    path(
        'llaves/<int:llave_id>/reportar/',
        views.reportar_llave,
        name='reportar_llave',
    ),
    path('reportes-llaves/', views.reportes_llaves, name='reportes_llaves'),
    path(
        'historial-reportes-llaves/',
        views.historial_reportes_llaves,
        name='historial_reportes_llaves',
    ),
    path('actas/hallazgo/', views.actas_hallazgo, name='actas_hallazgo'),
    path(
        'actas/violacion-fajas/',
        views.actas_violacion_fajas,
        name='actas_violacion_fajas',
    ),
    path(
        'actas/violacion-fajas/<int:faja_id>/pdf/',
        views.acta_violacion_faja_pdf,
        name='acta_violacion_faja_pdf',
    ),
    path(
        'actas/hallazgo/<int:acta_id>/pdf/',
        views.acta_hallazgo_pdf,
        name='acta_hallazgo_pdf',
    ),
    
    # Gestión de Usuarios (Admin)
    path('registrar-usuario/', views.registrar_usuario, name='registrar_usuario'),
    
    # Gestión de Autorizados (Admin)
    path('autorizados/', views.gestion_autorizados, name='gestion_autorizados'),
    path('autorizados/archivar/<int:autorizado_id>/', views.archivar_autorizado, name='archivar_autorizado'),
    
    # Historial (Admin y Agentes de Seguridad)
    path('historial/', views.historial, name='historial'),
    path('exportar-pdf/', views.exportar_historial_pdf, name='exportar_pdf'),
    path('exportar-excel/', views.exportar_historial_excel, name='exportar_excel'),

    path('configuracion/', views.configuracion_sistema, name='configuracion_sistema'),
    path('autorizados/editar/<int:id>/', views.editar_autorizado, name='editar_autorizado'),
    path('configuracion/oficina/editar/<int:id>/', views.editar_oficina, name='editar_oficina'),
    path('configuracion/edificio/editar/<int:id>/', views.editar_edificio, name='editar_edificio'),
    path('configuracion/puesto/editar/<int:id>/', views.editar_puesto, name='editar_puesto'),
    path('configuracion/llave/editar/<int:id>/', views.editar_llave, name='editar_llave'),
    path(
        'configuracion/auto/editar/<int:id>/',
        views.editar_auto_configuracion,
        name='editar_auto_configuracion',
    ),
    path('usuarios/editar/<int:id>/', views.editar_usuario, name='editar_usuario'),
    path('usuarios/archivar/<int:user_id>/', views.archivar_usuario, name='archivar_usuario'),
    path('configuracion/autorizado/eliminar/<int:id>/', views.eliminar_autorizado, name='eliminar_autorizado'),
    path('configuracion/puesto/eliminar/<int:id>/', views.eliminar_puesto, name='eliminar_puesto'),
    path('configuracion/llave/eliminar/<int:id>/', views.eliminar_llave, name='eliminar_llave'),
    path('configuracion/oficina/archivar/<int:oficina_id>/', views.archivar_oficina, name='archivar_oficina'),
    path('configuracion/llave/archivar/<int:llave_id>/', views.archivar_llave, name='archivar_llave'),
    path('configuracion/edificio/editar/<int:id>/', views.editar_edificio, name='editar_edificio'),
    path('configuracion/edificio/eliminar/<int:id>/', views.eliminar_edificio, name='eliminar_edificio'),


    ]   