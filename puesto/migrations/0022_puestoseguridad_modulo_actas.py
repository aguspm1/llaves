from django.db import migrations, models


def habilitar_actas_existentes(apps, schema_editor):
    PuestoSeguridad = apps.get_model('puesto', 'PuestoSeguridad')
    PuestoSeguridad.objects.all().update(modulo_actas=True)


class Migration(migrations.Migration):

    dependencies = [
        ('puesto', '0021_actahallazgo'),
    ]

    operations = [
        migrations.AddField(
            model_name='puestoseguridad',
            name='modulo_actas',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(
            habilitar_actas_existentes,
            migrations.RunPython.noop,
        ),
    ]
