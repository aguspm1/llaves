from django.db import migrations


PISOS_POR_PREFIJO = (
    ('EC-2', 'Segundo subsuelo'),
    ('EC-1', 'Primer subsuelo'),
    ('EC0', 'Planta baja'),
    ('EC1', 'Entrepiso'),
    ('EC2', 'Primer piso'),
    ('EC3', 'Segundo piso'),
    ('EC4', 'Tercer piso'),
    ('EC5', 'Terraza / Azotea'),
)


def asignar_pisos(apps, schema_editor):
    Edificio = apps.get_model('puesto', 'Edificio')
    Oficina = apps.get_model('puesto', 'Oficina')
    Llave = apps.get_model('puesto', 'Llave')
    Autorizado = apps.get_model('puesto', 'Autorizado')

    edificio = Edificio.objects.filter(
        nombre='Espacio Cultural Alsina 1835'
    ).first()
    if not edificio:
        return

    pisos_por_oficina = {}
    for llave in Llave.objects.filter(oficina__edificio_id=edificio.pk).only(
        'pk', 'codigo_nfc', 'oficina_id'
    ):
        codigo = llave.codigo_nfc.upper()
        piso = next(
            (
                etiqueta
                for prefijo, etiqueta in PISOS_POR_PREFIJO
                if codigo.startswith(prefijo)
            ),
            None,
        )
        if piso:
            pisos_por_oficina.setdefault(llave.oficina_id, {}).setdefault(
                piso, []
            ).append(llave.pk)

    orden_pisos = {
        etiqueta: orden
        for orden, (_, etiqueta) in enumerate(PISOS_POR_PREFIJO)
    }

    for oficina_id, llaves_por_piso in pisos_por_oficina.items():
        oficina = Oficina.objects.get(pk=oficina_id)
        pisos = sorted(llaves_por_piso, key=orden_pisos.__getitem__)
        if len(pisos) > 1 and Autorizado.objects.filter(
            oficina_id=oficina_id
        ).exists():
            raise RuntimeError(
                'Hay autorizados asignados a una oficina del Espacio Cultural '
                'que reúne llaves de varios pisos; deben reasignarse antes de '
                'separar esa oficina.'
            )

        oficina.piso = pisos[0]
        oficina.save(update_fields=['piso'])

        for piso in pisos[1:]:
            oficina_piso, _ = Oficina.objects.get_or_create(
                nombre=oficina.nombre,
                edificio_id=oficina.edificio_id,
                piso=piso,
                defaults={'activo': oficina.activo},
            )
            Llave.objects.filter(
                pk__in=llaves_por_piso[piso]
            ).update(oficina_id=oficina_piso.pk)


class Migration(migrations.Migration):

    dependencies = [
        ('puesto', '0025_alter_usuario_departamento'),
    ]

    operations = [
        migrations.RunPython(asignar_pisos),
    ]
