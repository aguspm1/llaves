import json
from io import BytesIO

from openpyxl import load_workbook
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .forms import AutorizadoForm
from .models import (
    Auto, Autorizado, Chofer, RegistroAutomotor, RegistroBicicletero,
    RegistroMovimiento, Usuario, PuestoSeguridad, Edificio, Oficina, Llave,
)


class ApiNfcTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_user(
            dni='12345678',
            first_name='Test',
            last_name='User',
            password='12345678',
        )

    def test_procesar_nfc_invalid_json_returns_error_response(self):
        self.client.force_login(self.user)

        response = self.client.post(
            '/api/procesar-nfc/',
            data='not-json',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {'status': 'error', 'mensaje': 'Formato JSON inválido'}
        )

    def test_procesar_nfc_without_code_returns_clear_error(self):
        self.client.force_login(self.user)

        response = self.client.post(
            '/api/procesar-nfc/',
            data='{}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {'status': 'error', 'mensaje': 'Ingrese un código NFC válido'}
        )

    def test_archivar_usuario_requires_post(self):
        admin = Usuario.objects.create_user(
            dni='admin01',
            first_name='Admin',
            last_name='User',
            password='admin01',
            es_admin=True,
            is_staff=True,
        )
        usuario = Usuario.objects.create_user(
            dni='user02',
            first_name='User',
            last_name='Two',
            password='user02',
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('archivar_usuario', args=[usuario.id]))

        self.assertEqual(response.status_code, 405)
        usuario.refresh_from_db()
        self.assertTrue(usuario.is_active)

    def test_archivar_autorizado_requires_post(self):
        admin = Usuario.objects.create_user(
            dni='admin02',
            first_name='Admin',
            last_name='User',
            password='admin02',
            es_admin=True,
            is_staff=True,
        )
        autorizado = Autorizado.objects.create(nombre_completo='Test Autorizado', tipo='PERSONAL', activo=True)
        self.client.force_login(admin)

        response = self.client.get(reverse('archivar_autorizado', args=[autorizado.id]))

        self.assertEqual(response.status_code, 405)
        autorizado.refresh_from_db()
        self.assertTrue(autorizado.activo)

    def test_user_creation_shows_success_message(self):
        admin = Usuario.objects.create_user(
            dni='admin03',
            first_name='Admin',
            last_name='User',
            password='admin03',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse('registrar_usuario'),
            {
                'rol': 'AGENTE',
                'dni': '55555555',
                'first_name': 'Ana',
                'last_name': 'Pérez',
                'legajo': 'L-100',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'division': 'SEGURIDAD_MANANA',
            },
            follow=True,
        )

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any(msg.message == 'Usuario creado correctamente.' for msg in messages))

    def test_user_registration_form_exposes_hierarchy_choices(self):
        admin = Usuario.objects.create_user(
            dni='hierarchy-form-admin',
            first_name='Admin',
            last_name='User',
            password='hierarchy-form-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('registrar_usuario'))

        self.assertContains(response, 'Cargo jerárquico')
        self.assertContains(response, 'Subdirector/a')
        self.assertContains(response, 'Seguridad — Turnos Especiales')
        self.assertContains(response, 'Jefe de división — Turnos especiales noche')

    def test_registration_page_shows_subdirector_hierarchy(self):
        admin = Usuario.objects.create_user(
            dni='hierarchy-tree-admin',
            first_name='Admin',
            last_name='User',
            password='hierarchy-tree-admin',
            es_admin=True,
            is_staff=True,
        )
        subdirectora = Usuario.objects.create_user(
            dni='subdirectora',
            first_name='Sonia',
            last_name='Subdirectora',
            password='subdirectora',
            nivel_jerarquico='SUBDIRECTOR',
        )
        jefa_seguridad = Usuario.objects.create_user(
            dni='jefa-seguridad',
            first_name='Julia',
            last_name='Seguridad',
            password='jefa-seguridad',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        jefa_especiales = Usuario.objects.create_user(
            dni='jefa-especiales',
            first_name='Elena',
            last_name='Especiales',
            password='jefa-especiales',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='TURNOS_ESPECIALES',
        )
        jefa_division = Usuario.objects.create_user(
            dni='jefa-manana',
            first_name='María',
            last_name='Mañana',
            password='jefa-manana',
            nivel_jerarquico='JEFE_DIVISION',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
        )
        agente = Usuario.objects.create_user(
            dni='agente-manana',
            first_name='Ana',
            last_name='Agente',
            password='agente-manana',
            nivel_jerarquico='AGENTE',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('registrar_usuario'))

        organigrama = response.context['organigrama']
        self.assertContains(response, 'Subdirección')
        self.assertContains(response, subdirectora.get_full_name())
        self.assertContains(response, jefa_seguridad.get_full_name())
        self.assertContains(response, jefa_especiales.get_full_name())
        self.assertEqual(len(organigrama['departamentos'][0]['divisiones']), 4)
        self.assertEqual(len(organigrama['departamentos'][1]['divisiones']), 2)
        self.assertEqual(
            organigrama['departamentos'][0]['divisiones'][0]['jefaturas'],
            [jefa_division],
        )
        self.assertEqual(
            organigrama['departamentos'][0]['divisiones'][0]['agentes'],
            [agente],
        )

    def test_turno_choices_include_special_shifts(self):
        turnos = dict(Usuario.TURNO_CHOICES)
        self.assertIn('NOCHE_1', turnos)
        self.assertIn('NOCHE_2', turnos)
        self.assertIn('ESPECIAL_DIURNO', turnos)
        self.assertIn('ESPECIAL_TARDE', turnos)
        self.assertIn('ESPECIAL_NOCTURNO', turnos)

    def test_dashboard_shows_active_security_post_context(self):
        edificio = Edificio.objects.create(nombre='Edificio Norte')
        puesto = PuestoSeguridad.objects.create(nombre='Recepción Norte', edificio=edificio)
        self.client.force_login(self.user)
        session = self.client.session
        session['puesto_id'] = puesto.id
        session.save()

        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Recepción Norte')
        self.assertContains(response, 'Edificio Norte')

    def test_archivar_oficina_marks_it_inactive(self):
        admin = Usuario.objects.create_user(
            dni='admin04',
            first_name='Admin',
            last_name='User',
            password='admin04',
            es_admin=True,
            is_staff=True,
        )
        edificio = Edificio.objects.create(nombre='Edificio Oeste')
        oficina = Oficina.objects.create(nombre='Oficina 200', edificio=edificio, activo=True)
        self.client.force_login(admin)

        response = self.client.post(reverse('archivar_oficina', args=[oficina.id]))

        self.assertRedirects(response, reverse('configuracion_sistema'))
        oficina.refresh_from_db()
        self.assertFalse(oficina.activo)

    def test_archivar_llave_marks_it_inactive(self):
        admin = Usuario.objects.create_user(
            dni='admin05',
            first_name='Admin',
            last_name='User',
            password='admin05',
            es_admin=True,
            is_staff=True,
        )
        edificio = Edificio.objects.create(nombre='Edificio Este')
        oficina = Oficina.objects.create(nombre='Oficina 300', edificio=edificio, activo=True)
        llave = Llave.objects.create(codigo_nfc='LLAVE-TEST', oficina=oficina, activo=True)
        self.client.force_login(admin)

        response = self.client.post(reverse('archivar_llave', args=[llave.id]))

        self.assertRedirects(response, reverse('configuracion_sistema'))
        llave.refresh_from_db()
        self.assertFalse(llave.activo)

    def test_personal_autorizado_can_be_added_for_same_office(self):
        edificio = Edificio.objects.create(nombre='Edificio Sur')
        oficina = Oficina.objects.create(nombre='Oficina 101', edificio=edificio)
        Autorizado.objects.create(
            nombre_completo='Ana Pérez',
            tipo='PERSONAL',
            oficina=oficina,
            legajo='L-001',
            activo=True,
        )

        form = AutorizadoForm(data={
            'nombre_completo': 'Luis Gómez',
            'tipo': 'PERSONAL',
            'oficina': oficina.id,
            'legajo': 'L-002',
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['oficina'], oficina)


class SubdireccionGlobalTests(TestCase):
    def setUp(self):
        self.subdirectora = Usuario.objects.create_user(
            dni='subdireccion-global',
            first_name='Sonia',
            last_name='Subdirectora',
            password='subdireccion-global',
            nivel_jerarquico='SUBDIRECTOR',
        )
        edificio_norte = Edificio.objects.create(nombre='Edificio Norte Global')
        edificio_sur = Edificio.objects.create(nombre='Edificio Sur Global')
        self.oficina_norte = Oficina.objects.create(
            nombre='Oficina Norte Global', edificio=edificio_norte
        )
        self.oficina_sur = Oficina.objects.create(
            nombre='Oficina Sur Global', edificio=edificio_sur
        )
        self.llave_norte = Llave.objects.create(
            codigo_nfc='NFC-NORTE-GLOBAL', oficina=self.oficina_norte
        )
        self.llave_sur = Llave.objects.create(
            codigo_nfc='NFC-SUR-GLOBAL', oficina=self.oficina_sur
        )
        self.client.force_login(self.subdirectora)

    def test_subdirectora_has_global_views_without_admin_access_or_post(self):
        dashboard = self.client.get(reverse('dashboard'))

        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, 'Vista Global (Subdirección)')
        self.assertContains(dashboard, 'Oficina Norte Global')
        self.assertContains(dashboard, 'Oficina Sur Global')
        self.assertNotContains(dashboard, 'Nuevo Usuario')
        self.assertNotContains(dashboard, 'Configuración')
        autorizado_norte = Autorizado.objects.create(
            nombre_completo='Usuario Historial Norte',
            tipo='PERSONAL',
            oficina=self.oficina_norte,
            legajo='HIST-GLOBAL-NORTE',
        )
        autorizado_sur = Autorizado.objects.create(
            nombre_completo='Usuario Historial Sur',
            tipo='PERSONAL',
            oficina=self.oficina_sur,
            legajo='HIST-GLOBAL-SUR',
        )
        RegistroMovimiento.objects.create(
            llave=self.llave_norte,
            autorizado=autorizado_norte,
            agente_entrega=self.subdirectora,
        )
        RegistroMovimiento.objects.create(
            llave=self.llave_sur,
            autorizado=autorizado_sur,
            agente_entrega=self.subdirectora,
        )
        historial = self.client.get(reverse('historial'))
        self.assertContains(historial, 'Usuario Historial Norte')
        self.assertContains(historial, 'Usuario Historial Sur')
        self.assertContains(historial, 'Puesto de retiro')
        self.assertRedirects(
            self.client.get(reverse('seleccionar_puesto')),
            reverse('dashboard'),
        )
        self.assertEqual(self.client.get(reverse('bicicletero')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('historial_bicicletero')).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse('registrar_usuario')).status_code, 302
        )

    def test_subdirectora_can_operate_keys_in_any_building(self):
        scan = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(scan.status_code, 200)
        self.assertEqual(scan.json()['action'], 'retiro_pendiente')

        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado Global',
            tipo='PERSONAL',
            oficina=self.oficina_sur,
            legajo='AUT-GLOBAL-1',
        )
        confirmacion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave_sur.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )

        self.assertEqual(confirmacion.status_code, 200)
        self.assertEqual(confirmacion.json()['status'], 'success')
        movimiento = RegistroMovimiento.objects.get(llave=self.llave_sur)
        self.assertIsNone(movimiento.puesto_entrega)
        self.llave_sur.refresh_from_db()
        self.assertEqual(self.llave_sur.estado, 'En Uso')
        self.assertContains(self.client.get(reverse('historial')), 'Operación global')

    def test_regular_agent_without_post_cannot_scan_globally(self):
        agente = Usuario.objects.create_user(
            dni='agente-local-sin-puesto',
            first_name='Agente',
            last_name='Local',
            password='agente-local-sin-puesto',
        )
        self.client.force_login(agente)

        response = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['status'], 'error')

    def test_regular_agent_remains_limited_to_selected_building(self):
        agente = Usuario.objects.create_user(
            dni='agente-local-con-puesto',
            first_name='Agente',
            last_name='Local',
            password='agente-local-con-puesto',
        )
        self.client.force_login(agente)
        puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Norte',
            edificio=self.oficina_norte.edificio,
        )
        session = self.client.session
        session['puesto_id'] = puesto.id
        session.save()

        response = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'error')


class ControlAutomotorTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_user(
            dni='automotor-agent',
            first_name='Agente',
            last_name='Puesto 10',
            password='automotor-agent',
        )
        self.edificio = Edificio.objects.create(nombre='Edificio Automotor')
        self.puesto = PuestoSeguridad.objects.create(
            nombre='Puesto 10', edificio=self.edificio
        )
        self.client.force_login(self.user)
        session = self.client.session
        session['puesto_id'] = self.puesto.id
        session.save()

    def test_control_page_lists_four_cars_and_pending_plates(self):
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, reverse('control_automotor'))

        response = self.client.get(reverse('control_automotor'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(Auto.objects.order_by('numero').values_list('numero', flat=True)), [1, 2, 3, 4])
        for numero in range(1, 5):
            self.assertContains(response, f'Vehículo pendiente ({numero})')
        self.assertContains(response, 'Patente pendiente')
        self.assertContains(response, 'Disponible')
        self.assertNotContains(response, 'Cargar chofer')

    def test_free_destination_driver_can_leave_without_destination(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer Destino Libre',
            destino_libre=True,
        )
        auto = Auto.objects.get(numero=1)

        response = self.client.post(reverse('control_automotor'), {
            'accion': 'salida',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'destino': '',
        })

        self.assertRedirects(response, reverse('control_automotor'))
        registro = RegistroAutomotor.objects.get(auto=auto)
        self.assertEqual(registro.chofer_salida, chofer)
        self.assertEqual(registro.destino, '')
        self.assertEqual(registro.agente_entrega, self.user)

    def test_destination_is_required_for_regular_driver(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer Con Destino',
            destino_libre=False,
        )
        auto = Auto.objects.get(numero=1)

        response = self.client.post(reverse('control_automotor'), {
            'accion': 'salida',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'destino': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(RegistroAutomotor.objects.exists())
        self.assertContains(response, 'El destino es obligatorio para este chofer.')

    def test_return_records_driver_and_missing_key_while_auto_becomes_available(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer Principal',
            destino_libre=True,
        )
        auto = Auto.objects.get(numero=1)
        salida = RegistroAutomotor.objects.create(
            auto=auto,
            chofer_salida=chofer,
            agente_entrega=self.user,
        )

        response = self.client.post(reverse('control_automotor'), {
            'accion': 'devolucion',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'llave_devuelta': 'False',
        })

        self.assertRedirects(response, reverse('control_automotor'))
        salida.refresh_from_db()
        self.assertEqual(salida.chofer_devolucion, chofer)
        self.assertFalse(salida.llave_devuelta)
        self.assertEqual(salida.agente_recibe, self.user)
        self.assertIsNotNone(salida.fecha_devolucion)
        response = self.client.get(reverse('control_automotor'))
        self.assertContains(response, 'Disponible')
        self.assertContains(response, 'La última devolución no incluyó la llave.')
        self.assertContains(response, 'No')

    def test_return_requires_an_explicit_key_delivery_answer(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer de prueba',
            destino_libre=True,
        )
        auto = Auto.objects.get(numero=1)
        registro = RegistroAutomotor.objects.create(
            auto=auto,
            chofer_salida=chofer,
            agente_entrega=self.user,
        )

        response = self.client.post(reverse('control_automotor'), {
            'accion': 'devolucion',
            'auto_id': auto.id,
            'chofer': chofer.id,
        })

        self.assertEqual(response.status_code, 200)
        registro.refresh_from_db()
        self.assertIsNone(registro.fecha_devolucion)
        self.assertIn('llave_devuelta', response.context['form_devolucion'].errors)

    def test_admin_can_create_edit_archive_and_restore_vehicles(self):
        admin = Usuario.objects.create_user(
            dni='automotor-admin',
            first_name='Administrativa',
            last_name='Sistema',
            password='automotor-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.post(reverse('control_automotor'), {
            'accion': 'crear_auto',
            'marca': 'Fiat',
            'modelo': 'Cronos',
            'patente': 'AB123CD',
        })
        self.assertRedirects(response, reverse('control_automotor'))
        auto = Auto.objects.get(numero=5)
        self.assertEqual(auto.nombre_visible, 'Fiat Cronos')
        self.assertEqual(auto.patente, 'AB123CD')
        response = self.client.post(reverse('control_automotor'), {
            'accion': 'editar_auto',
            'auto_id': auto.id,
            'marca': 'Toyota',
            'modelo': 'Corolla',
            'patente': 'AC456EF',
        })
        self.assertRedirects(response, reverse('control_automotor'))
        auto.refresh_from_db()
        self.assertEqual(auto.nombre_visible, 'Toyota Corolla')
        self.assertEqual(auto.patente, 'AC456EF')

        chofer = Chofer.objects.create(nombre_completo='Chofer del historial')
        registro = RegistroAutomotor.objects.create(
            auto=auto,
            chofer_salida=chofer,
            agente_entrega=admin,
            fecha_devolucion=timezone.now(),
        )
        response = self.client.post(reverse('control_automotor'), {
            'accion': 'eliminar_auto',
            'auto_id': auto.id,
        })
        self.assertRedirects(response, reverse('control_automotor'))
        auto.refresh_from_db()
        self.assertFalse(auto.activo)
        self.assertTrue(RegistroAutomotor.objects.filter(pk=registro.pk).exists())
        self.assertContains(
            self.client.get(reverse('control_automotor')), 'Autos archivados'
        )

        response = self.client.post(reverse('control_automotor'), {
            'accion': 'restaurar_auto',
            'auto_id': auto.id,
        })
        self.assertRedirects(response, reverse('control_automotor'))
        auto.refresh_from_db()
        self.assertTrue(auto.activo)

        auto_sin_historial = Auto.objects.create(
            numero=6,
            marca='Honda',
            modelo='Fit',
            patente='AF789GH',
        )
        response = self.client.post(reverse('control_automotor'), {
            'accion': 'eliminar_auto',
            'auto_id': auto_sin_historial.id,
        })
        self.assertRedirects(response, reverse('control_automotor'))
        self.assertFalse(Auto.objects.filter(pk=auto_sin_historial.pk).exists())

        auto_en_uso = Auto.objects.get(numero=2)
        RegistroAutomotor.objects.create(
            auto=auto_en_uso,
            chofer_salida=chofer,
            agente_entrega=admin,
        )
        response = self.client.post(reverse('control_automotor'), {
            'accion': 'eliminar_auto',
            'auto_id': auto_en_uso.id,
        })
        self.assertRedirects(response, reverse('control_automotor'))
        auto_en_uso.refresh_from_db()
        self.assertTrue(auto_en_uso.activo)

    def test_authorized_person_can_be_marked_as_free_destination_driver(self):
        admin = Usuario.objects.create_user(
            dni='automotor-driver-admin',
            first_name='Administrativa',
            last_name='Sistema',
            password='automotor-driver-admin',
            es_admin=True,
            is_staff=True,
        )
        oficina = Oficina.objects.create(
            nombre='Oficina Automotor', edificio=self.edificio
        )
        self.client.force_login(admin)

        response = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Chofer Autorizado',
            'tipo': 'PERSONAL',
            'oficina': oficina.id,
            'legajo': 'CH-001',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': 'on',
        })

        self.assertRedirects(response, reverse('configuracion_sistema'))
        autorizado = Autorizado.objects.get(nombre_completo='Chofer Autorizado')
        self.assertTrue(autorizado.es_chofer)
        self.assertTrue(autorizado.destino_libre)
        chofer = Chofer.objects.get(autorizado=autorizado)
        auto = Auto.objects.get(numero=1)
        response = self.client.post(reverse('control_automotor'), {
            'accion': 'salida',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'destino': '',
        })
        self.assertRedirects(response, reverse('control_automotor'))
        self.assertEqual(
            RegistroAutomotor.objects.get(auto=auto).destino,
            '',
        )

    def test_key_history_records_the_selected_post_for_delivery_and_return(self):
        oficina = Oficina.objects.create(
            nombre='Oficina Puesto', edificio=self.edificio
        )
        llave = Llave.objects.create(codigo_nfc='NFC-PUESTO', oficina=oficina)
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado Puesto',
            tipo='PERSONAL',
            oficina=oficina,
            legajo='P-001',
        )
        payload = {
            'codigo_nfc': llave.codigo_nfc,
            'autorizado_id': autorizado.id,
        }

        retiro = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps(payload),
            content_type='application/json',
        )
        devolucion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(retiro.json()['status'], 'success')
        self.assertEqual(devolucion.json()['status'], 'success')
        movimiento = RegistroMovimiento.objects.get(llave=llave)
        self.assertEqual(movimiento.puesto_entrega, self.puesto)
        self.assertEqual(movimiento.puesto_recibe, self.puesto)
        self.assertContains(self.client.get(reverse('historial')), 'Puesto 10')

        admin = Usuario.objects.create_user(
            dni='key-post-export-admin',
            first_name='Admin',
            last_name='Reportes',
            password='key-post-export-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)
        excel = self.client.get(reverse('exportar_excel'))
        rows = list(
            load_workbook(BytesIO(excel.content), read_only=True).active.values
        )
        self.assertEqual(rows[0][1], 'Puesto de retiro')
        self.assertEqual(rows[1][1], 'Puesto 10')
        self.assertEqual(rows[1][-1], 'Puesto 10')

    def test_hierarchical_managers_can_access_automotor_globally(self):
        cargos = [
            ('SUBDIRECTOR', '', ''),
            ('JEFE_DEPARTAMENTO', 'SEGURIDAD', ''),
            ('JEFE_DIVISION', 'SEGURIDAD', 'SEGURIDAD_MANANA'),
        ]
        for indice, (cargo, departamento, division) in enumerate(cargos):
            usuario = Usuario.objects.create_user(
                dni=f'automotor-jefatura-{indice}',
                first_name='Jefatura',
                last_name=str(indice),
                password=f'automotor-jefatura-{indice}',
                nivel_jerarquico=cargo,
                departamento=departamento,
                division=division,
            )
            self.client.force_login(usuario)
            response = self.client.get(reverse('control_automotor'))

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Vista Global (Jerarquía)')
            self.assertEqual(
                self.client.get(reverse('historial_automotor')).status_code, 200
            )
            self.assertNotContains(response, 'Cargar chofer')
            self.assertNotContains(response, 'Configuración')
            if cargo != 'SUBDIRECTOR':
                selector = self.client.get(reverse('seleccionar_puesto'))
                self.assertContains(selector, reverse('control_automotor'))
            if cargo == 'JEFE_DEPARTAMENTO':
                response = self.client.post(reverse('control_automotor'), {
                    'accion': 'crear_auto',
                    'marca': 'No permitido',
                    'modelo': 'Sin permiso',
                    'patente': 'ZZ000ZZ',
                })
                self.assertEqual(response.status_code, 403)
                self.assertFalse(Auto.objects.filter(marca='No permitido').exists())

    def test_other_posts_cannot_access_automotor_unless_hierarchical_manager(self):
        otro_puesto = PuestoSeguridad.objects.create(
            nombre='Puesto 9', edificio=self.edificio
        )
        session = self.client.session
        session['puesto_id'] = otro_puesto.id
        session.save()

        response = self.client.get(reverse('control_automotor'))

        self.assertRedirects(response, reverse('dashboard'))
        self.assertRedirects(
            self.client.get(reverse('historial_automotor')),
            reverse('dashboard'),
        )

    def test_automotor_movements_are_only_shown_in_history(self):
        chofer = Chofer.objects.create(nombre_completo='Chofer de historial')
        RegistroAutomotor.objects.create(
            auto=Auto.objects.get(numero=1),
            chofer_salida=chofer,
            destino='Archivo Central',
            agente_entrega=self.user,
        )

        control = self.client.get(reverse('control_automotor'))
        historial = self.client.get(reverse('historial_automotor'))

        self.assertNotContains(control, 'Últimos movimientos')
        self.assertNotContains(control, 'Archivo Central')
        self.assertContains(control, reverse('historial_automotor'))
        self.assertContains(historial, 'Archivo Central')
        self.assertContains(historial, 'Chofer de historial')

    def test_admin_can_download_filtered_automotor_history_as_pdf_and_excel(self):
        admin = Usuario.objects.create_user(
            dni='automotor-export-admin',
            first_name='Admin',
            last_name='Reportes',
            password='automotor-export-admin',
            es_admin=True,
            is_staff=True,
        )
        chofer = Chofer.objects.create(nombre_completo='Chofer Exportación')
        RegistroAutomotor.objects.create(
            auto=Auto.objects.get(numero=1),
            chofer_salida=chofer,
            destino='Destino incluido',
            agente_entrega=admin,
        )
        RegistroAutomotor.objects.create(
            auto=Auto.objects.get(numero=2),
            chofer_salida=chofer,
            destino='Destino excluido',
            agente_entrega=admin,
        )
        self.client.force_login(admin)

        historial = self.client.get(reverse('historial_automotor'), {'auto': '1'})
        pdf = self.client.get(
            reverse('exportar_historial_automotor_pdf'), {'auto': '1'}
        )
        excel = self.client.get(
            reverse('exportar_historial_automotor_excel'), {'auto': '1'}
        )

        self.assertContains(historial, 'Exportar PDF')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertEqual(
            excel['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        sheet = load_workbook(BytesIO(excel.content), read_only=True).active
        rows = list(sheet.values)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][3], 'Destino incluido')


class BicicleteroTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_user(
            dni='bicicletero-agent',
            first_name='Agente',
            last_name='Puesto',
            password='bicicletero-agent',
        )
        self.edificio = Edificio.objects.create(nombre='Biblioteca')
        self.puesto = PuestoSeguridad.objects.create(
            nombre='Puesto 10', edificio=self.edificio
        )
        self.client.force_login(self.user)
        self.seleccionar_puesto(self.puesto)

    def seleccionar_puesto(self, puesto):
        session = self.client.session
        session['puesto_id'] = puesto.id
        session.save()

    def test_dashboard_shows_bicicletero_for_puesto_10(self):
        response = self.client.get(reverse('dashboard'))

        self.assertContains(response, reverse('bicicletero'))
        self.assertContains(response, 'Bicicletero')
        self.assertContains(response, 'Retiro y entrega de llaves')
        self.assertContains(response, reverse('historial_bicicletero'))
        self.assertContains(response, 'menu-historial')

    def test_historial_sidebar_links_to_bicicletero_returns(self):
        response = self.client.get(reverse('historial'))

        self.assertContains(response, reverse('historial_bicicletero'))
        self.assertContains(response, 'Retiro y entrega de llaves')

    def test_available_numbers_are_simple_assignment_buttons(self):
        response = self.client.get(reverse('bicicletero'))

        self.assertContains(response, 'data-asignar-espacio="1"')
        self.assertContains(response, 'boton-espacio espacio-disponible')

    def test_delivery_and_return_are_recorded(self):
        response = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'True',
            'sector': 'Sistemas',
        })

        self.assertRedirects(response, reverse('bicicletero'))
        registro = RegistroBicicletero.objects.get(numero=1)
        self.assertEqual(registro.nombre_entrega, 'Ana')
        self.assertEqual(registro.agente_entrega, self.user)
        self.assertIsNone(registro.fecha_devolucion)

        response = self.client.get(reverse('bicicletero'))
        self.assertContains(response, 'Espacio 1')
        self.assertContains(response, 'Confirmar devolución')
        self.assertContains(response, 'btn-primario btn-pequeno btn-devolver')
        self.assertContains(response, 'modal-confirmar-devolucion')
        self.assertNotContains(response, 'window.confirm')
        self.assertNotContains(response, 'Ana')
        self.assertNotContains(response, '12345678')

        response = self.client.post(reverse('bicicletero'), {
            'accion': 'devolver',
            'numero': '1',
        })

        self.assertRedirects(response, reverse('bicicletero'))
        response = self.client.get(reverse('bicicletero'))
        self.assertNotContains(response, 'Devoluciones recientes')
        response = self.client.get(reverse('historial_bicicletero'))
        self.assertContains(response, 'Historial del Bicicletero')
        self.assertContains(response, 'Sistemas')
        registro.refresh_from_db()
        self.assertEqual(registro.nombre_devolucion, 'Ana')
        self.assertEqual(registro.dni_devolucion, '12345678')
        self.assertTrue(registro.es_personal_devolucion)
        self.assertEqual(registro.sector_devolucion, 'Sistemas')
        self.assertEqual(registro.agente_recibe, self.user)
        self.assertIsNotNone(registro.fecha_devolucion)

    def test_bicicletero_history_filters_by_number_and_user(self):
        RegistroBicicletero.objects.create(
            numero=1,
            nombre_entrega='Ana',
            apellido_entrega='Pérez',
            dni_entrega='12345678',
            es_personal_entrega=False,
            agente_entrega=self.user,
            fecha_devolucion=timezone.now(),
            agente_recibe=self.user,
        )
        RegistroBicicletero.objects.create(
            numero=2,
            nombre_entrega='Luis',
            apellido_entrega='Gómez',
            dni_entrega='87654321',
            es_personal_entrega=False,
            agente_entrega=self.user,
            fecha_devolucion=timezone.now(),
            agente_recibe=self.user,
        )

        response = self.client.get(reverse('historial_bicicletero'), {
            'numero': '1',
            'usuario': '12345678',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.count, 1)
        self.assertContains(response, 'Desde fecha de devolución')
        self.assertContains(response, 'Aplicar filtros')
        self.assertContains(response, 'Pérez')
        self.assertNotContains(response, 'Gómez')

    def test_admin_can_download_bicicletero_history_as_pdf_and_excel(self):
        admin = Usuario.objects.create_user(
            dni='bicicletero-export-admin',
            first_name='Admin',
            last_name='Reportes',
            password='bicicletero-export-admin',
            es_admin=True,
            is_staff=True,
        )
        RegistroBicicletero.objects.create(
            numero=3,
            nombre_entrega='Ana',
            apellido_entrega='Pérez',
            dni_entrega='12345678',
            es_personal_entrega=True,
            sector_entrega='Sistemas',
            agente_entrega=admin,
            fecha_devolucion=timezone.now(),
            nombre_devolucion='Ana',
            apellido_devolucion='Pérez',
            dni_devolucion='12345678',
            es_personal_devolucion=True,
            sector_devolucion='Sistemas',
            agente_recibe=admin,
        )
        self.client.force_login(admin)

        historial = self.client.get(reverse('historial_bicicletero'), {
            'numero': '3',
        })
        pdf = self.client.get(
            reverse('exportar_historial_bicicletero_pdf'), {'numero': '3'}
        )
        excel = self.client.get(
            reverse('exportar_historial_bicicletero_excel'), {'numero': '3'}
        )

        self.assertContains(historial, 'Exportar PDF')
        self.assertContains(historial, 'Exportar Excel')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertEqual(
            excel['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        sheet = load_workbook(BytesIO(excel.content), read_only=True).active
        rows = list(sheet.values)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], 3)
        self.assertEqual(rows[1][4], 'Sistemas')

    def test_non_admin_cannot_download_bicicletero_history(self):
        response = self.client.get(reverse('exportar_historial_bicicletero_excel'))

        self.assertEqual(response.status_code, 302)

    def test_staff_requires_sector_for_delivery(self):
        response = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Luis',
            'apellido': 'Gómez',
            'dni': '22334455',
            'es_personal': 'True',
            'sector': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(RegistroBicicletero.objects.exists())
        self.assertContains(response, 'Indique el sector para personal de la biblioteca.')

    def test_return_reuses_delivery_user_data(self):
        RegistroBicicletero.objects.create(
            numero=1,
            nombre_entrega='Luis',
            apellido_entrega='Gómez',
            dni_entrega='22334455',
            es_personal_entrega=True,
            sector_entrega='Hemeroteca',
            agente_entrega=self.user,
        )

        response = self.client.post(reverse('bicicletero'), {
            'accion': 'devolver',
            'numero': '1',
        })

        self.assertRedirects(response, reverse('bicicletero'))
        registro = RegistroBicicletero.objects.get(numero=1)
        self.assertEqual(registro.nombre_devolucion, 'Luis')
        self.assertEqual(registro.apellido_devolucion, 'Gómez')
        self.assertEqual(registro.dni_devolucion, '22334455')
        self.assertTrue(registro.es_personal_devolucion)
        self.assertEqual(registro.sector_devolucion, 'Hemeroteca')
        self.assertIsNotNone(registro.fecha_devolucion)

    def test_assigned_number_cannot_be_assigned_twice(self):
        datos_entrega = {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'False',
            'sector': '',
        }
        self.client.post(reverse('bicicletero'), datos_entrega)
        response = self.client.post(reverse('bicicletero'), datos_entrega)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(RegistroBicicletero.objects.filter(
            numero=1, fecha_devolucion__isnull=True
        ).count(), 1)

    def test_agents_from_other_posts_can_access_bicicletero_and_history(self):
        otro_puesto = PuestoSeguridad.objects.create(
            nombre='Puesto 9', edificio=self.edificio
        )
        self.seleccionar_puesto(otro_puesto)

        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, reverse('bicicletero'))
        response = self.client.get(reverse('bicicletero'))

        self.assertEqual(response.status_code, 200)
        response = self.client.get(reverse('historial_bicicletero'))
        self.assertEqual(response.status_code, 200)
        historial_llaves = self.client.get(reverse('historial'))
        self.assertContains(historial_llaves, reverse('bicicletero'))

    def test_agent_hierarchy_is_saved_with_derived_department(self):
        admin = Usuario.objects.create_user(
            dni='hierarchy-admin',
            first_name='Admin',
            last_name='User',
            password='hierarchy-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': 'hierarchy-agent',
            'first_name': 'Ana',
            'last_name': 'Pérez',
            'legajo': 'L-200',
            'turno': 'MANANA',
            'nivel_jerarquico': 'JEFE_DIVISION',
            'division': 'ESPECIALES_MANANA',
        })

        self.assertRedirects(response, reverse('registrar_usuario'))
        agente = Usuario.objects.get(dni='hierarchy-agent')
        self.assertEqual(agente.nivel_jerarquico, 'JEFE_DIVISION')
        self.assertEqual(agente.departamento, 'TURNOS_ESPECIALES')
        self.assertEqual(agente.division, 'ESPECIALES_MANANA')

    def test_agent_hierarchy_requires_a_division(self):
        admin = Usuario.objects.create_user(
            dni='hierarchy-admin-2',
            first_name='Admin',
            last_name='User',
            password='hierarchy-admin-2',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': 'hierarchy-agent-2',
            'first_name': 'Luis',
            'last_name': 'Pérez',
            'legajo': 'L-201',
            'turno': 'MANANA',
            'nivel_jerarquico': 'AGENTE',
            'division': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Usuario.objects.filter(dni='hierarchy-agent-2').exists())
        self.assertContains(response, 'Seleccione la división o equipo al que pertenece.')

    def test_admin_can_access_bicicletero_from_dashboard(self):
        admin = Usuario.objects.create_user(
            dni='bicicletero-admin',
            first_name='Admin',
            last_name='Biblioteca',
            password='bicicletero-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, reverse('bicicletero'))
        response = self.client.get(reverse('bicicletero'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Vista Global (Admin)')
