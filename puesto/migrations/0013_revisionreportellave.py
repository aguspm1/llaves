import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def migrar_revision_actual(apps, schema_editor):
    ReporteLlave = apps.get_model('puesto', 'ReporteLlave')
    RevisionReporteLlave = apps.get_model('puesto', 'RevisionReporteLlave')
    db_alias = schema_editor.connection.alias

    reportes = ReporteLlave.objects.using(db_alias).select_related(
        'visto_por'
    )
    for reporte in reportes.iterator():
        comentario = (reporte.comentario or '').strip()
        if not (reporte.visto or reporte.fecha_visto or comentario):
            continue

        revisor = reporte.visto_por
        if revisor:
            nombre = ' '.join(
                parte for parte in (revisor.first_name, revisor.last_name)
                if parte
            ).strip() or revisor.dni
        else:
            nombre = 'Jefatura'

        RevisionReporteLlave.objects.using(db_alias).create(
            reporte_id=reporte.pk,
            revisor_id=reporte.visto_por_id,
            revisor_nombre=nombre,
            fecha_revision=reporte.fecha_visto or reporte.fecha_reporte,
            comentario=reporte.comentario or '',
        )


def restaurar_revision_actual(apps, schema_editor):
    ReporteLlave = apps.get_model('puesto', 'ReporteLlave')
    RevisionReporteLlave = apps.get_model('puesto', 'RevisionReporteLlave')
    db_alias = schema_editor.connection.alias

    for reporte in ReporteLlave.objects.using(db_alias).iterator():
        revision = RevisionReporteLlave.objects.using(db_alias).filter(
            reporte_id=reporte.pk
        ).order_by('-fecha_revision', '-pk').first()
        if revision:
            ReporteLlave.objects.using(db_alias).filter(pk=reporte.pk).update(
                visto=True,
                visto_por_id=revision.revisor_id,
                fecha_visto=revision.fecha_revision,
                comentario=revision.comentario,
            )


class Migration(migrations.Migration):

    dependencies = [
        ('puesto', '0012_reportellave_motivo'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='RevisionReporteLlave',
            fields=[
                (
                    'id',
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                ('revisor_nombre', models.CharField(max_length=150)),
                (
                    'fecha_revision',
                    models.DateTimeField(
                        default=django.utils.timezone.now,
                        editable=False,
                    ),
                ),
                ('comentario', models.TextField(blank=True)),
                (
                    'reporte',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='revisiones',
                        to='puesto.reportellave',
                    ),
                ),
                (
                    'revisor',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='revisiones_reportes_llave',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'verbose_name': 'revisión de reporte de llave',
                'verbose_name_plural': 'revisiones de reportes de llaves',
                'ordering': ['fecha_revision'],
            },
        ),
        migrations.RunPython(
            migrar_revision_actual,
            restaurar_revision_actual,
        ),
        migrations.RemoveField(
            model_name='reportellave',
            name='comentario',
        ),
        migrations.RemoveField(
            model_name='reportellave',
            name='fecha_visto',
        ),
        migrations.RemoveField(
            model_name='reportellave',
            name='visto',
        ),
        migrations.RemoveField(
            model_name='reportellave',
            name='visto_por',
        ),
    ]
