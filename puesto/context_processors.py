from .models import PuestoSeguridad


def selector_puestos(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}

    puesto_id = request.session.get('puesto_id')
    puesto_actual = None
    if puesto_id:
        try:
            puesto_actual = PuestoSeguridad.objects.filter(
                pk=int(puesto_id)
            ).first()
        except (TypeError, ValueError):
            puesto_actual = None

    if user.es_admin:
        actas_habilitado = True
        llaves_habilitado = True
        bicicletero_habilitado = True
        control_automotor_habilitado = True
        visitas_habilitado = True
        fajas_habilitado = True
    elif puesto_actual is not None:
        actas_habilitado = puesto_actual.modulo_actas
        llaves_habilitado = puesto_actual.modulo_llaves
        bicicletero_habilitado = puesto_actual.modulo_bicicletero
        control_automotor_habilitado = puesto_actual.modulo_automotor
        visitas_habilitado = puesto_actual.modulo_visitas
        fajas_habilitado = puesto_actual.modulo_fajas
    elif user.es_jefatura_operativa:
        actas_habilitado = PuestoSeguridad.objects.filter(
            modulo_actas=True
        ).exists()
        llaves_habilitado = PuestoSeguridad.objects.filter(
            modulo_llaves=True
        ).exists()
        bicicletero_habilitado = PuestoSeguridad.objects.filter(
            modulo_bicicletero=True
        ).exists()
        control_automotor_habilitado = PuestoSeguridad.objects.filter(
            modulo_automotor=True
        ).exists()
        visitas_habilitado = PuestoSeguridad.objects.filter(
            modulo_visitas=True
        ).exists()
        fajas_habilitado = PuestoSeguridad.objects.filter(
            modulo_fajas=True
        ).exists()
    else:
        actas_habilitado = False
        llaves_habilitado = False
        bicicletero_habilitado = False
        control_automotor_habilitado = False
        visitas_habilitado = False
        fajas_habilitado = False

    return {
        'puestos_sidebar': PuestoSeguridad.objects.select_related(
            'edificio'
        ).order_by('edificio__nombre', 'nombre'),
        'puesto_sidebar_actual': puesto_actual,
        'actas_habilitado': actas_habilitado,
        'llaves_habilitado': llaves_habilitado,
        'bicicletero_habilitado': bicicletero_habilitado,
        'control_automotor_habilitado': control_automotor_habilitado,
        'visitas_habilitado': visitas_habilitado,
        'fajas_habilitado': fajas_habilitado,
    }
