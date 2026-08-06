from django.urls import path
from django.contrib.auth.views import LoginView, LogoutView
from . import views

urlpatterns = [
    path('login/', LoginView.as_view(template_name='puesto/login.html'), name='login'),
    path('logout/', LogoutView.as_view(next_page='login'), name='logout'),
    # Dashboard y Selección de Puesto
    path('', views.dashboard_guardia, name='dashboard'),
    path('seleccionar-puesto/', views.seleccionar_puesto, name='seleccionar_puesto'),
    
    # API para NFC
    path('api/procesar-nfc/', views.procesar_nfc, name='procesar_nfc'),
    path('api/buscar-autorizado/', views.buscar_autorizado, name='buscar_autorizado'),
    path('api/confirmar-retiro/', views.confirmar_retiro, name='confirmar_retiro'),
    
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
    path('usuarios/editar/<int:id>/', views.editar_usuario, name='editar_usuario'),
    path('usuarios/archivar/<int:user_id>/', views.archivar_usuario, name='archivar_usuario'),
    path('configuracion/autorizado/eliminar/<int:id>/', views.eliminar_autorizado, name='eliminar_autorizado'),
    path('configuracion/puesto/eliminar/<int:id>/', views.eliminar_puesto, name='eliminar_puesto'),
    path('configuracion/llave/eliminar/<int:id>/', views.eliminar_llave, name='eliminar_llave'),
]

    