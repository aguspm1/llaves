from django.db import migrations, models


def convertir_motivos(apps, schema_editor):
    ReporteLlave = apps.get_model('puesto', 'ReporteLlave')
    motivos = {
        'NO_DEVUELTA': 'Aún no devuelta',
        'ROTURA': 'Rotura',
        'PERDIDA': 'Pérdida',
    }
    for codigo, motivo in motivos.items():
        ReporteLlave.objects.filter(motivo=codigo).update(motivo=motivo)


def restaurar_tipos(apps, schema_editor):
    ReporteLlave = apps.get_model('puesto', 'ReporteLlave')
    tipos = {
        'Aún no devuelta': 'NO_DEVUELTA',
        'Rotura': 'ROTURA',
        'Pérdida': 'PERDIDA',
    }
    for motivo, codigo in tipos.items():
        ReporteLlave.objects.filter(motivo=motivo).update(motivo=codigo)


class Migration(migrations.Migration):

    dependencies = [
        ('puesto', '0011_reportellave'),
    ]

    operations = [
        migrations.RenameField(
            model_name='reportellave',
            old_name='tipo',
            new_name='motivo',
        ),
        migrations.AlterField(
            model_name='reportellave',
            name='motivo',
            field=models.TextField(),
        ),
        migrations.RunPython(convertir_motivos, restaurar_tipos),
    ]
