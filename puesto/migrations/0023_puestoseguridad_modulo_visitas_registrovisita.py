from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('puesto', '0022_puestoseguridad_modulo_actas'),
    ]

    operations = [
        migrations.AddField(
            model_name='puestoseguridad',
            name='modulo_visitas',
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name='RegistroVisita',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=100)),
                ('apellido', models.CharField(max_length=100)),
                ('dni', models.CharField(max_length=20)),
                ('destino', models.CharField(max_length=250)),
                ('autoriza_nombre', models.CharField(max_length=150)),
                ('autoriza_legajo', models.CharField(max_length=50)),
                ('fecha_ingreso', models.DateTimeField(auto_now_add=True)),
                ('fecha_salida', models.DateTimeField(blank=True, null=True)),
                ('agente_ingreso', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='ingresos_visitas_registrados', to=settings.AUTH_USER_MODEL)),
                ('agente_salida', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='salidas_visitas_registradas', to=settings.AUTH_USER_MODEL)),
                ('puesto_ingreso', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='visitas_ingresadas', to='puesto.puestoseguridad')),
                ('puesto_salida', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='visitas_retiradas', to='puesto.puestoseguridad')),
            ],
            options={'ordering': ['-fecha_ingreso']},
        ),
    ]
