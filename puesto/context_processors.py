from .models import PuestoSeguridad


def selector_puestos(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated or not user.es_jefatura_operativa:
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

    return {
        'puestos_sidebar': PuestoSeguridad.objects.select_related(
            'edificio'
        ).order_by('edificio__nombre', 'nombre'),
        'puesto_sidebar_actual': puesto_actual,
    }
