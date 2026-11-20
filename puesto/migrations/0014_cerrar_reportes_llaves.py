import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


MOTIVO_CIERRE_MIGRACION = 'Llave ya estaba disponible al actualizar el sistema'


def cerrar_reportes_de_llaves_disponibles(apps, schema_editor):
    ReporteLlave = apps.get_model('puesto', 'ReporteLlave')
    db_alias = schema_editor.connection.alias
    ReporteLlave.objects.using(db_alias).filter(
        fecha_cierre__isnull=True,
        llave__estado='Disponible',
    ).update(
        fecha_cierre=django.utils.timezone.now(),
        motivo_cierre=MOTIVO_CIERRE_MIGRACION,
    )


def reabrir_reportes_migrados(apps, schema_editor):
    ReporteLlave = apps.get_model('puesto', 'ReporteLlave')
    db_alias = schema_editor.connection.alias
    ReporteLlave.objects.using(db_alias).filter(
        motivo_cierre=MOTIVO_CIERRE_MIGRACION,
    ).update(fecha_cierre=None, motivo_cierre='')


class Migration(migrations.Migration):

    dependencies = [
        ('puesto', '0013_revisionreportellave'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='reportellave',
            name='fecha_cierre',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='reportellave',
            name='motivo_cierre',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='reportellave',
            name='cerrado_por',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='reportes_llave_cerrados',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(
            cerrar_reportes_de_llaves_disponibles,
            reabrir_reportes_migrados,
        ),
    ]
