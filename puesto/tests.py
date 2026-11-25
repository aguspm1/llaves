import json
from datetime import datetime, timezone as datetime_timezone
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook
from django.contrib.messages import get_messages
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .forms import AutorizadoForm, RegistroUsuarioForm
from .models import (
    Auto, Autorizado, Chofer, RegistroAutomotor, RegistroBicicletero,
    RegistroMovimiento, ReporteLlave, Usuario, PuestoSeguridad, Edificio,
    Oficina, Llave,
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

    def test_new_subdirector_can_log_in_with_initial_dni_password(self):
        admin = Usuario.objects.create_user(
            dni='subdirector-login-admin',
            first_name='Admin',
            last_name='User',
            password='subdirector-login-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': '87654321',
            'first_name': 'Subdirectora',
            'last_name': 'Nueva',
            'legajo': 'SD-001',
            'turno': '',
            'nivel_jerarquico': 'SUBDIRECTOR',
            'departamento': '',
            'division': '',
        })

        self.assertRedirects(response, reverse('registrar_usuario'))
        self.client.logout()

        response = self.client.post(reverse('login'), {
            'username': '87654321',
            'password': '87654321',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session['_auth_user_id'],
            str(Usuario.objects.get(dni='87654321').pk),
        )

    def test_editing_user_always_sets_password_to_current_dni(self):
        admin = Usuario.objects.create_user(
            dni='edit-agent-login-admin',
            first_name='Admin',
            last_name='Login',
            password='edit-agent-login-admin',
            es_admin=True,
            is_staff=True,
        )
        agente = Usuario.objects.create_user(
            dni='11111111',
            first_name='Agente',
            last_name='Inicial',
            password='11111111',
            legajo='L111',
            turno='MANANA',
            nivel_jerarquico='AGENTE',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse('editar_usuario', args=[agente.id]),
            {
                'rol': 'AGENTE',
                'dni': '22222222',
                'first_name': 'Agente',
                'last_name': 'Actualizado',
                'legajo': 'L222',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
                'division': 'SEGURIDAD_MANANA',
            },
        )

        self.assertRedirects(response, reverse('registrar_usuario'))
        agente.refresh_from_db()
        self.assertEqual(agente.dni, '22222222')
        self.assertTrue(agente.check_password('22222222'))
        self.client.logout()
        login = self.client.post(reverse('login'), {
            'username': '22222222',
            'password': '22222222',
        })
        self.assertEqual(login.status_code, 302)
        self.assertEqual(
            self.client.session['_auth_user_id'],
            str(agente.pk),
        )
        self.client.force_login(admin)

        usuario_con_password_propio = Usuario.objects.create_user(
            dni='44444444',
            first_name='Agente',
            last_name='Clave propia',
            password='clave-propia',
            legajo='L444',
            turno='MANANA',
            nivel_jerarquico='AGENTE',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
        )
        response = self.client.post(
            reverse('editar_usuario', args=[usuario_con_password_propio.id]),
            {
                'rol': 'AGENTE',
                'dni': '55555555',
                'first_name': 'Agente',
                'last_name': 'Clave propia',
                'legajo': 'L555',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
                'division': 'SEGURIDAD_MANANA',
            },
        )
        self.assertRedirects(response, reverse('registrar_usuario'))
        usuario_con_password_propio.refresh_from_db()
        self.assertTrue(usuario_con_password_propio.check_password('55555555'))
        self.assertFalse(usuario_con_password_propio.check_password('clave-propia'))

        usuario_con_password_anterior = Usuario.objects.create_user(
            dni='33333333',
            first_name='Agente',
            last_name='Pendiente',
            password='password-anterior',
            legajo='L333',
            turno='MANANA',
            nivel_jerarquico='AGENTE',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
        )
        response = self.client.post(
            reverse('editar_usuario', args=[usuario_con_password_anterior.id]),
            {
                'rol': 'AGENTE',
                'dni': '33333333',
                'first_name': 'Agente',
                'last_name': 'Pendiente',
                'legajo': 'L333',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
                'division': 'SEGURIDAD_MANANA',
            },
        )

        self.assertRedirects(response, reverse('registrar_usuario'))
        usuario_con_password_anterior.refresh_from_db()
        self.assertTrue(usuario_con_password_anterior.check_password('33333333'))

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

    def test_registration_handles_duplicate_legajo_integrity_error(self):
        admin = Usuario.objects.create_user(
            dni='duplicate-legajo-admin',
            first_name='Admin',
            last_name='User',
            password='duplicate-legajo-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        with patch(
            'puesto.views.RegistroUsuarioForm.save',
            side_effect=IntegrityError(
                'UNIQUE constraint failed: puesto_usuario.legajo'
            ),
        ):
            response = self.client.post(reverse('registrar_usuario'), {
                'rol': 'AGENTE',
                'dni': '99887766',
                'first_name': 'Nuevo',
                'last_name': 'Usuario',
                'legajo': 'L-999',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'division': 'SEGURIDAD_MANANA',
            })

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'Ya existe un usuario con este número de legajo.',
        )
        self.assertContains(
            response,
            'id="open-modal-marker" data-open-modal="modal-usuario"',
        )
        self.assertIn('legajo', response.context['form'].errors)

    def test_registration_shows_validation_error_for_existing_legajo(self):
        admin = Usuario.objects.create_user(
            dni='existing-legajo-admin',
            first_name='Admin',
            last_name='User',
            password='existing-legajo-admin',
            es_admin=True,
            is_staff=True,
        )
        Usuario.objects.create_user(
            dni='55667788',
            first_name='Existente',
            last_name='Usuario',
            password='55667788',
            legajo='L-998',
        )
        self.client.force_login(admin)

        response = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': '87654321',
            'first_name': 'Nuevo',
            'last_name': 'Usuario',
            'legajo': 'L-998',
            'turno': 'MANANA',
            'nivel_jerarquico': 'AGENTE',
            'division': 'SEGURIDAD_MANANA',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'Ya existe un usuario con este número de legajo.',
        )
        self.assertIn('legajo', response.context['form'].errors)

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
        self.assertContains(response, 'Organigrama institucional')
        self.assertContains(response, '<details class="organigrama-persona">')
        self.assertContains(
            response, '<summary class="organigrama-persona-nombre">'
        )
        self.assertContains(response, '<div class="organigrama-persona-menu">')
        self.assertContains(
            response,
            'Seleccione un nombre para ver las opciones de edición y archivo.',
        )
        self.assertContains(response, 'División Administrativa')
        self.assertContains(response, 'Personal de seguridad')
        self.assertContains(response, '+ Agregar personal')
        self.assertContains(response, 'Subdirección')
        self.assertContains(response, subdirectora.get_full_name())
        self.assertContains(response, jefa_seguridad.get_full_name())
        self.assertContains(response, jefa_especiales.get_full_name())
        self.assertEqual(organigrama['administrativos'], [admin])
        self.assertNotContains(response, 'Usuarios Activos')
        self.assertContains(
            response, reverse('editar_usuario', args=[agente.id])
        )
        self.assertContains(
            response, reverse('archivar_usuario', args=[agente.id])
        )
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

    def test_turno_is_required_only_for_division_heads_and_agents(self):
        no_turno_roles = [
            ('AGENTE', 'SUBDIRECTOR', '', ''),
            ('AGENTE', 'JEFE_DEPARTAMENTO', 'SEGURIDAD', ''),
            ('ADMIN', 'AGENTE', '', ''),
        ]
        for index, (rol, nivel, departamento, division) in enumerate(
            no_turno_roles
        ):
            form = RegistroUsuarioForm(data={
                'rol': rol,
                'dni': f'9000000{index}',
                'first_name': 'Persona',
                'last_name': 'SinTurno',
                'legajo': f'ST-{index}' if rol == 'AGENTE' else '',
                'turno': '',
                'nivel_jerarquico': nivel,
                'departamento': departamento,
                'division': division,
            })

            self.assertTrue(form.is_valid(), form.errors)
            self.assertIsNone(form.cleaned_data['turno'])

        for index, nivel in enumerate(['JEFE_DIVISION', 'AGENTE'], start=3):
            form = RegistroUsuarioForm(data={
                'rol': 'AGENTE',
                'dni': f'9000000{index}',
                'first_name': 'Persona',
                'last_name': 'ConTurno',
                'legajo': f'CT-{index}',
                'turno': '',
                'nivel_jerarquico': nivel,
                'departamento': 'SEGURIDAD',
                'division': 'SEGURIDAD_MANANA',
            })

            self.assertFalse(form.is_valid())
            self.assertIn('turno', form.errors)

    def test_turno_choices_include_special_shifts(self):
        turnos = dict(Usuario.TURNO_CHOICES)
        self.assertIn('NOCHE_1', turnos)
        self.assertIn('NOCHE_2', turnos)
        self.assertIn('ESPECIAL_DIURNO', turnos)
        self.assertIn('ESPECIAL_TARDE', turnos)
        self.assertIn('ESPECIAL_NOCTURNO', turnos)

    def test_dashboard_shows_active_security_post_context(self):
        edificio = Edificio.objects.create(nombre='Edificio Norte')
        puesto = PuestoSeguridad.objects.create(
            nombre='Recepción Norte',
            edificio=edificio,
            modulo_llaves=True,
        )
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
        self.assertIsNone(form.cleaned_data['dni'])

        contratado_sin_dni = AutorizadoForm(data={
            'nombre_completo': 'Chofer Contratado',
            'tipo': 'EXTERNO',
            'oficina': oficina.id,
            'legajo': 'IGNORAR-001',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': '',
        })
        self.assertFalse(contratado_sin_dni.is_valid())
        self.assertIn('dni', contratado_sin_dni.errors)
        self.assertIsNone(contratado_sin_dni.cleaned_data['legajo'])

        contratado = AutorizadoForm(data={
            'nombre_completo': 'Chofer Contratado',
            'tipo': 'EXTERNO',
            'oficina': oficina.id,
            'dni': '30123456',
            'es_chofer': 'on',
            'destino_libre': '',
        })
        self.assertTrue(contratado.is_valid(), contratado.errors)
        self.assertIsNone(contratado.cleaned_data['legajo'])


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
        self.puesto_norte = PuestoSeguridad.objects.create(
            nombre='Puesto Norte Global',
            edificio=self.oficina_norte.edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
        )
        self.puesto_sur = PuestoSeguridad.objects.create(
            nombre='Puesto Sur Global',
            edificio=self.oficina_sur.edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
            modulo_automotor=True,
        )
        self.client.force_login(self.subdirectora)

    def test_subdirectora_has_global_views_without_admin_access_or_post(self):
        PuestoSeguridad.objects.create(
            nombre='Puesto Norte Anexo',
            edificio=self.oficina_norte.edificio,
            modulo_llaves=True,
        )
        dashboard = self.client.get(reverse('dashboard'))

        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, 'Vista Global (Subdirección)')
        self.assertContains(
            dashboard, 'Tablero compartido por los puestos de este edificio.'
        )
        self.assertContains(dashboard, 'Oficina Norte Global')
        self.assertContains(dashboard, 'Oficina Sur Global')
        self.assertContains(dashboard, 'Ver puesto')
        self.assertContains(dashboard, 'Puesto Norte Global')
        self.assertContains(dashboard, 'aria-controls="submenu-puestos"')
        grupos = dashboard.context['tablero_por_edificio']
        self.assertEqual(len(grupos), 2)
        grupo_norte = next(
            grupo for grupo in grupos
            if grupo['edificio'] == self.oficina_norte.edificio
        )
        self.assertEqual(
            [puesto.nombre for puesto in grupo_norte['puestos']],
            ['Puesto Norte Anexo', 'Puesto Norte Global'],
        )
        self.assertEqual(
            [llave.codigo_nfc for llave in grupo_norte['disponibles']],
            ['NFC-NORTE-GLOBAL'],
        )
        self.assertNotContains(dashboard, 'input-nfc')
        self.assertContains(
            self.client.get(reverse('bicicletero')),
            'Vista de consulta. Para operar',
        )
        self.assertNotContains(
            self.client.get(reverse('bicicletero')), 'data-asignar-espacio'
        )
        self.assertNotContains(dashboard, 'Personal de seguridad')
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
        self.assertContains(historial, 'NFC-NORTE-GLOBAL')
        self.assertContains(historial, 'Oficina Norte')
        self.assertContains(historial, 'Edificio Norte')
        self.assertNotContains(historial, 'Puesto de retiro')
        encabezados = historial.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertIn('<th>Sector</th>', encabezados)
        self.assertContains(historial, 'Edificio Norte Global')
        self.assertEqual(
            encabezados.index('<th>Fecha y hora de retiro</th>'),
            encabezados.index('<th>'),
        )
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

    def test_subdirector_and_department_head_can_download_histories(self):
        jefa_departamento = Usuario.objects.create_user(
            dni='jefa-descargas',
            first_name='Jefa',
            last_name='Departamento',
            password='jefa-descargas',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        jefa_division = Usuario.objects.create_user(
            dni='jefa-division-sin-descargas',
            first_name='Jefa',
            last_name='Division',
            password='jefa-division-sin-descargas',
            nivel_jerarquico='JEFE_DIVISION',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
        )
        history_pages = [
            ('historial', 'Exportar PDF'),
            ('historial_bicicletero', 'Exportar PDF'),
            ('historial_automotor', 'Exportar PDF'),
        ]
        export_views = [
            'exportar_pdf',
            'exportar_excel',
            'exportar_historial_bicicletero_pdf',
            'exportar_historial_bicicletero_excel',
            'exportar_historial_automotor_pdf',
            'exportar_historial_automotor_excel',
        ]

        for usuario in (self.subdirectora, jefa_departamento):
            self.client.force_login(usuario)
            for history_page, download_label in history_pages:
                self.assertContains(
                    self.client.get(reverse(history_page)),
                    download_label,
                )
            for export_view in export_views:
                response = self.client.get(reverse(export_view))
                self.assertEqual(response.status_code, 200, export_view)

        self.client.force_login(jefa_division)
        self.assertEqual(
            self.client.get(reverse('exportar_historial_automotor_excel')).status_code,
            302,
        )

    def test_subdirectora_must_select_a_post_to_operate_keys(self):
        scan = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(scan.status_code, 403)
        self.assertEqual(scan.json()['status'], 'error')
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado Global',
            tipo='PERSONAL',
            oficina=self.oficina_sur,
            legajo='AUT-GLOBAL-1',
        )
        confirmacion_global = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave_sur.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(confirmacion_global.status_code, 403)
        busqueda_global = self.client.get(reverse('buscar_autorizado'), {
            'identificador': autorizado.legajo,
            'llave': self.llave_sur.codigo_nfc,
        })
        self.assertEqual(busqueda_global.status_code, 403)

        self.client.post(
            reverse('seleccionar_puesto'),
            {'puesto_id': self.puesto_sur.id},
        )
        scan = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )
        self.assertEqual(scan.status_code, 200)
        self.assertEqual(scan.json()['action'], 'retiro_pendiente')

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
        self.assertEqual(movimiento.puesto_entrega, self.puesto_sur)
        self.llave_sur.refresh_from_db()
        self.assertEqual(self.llave_sur.estado, 'En Uso')
        self.assertContains(self.client.get(reverse('historial')), 'Puesto Sur Global')

    def test_bicicletero_operations_require_and_record_selected_post(self):
        response = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'False',
            'sector': '',
        })
        self.assertEqual(response.status_code, 403)

        self.client.post(
            reverse('seleccionar_puesto'),
            {'puesto_id': self.puesto_norte.id},
        )
        response = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'False',
            'sector': '',
        })
        self.assertRedirects(response, reverse('bicicletero'))
        registro = RegistroBicicletero.objects.get(numero=1)
        self.assertEqual(registro.puesto_entrega, self.puesto_norte)

        self.client.post(
            reverse('seleccionar_puesto'),
            {'puesto_id': self.puesto_sur.id},
        )
        response = self.client.post(reverse('bicicletero'), {
            'accion': 'devolver',
            'numero': '1',
        })
        self.assertRedirects(response, reverse('bicicletero'))
        registro.refresh_from_db()
        self.assertEqual(registro.puesto_recibe, self.puesto_sur)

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
            modulo_llaves=True,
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
            nombre='Puesto 10',
            edificio=self.edificio,
            modulo_bicicletero=True,
            modulo_automotor=True,
        )
        self.client.force_login(self.user)
        session = self.client.session
        session['puesto_id'] = self.puesto.id
        session.save()

    def test_control_page_lists_four_cars_and_pending_plates(self):
        dashboard = self.client.get(reverse('dashboard'))
        self.assertRedirects(dashboard, reverse('control_automotor'))

        response = self.client.get(reverse('control_automotor'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Tablero de llaves')
        self.assertContains(response, 'Bicicletero')
        self.assertEqual(list(Auto.objects.order_by('numero').values_list('numero', flat=True)), [1, 2, 3, 4])
        for numero in range(1, 5):
            self.assertContains(response, f'Vehículo pendiente ({numero})')
        self.assertContains(response, 'Patente pendiente')
        self.assertContains(response, 'Disponible')
        self.assertNotContains(response, 'Cargar chofer')

    def test_puesto_10_cannot_access_keys_module(self):
        oficina = Oficina.objects.create(
            nombre='Oficina sin entrega', edificio=self.edificio
        )
        llave = Llave.objects.create(codigo_nfc='NFC-SIN-LLAVES', oficina=oficina)
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado de prueba',
            tipo='PERSONAL',
            oficina=oficina,
        )

        scan = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': llave.codigo_nfc}),
            content_type='application/json',
        )
        confirmacion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': llave.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )
        busqueda = self.client.get(reverse('buscar_autorizado'), {
            'identificador': 'no-importa',
            'llave': llave.codigo_nfc,
        })

        self.assertEqual(scan.status_code, 403)
        self.assertEqual(confirmacion.status_code, 403)
        self.assertEqual(busqueda.status_code, 403)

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

    def test_admin_cannot_manage_vehicles_from_control_page(self):
        admin = Usuario.objects.create_user(
            dni='automotor-admin',
            first_name='Administrativa',
            last_name='Sistema',
            password='automotor-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)
        auto = Auto.objects.get(numero=1)
        auto_archivado = Auto.objects.create(numero=20, activo=False)

        response = self.client.get(reverse('control_automotor'))
        self.assertNotContains(response, 'Administrar autos')
        self.assertNotContains(response, 'Choferes habilitados')
        self.assertNotContains(response, 'data-editar-auto')

        acciones = (
            {
                'accion': 'crear_auto',
                'marca': 'Fiat',
                'modelo': 'Cronos',
                'patente': 'AB123CD',
            },
            {
                'accion': 'editar_auto',
                'auto_id': auto.id,
                'marca': 'Toyota',
                'modelo': 'Corolla',
                'patente': 'AC456EF',
            },
            {'accion': 'eliminar_auto', 'auto_id': auto.id},
            {'accion': 'restaurar_auto', 'auto_id': auto_archivado.id},
        )
        for datos in acciones:
            with self.subTest(accion=datos['accion']):
                self.assertEqual(
                    self.client.post(
                        reverse('control_automotor'), datos
                    ).status_code,
                    403,
                )

        self.assertFalse(Auto.objects.filter(numero=5).exists())
        self.assertTrue(Auto.objects.filter(pk=auto.id, activo=True).exists())
        self.assertTrue(
            Auto.objects.filter(pk=auto_archivado.id, activo=False).exists()
        )

    def test_admin_can_create_free_destination_driver_but_cannot_dispatch_auto(self):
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
        self.assertEqual(response.status_code, 403)
        self.assertFalse(RegistroAutomotor.objects.filter(auto=auto).exists())

    def test_admin_can_view_status_but_cannot_operate_modules(self):
        admin = Usuario.objects.create_user(
            dni='automotor-view-only-admin',
            first_name='Admin',
            last_name='Consulta',
            password='automotor-view-only-admin',
            es_admin=True,
            is_staff=True,
        )
        oficina = Oficina.objects.create(
            nombre='Oficina Admin Global',
            edificio=self.edificio,
        )
        llave = Llave.objects.create(
            codigo_nfc='NFC-ADMIN-VIEW',
            oficina=oficina,
        )
        self.client.force_login(admin)

        dashboard = self.client.get(reverse('dashboard'))
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, llave.codigo_nfc)
        self.assertContains(
            dashboard,
            'El personal administrativo no puede entregar ni recibir llaves.',
        )
        self.assertNotContains(dashboard, 'input-nfc')

        bicicletero = self.client.get(reverse('bicicletero'))
        self.assertEqual(bicicletero.status_code, 200)
        self.assertContains(bicicletero, 'Estado de los números')
        self.assertContains(
            bicicletero,
            'El personal administrativo no puede asignar ni liberar espacios.',
        )
        self.assertNotContains(bicicletero, 'data-asignar-espacio')

        automotor = self.client.get(reverse('control_automotor'))
        self.assertEqual(automotor.status_code, 200)
        self.assertContains(automotor, 'Estado de los autos')
        self.assertContains(
            automotor,
            'El personal administrativo no puede registrar salidas ni devoluciones.',
        )
        self.assertNotContains(automotor, 'Administrar autos')
        self.assertNotContains(automotor, 'Choferes habilitados')
        self.assertNotContains(automotor, 'Registrar salida')
        self.assertNotContains(automotor, 'Registrar devolución')

        self.assertEqual(
            self.client.post(reverse('bicicletero'), {
                'accion': 'entregar',
                'numero': '1',
            }).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('bicicletero'), {
                'accion': 'devolver',
                'numero': '1',
            }).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('control_automotor'), {
                'accion': 'salida',
                'auto_id': Auto.objects.get(numero=1).id,
            }).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('control_automotor'), {
                'accion': 'devolucion',
                'auto_id': Auto.objects.get(numero=1).id,
            }).status_code,
            403,
        )

        body = json.dumps({'codigo_nfc': llave.codigo_nfc})
        self.assertEqual(
            self.client.post(
                reverse('procesar_nfc'),
                data=body,
                content_type='application/json',
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('buscar_autorizado'), {
                'identificador': 'no-importa',
            }).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('confirmar_retiro'),
                data=json.dumps({
                    'codigo_nfc': llave.codigo_nfc,
                    'identificador': 'no-importa',
                }),
                content_type='application/json',
            ).status_code,
            403,
        )

        self.assertFalse(RegistroBicicletero.objects.exists())
        self.assertFalse(RegistroAutomotor.objects.exists())
        self.assertFalse(RegistroMovimiento.objects.exists())

    def test_key_history_shows_required_fields_and_preserves_post_records(self):
        oficina = Oficina.objects.create(
            nombre='Oficina Puesto', edificio=self.edificio
        )
        puesto_llaves = PuestoSeguridad.objects.create(
            nombre='Puesto Llaves',
            edificio=self.edificio,
            modulo_llaves=True,
        )
        session = self.client.session
        session['puesto_id'] = puesto_llaves.id
        session.save()
        llave = Llave.objects.create(codigo_nfc='NFC-PUESTO', oficina=oficina)
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado Puesto',
            tipo='MAESTRANZA',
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
        self.assertEqual(movimiento.puesto_entrega, puesto_llaves)
        self.assertEqual(movimiento.puesto_recibe, puesto_llaves)
        historial = self.client.get(reverse('historial'))
        self.assertContains(historial, 'NFC-PUESTO')
        self.assertContains(historial, 'Oficina Puesto')
        self.assertContains(historial, self.edificio.nombre)
        self.assertContains(historial, 'Autorizado Puesto')
        self.assertContains(historial, 'Maestranza')
        self.assertContains(historial, 'P-001')
        self.assertNotContains(historial, 'Puesto de retiro')
        encabezados = historial.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertEqual(
            encabezados.index('<th>Fecha y hora de retiro</th>'),
            encabezados.index('<th>'),
        )
        historial_filtrado = self.client.get(reverse('historial'), {
            'edificio': self.edificio.nombre,
            'retiro': 'P-001',
        })
        self.assertEqual(historial_filtrado.status_code, 200)
        self.assertContains(historial_filtrado, 'NFC-PUESTO')

        admin = Usuario.objects.create_user(
            dni='key-post-export-admin',
            first_name='Admin',
            last_name='Reportes',
            password='key-post-export-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)
        pdf = self.client.get(reverse('exportar_pdf'))
        excel = self.client.get(reverse('exportar_excel'))
        rows = list(
            load_workbook(BytesIO(excel.content), read_only=True).active.values
        )
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertEqual(
            list(rows[0]),
            [
                'Fecha y hora de retiro',
                'Código de llave',
                'Oficina',
                'Edificio',
                'Retiró (Maestranza indicada)',
                'Legajo de quien retiró',
                'Agente que entregó',
                'Fecha y hora de devolución',
                'Devuelta por',
                'Legajo de quien devolvió',
                'Agente que recibió',
            ],
        )
        self.assertEqual(rows[1][1], 'NFC-PUESTO')
        self.assertEqual(rows[1][2], 'Oficina Puesto')
        self.assertEqual(rows[1][3], self.edificio.nombre)
        self.assertEqual(rows[1][4], 'Autorizado Puesto (Maestranza)')
        self.assertEqual(rows[1][5], 'P-001')
        self.assertEqual(rows[1][8], 'Autorizado Puesto (Maestranza)')
        self.assertEqual(rows[1][9], 'P-001')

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
            session = self.client.session
            session.pop('puesto_id', None)
            session.save()
            response = self.client.get(reverse('control_automotor'))

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Vista Global')
            self.assertContains(response, 'Vista de consulta. Para operar')
            self.assertNotContains(response, 'Registrar salida')
            self.assertNotContains(response, 'Registrar devolución')
            dashboard = self.client.get(reverse('dashboard'))
            self.assertEqual(dashboard.status_code, 200)
            self.assertNotContains(dashboard, 'input-nfc')
            bicicletero = self.client.get(reverse('bicicletero'))
            self.assertEqual(bicicletero.status_code, 200)
            self.assertNotContains(bicicletero, 'data-asignar-espacio')
            self.assertEqual(
                self.client.post(reverse('bicicletero'), {
                    'accion': 'entregar',
                }).status_code,
                403,
            )
            self.assertEqual(
                self.client.get(reverse('historial_automotor')).status_code, 200
            )
            self.assertNotContains(response, 'Cargar chofer')
            self.assertNotContains(response, 'Configuración')
            response = self.client.post(reverse('control_automotor'), {
                'accion': 'salida',
                'auto_id': Auto.objects.get(numero=1).id,
            })
            self.assertEqual(response.status_code, 403)

            puesto_operativo = PuestoSeguridad.objects.create(
                nombre=f'Puesto jerarquico {indice}',
                edificio=self.edificio,
                modulo_automotor=True,
            )
            self.client.post(
                reverse('seleccionar_puesto'),
                {'puesto_id': puesto_operativo.id},
            )
            chofer = Chofer.objects.create(
                nombre_completo=f'Chofer jerarquico {indice}',
                destino_libre=True,
            )
            auto = Auto.objects.get(numero=1)
            salida = self.client.post(reverse('control_automotor'), {
                'accion': 'salida',
                'auto_id': auto.id,
                'chofer': chofer.id,
                'destino': '',
            })
            self.assertRedirects(salida, reverse('control_automotor'))
            registro = RegistroAutomotor.objects.get(
                auto=auto, fecha_devolucion__isnull=True
            )
            self.assertEqual(registro.puesto_entrega, puesto_operativo)
            devolucion = self.client.post(reverse('control_automotor'), {
                'accion': 'devolucion',
                'auto_id': auto.id,
                'chofer': chofer.id,
                'llave_devuelta': 'True',
            })
            self.assertRedirects(devolucion, reverse('control_automotor'))
            registro.refresh_from_db()
            self.assertEqual(registro.puesto_recibe, puesto_operativo)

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
        autorizado = Autorizado.objects.create(
            nombre_completo='Chofer de historial',
            tipo='MAESTRANZA',
            legajo='CH-001',
            es_chofer=True,
        )
        chofer = Chofer.objects.create(
            autorizado=autorizado,
            nombre_completo='Chofer de historial',
        )
        registro = RegistroAutomotor.objects.create(
            auto=Auto.objects.get(numero=1),
            chofer_salida=chofer,
            destino='Archivo Central',
            agente_entrega=self.user,
            puesto_entrega=self.puesto,
        )
        RegistroAutomotor.objects.filter(pk=registro.pk).update(
            fecha_salida=datetime(
                2025, 1, 15, 12, 0, tzinfo=datetime_timezone.utc
            )
        )

        control = self.client.get(reverse('control_automotor'))
        historial = self.client.get(reverse('historial_automotor'))

        self.assertNotContains(control, 'Últimos movimientos')
        self.assertNotContains(control, 'Archivo Central')
        self.assertContains(control, reverse('historial_automotor'))
        self.assertContains(historial, 'Archivo Central')
        self.assertContains(historial, 'Chofer de historial')
        self.assertContains(historial, 'Legajo: CH-001')
        self.assertContains(historial, '15/01/2025 09:00')
        self.assertNotContains(historial, 'Puesto de salida')
        self.assertNotContains(historial, 'Puesto de devolución')
        encabezados = historial.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertEqual(
            encabezados.index('<th>Fecha y hora de salida</th>'),
            encabezados.index('<th>'),
        )

    def test_admin_can_download_filtered_automotor_history_as_pdf_and_excel(self):
        admin = Usuario.objects.create_user(
            dni='automotor-export-admin',
            first_name='Admin',
            last_name='Reportes',
            password='automotor-export-admin',
            es_admin=True,
            is_staff=True,
        )
        autorizado = Autorizado.objects.create(
            nombre_completo='Chofer Exportación',
            tipo='MAESTRANZA',
            legajo='CH-EXPORT',
            es_chofer=True,
        )
        chofer = Chofer.objects.create(
            autorizado=autorizado,
            nombre_completo='Chofer Exportación',
        )
        registro_incluido = RegistroAutomotor.objects.create(
            auto=Auto.objects.get(numero=1),
            chofer_salida=chofer,
            destino='Destino incluido',
            agente_entrega=admin,
        )
        RegistroAutomotor.objects.filter(pk=registro_incluido.pk).update(
            fecha_salida=datetime(
                2025, 1, 15, 12, 0, tzinfo=datetime_timezone.utc
            )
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
        self.assertEqual(rows[0][0], 'Fecha salida')
        self.assertEqual(rows[0][4], 'Legajo chofer salida')
        self.assertEqual(rows[1][4], 'CH-EXPORT')
        self.assertEqual(rows[1][0], '15/01/2025 09:00')
        self.assertNotIn('Puesto salida', rows[0])
        self.assertNotIn('Puesto devolución', rows[0])
        self.assertEqual(rows[1][5], 'Destino incluido')


class ConfiguracionPersonalTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user(
            dni='configuracion-personal-admin',
            first_name='Admin',
            last_name='Configuracion',
            password='configuracion-personal-admin',
            es_admin=True,
            is_staff=True,
        )
        self.edificio = Edificio.objects.create(nombre='Edificio Configuracion')
        self.oficina = Oficina.objects.create(
            nombre='Oficina Configuracion', edificio=self.edificio
        )
        self.client.force_login(self.admin)

    def test_personnel_modal_hides_dni_and_legajo_until_type_is_selected(self):
        response = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(response, 'id="campo-auth-dni" hidden')
        self.assertContains(response, 'id="campo-auth-legajo" hidden')

    def test_new_post_starts_without_modules_and_can_be_configured(self):
        response = self.client.post(reverse('configuracion_sistema'), {
            'crear_puesto': '',
            'nombre': 'Puesto Sin Módulos',
            'edificio': self.edificio.id,
        })

        self.assertRedirects(response, reverse('configuracion_sistema'))
        puesto = PuestoSeguridad.objects.get(nombre='Puesto Sin Módulos')
        self.assertFalse(puesto.modulo_llaves)
        self.assertFalse(puesto.modulo_bicicletero)
        self.assertFalse(puesto.modulo_automotor)

        response = self.client.post(
            reverse('editar_puesto', args=[puesto.id]),
            {
                'nombre': puesto.nombre,
                'edificio': self.edificio.id,
                'modulo_bicicletero': 'on',
                'modulo_automotor': 'on',
            },
        )

        self.assertRedirects(response, reverse('configuracion_sistema'))
        puesto.refresh_from_db()
        self.assertFalse(puesto.modulo_llaves)
        self.assertTrue(puesto.modulo_bicicletero)
        self.assertTrue(puesto.modulo_automotor)

    def test_admin_can_edit_auto_from_configuration(self):
        ultimo_numero = (
            Auto.objects.order_by('-numero').values_list(
                'numero', flat=True
            ).first()
            or 0
        )
        auto = Auto.objects.create(
            numero=ultimo_numero + 1,
            marca='Fiat',
            modelo='Cronos',
            patente='AB123CD',
        )

        response = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(response, 'Fiat Cronos')
        self.assertContains(
            response,
            reverse('editar_auto_configuracion', args=[auto.id]),
        )

        response = self.client.post(
            reverse('editar_auto_configuracion', args=[auto.id]),
            {
                'marca': 'Toyota',
                'modelo': 'Corolla',
                'patente': 'AC456EF',
            },
        )

        self.assertRedirects(response, reverse('configuracion_sistema'))
        auto.refresh_from_db()
        self.assertEqual(auto.marca, 'Toyota')
        self.assertEqual(auto.modelo, 'Corolla')
        self.assertEqual(auto.patente, 'AC456EF')

    def test_admin_can_create_auto_from_configuration_only(self):
        ultimo_numero = (
            Auto.objects.order_by('-numero').values_list(
                'numero', flat=True
            ).first()
            or 0
        )
        response = self.client.get(reverse('configuracion_sistema'))
        self.assertContains(response, 'Agregar auto')

        control = self.client.get(reverse('control_automotor'))
        self.assertNotContains(control, 'Administrar autos')

        response = self.client.post(reverse('configuracion_sistema'), {
            'crear_auto': '1',
            'marca': 'Fiat',
            'modelo': 'Cronos',
            'patente': 'AB123CD',
        })

        self.assertRedirects(response, reverse('configuracion_sistema'))
        auto = Auto.objects.get(numero=ultimo_numero + 1)
        self.assertEqual(auto.nombre_visible, 'Fiat Cronos')
        self.assertEqual(auto.patente, 'AB123CD')

    def test_auto_removal_from_configuration_preserves_history(self):
        def crear_auto(marca):
            numero = (
                Auto.objects.order_by('-numero').values_list(
                    'numero', flat=True
                ).first()
                or 0
            ) + 1
            return Auto.objects.create(numero=numero, marca=marca)

        auto_sin_historial = crear_auto('Temporal')
        response = self.client.post(
            reverse('configuracion_sistema'),
            {'eliminar_auto': auto_sin_historial.id},
        )
        self.assertRedirects(response, reverse('configuracion_sistema'))
        self.assertFalse(Auto.objects.filter(pk=auto_sin_historial.pk).exists())

        auto_con_historial = crear_auto('Histórico')
        chofer = Chofer.objects.create(nombre_completo='Chofer Histórico')
        registro = RegistroAutomotor.objects.create(
            auto=auto_con_historial,
            chofer_salida=chofer,
            fecha_devolucion=timezone.now(),
        )
        response = self.client.post(
            reverse('configuracion_sistema'),
            {'eliminar_auto': auto_con_historial.id},
        )
        self.assertRedirects(response, reverse('configuracion_sistema'))
        auto_con_historial.refresh_from_db()
        self.assertFalse(auto_con_historial.activo)
        self.assertTrue(RegistroAutomotor.objects.filter(pk=registro.pk).exists())
        self.assertContains(
            self.client.get(reverse('configuracion_sistema')),
            'Autos archivados',
        )
        response = self.client.post(
            reverse('configuracion_sistema'),
            {'restaurar_auto': auto_con_historial.id},
        )
        self.assertRedirects(response, reverse('configuracion_sistema'))
        auto_con_historial.refresh_from_db()
        self.assertTrue(auto_con_historial.activo)

        auto_en_uso = crear_auto('En uso')
        RegistroAutomotor.objects.create(
            auto=auto_en_uso,
            chofer_salida=chofer,
        )
        response = self.client.post(
            reverse('configuracion_sistema'),
            {'eliminar_auto': auto_en_uso.id},
        )
        self.assertRedirects(response, reverse('configuracion_sistema'))
        auto_en_uso.refresh_from_db()
        self.assertTrue(auto_en_uso.activo)

    def test_driver_creation_appears_in_configuration_list(self):
        response = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Chofer Configuracion',
            'tipo': 'PERSONAL',
            'oficina': self.oficina.id,
            'legajo': 'CF-001',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': '',
        })

        self.assertRedirects(response, reverse('configuracion_sistema'))
        response = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(response, 'Chofer Configuracion')
        self.assertContains(response, 'Legajo: CF-001')
        self.assertContains(response, 'Oficina Configuracion')
        self.assertContains(response, '1 persona ·')
        self.assertEqual(len(response.context['conductores']), 1)

    def test_invalid_authorized_form_reopens_modal_with_errors(self):
        Autorizado.objects.create(
            nombre_completo='Personal Existente',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='CF-002',
        )

        response = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Chofer Duplicado',
            'tipo': 'PERSONAL',
            'oficina': self.oficina.id,
            'legajo': 'CF-002',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, 'id="open-modal-marker" data-open-modal="modal-autorizado"'
        )
        self.assertTrue(response.context['form_autorizado'].errors)
        self.assertFalse(Autorizado.objects.filter(
            nombre_completo='Chofer Duplicado'
        ).exists())

    def test_office_summary_shows_active_staff_without_expanding_card(self):
        Autorizado.objects.create(
            nombre_completo='Personal Visible',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='CF-003',
        )
        Autorizado.objects.create(
            nombre_completo='Personal Archivado',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='CF-004',
            activo=False,
        )

        response = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(response, 'Personal Visible')
        self.assertNotContains(response, 'Personal Archivado')
        self.assertContains(response, 'aria-expanded="false"')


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
            nombre='Puesto 10',
            edificio=self.edificio,
            modulo_bicicletero=True,
            modulo_automotor=True,
        )
        self.client.force_login(self.user)
        self.seleccionar_puesto(self.puesto)

    def seleccionar_puesto(self, puesto):
        session = self.client.session
        session['puesto_id'] = puesto.id
        session.save()

    def test_dashboard_shows_bicicletero_for_puesto_10(self):
        response = self.client.get(reverse('dashboard'))

        self.assertRedirects(response, reverse('control_automotor'))
        response = self.client.get(reverse('control_automotor'))
        self.assertContains(response, reverse('bicicletero'))
        self.assertContains(response, 'Bicicletero')
        self.assertNotContains(response, 'Tablero de llaves')

    def test_historial_sidebar_links_to_bicicletero_returns(self):
        puesto_llaves = PuestoSeguridad.objects.create(
            nombre='Puesto Llaves',
            edificio=self.edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
        )
        self.seleccionar_puesto(puesto_llaves)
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
            puesto_entrega=self.puesto,
            nombre_entrega='Ana',
            apellido_entrega='Pérez',
            dni_entrega='12345678',
            es_personal_entrega=False,
            agente_entrega=self.user,
            fecha_devolucion=timezone.now(),
            agente_recibe=self.user,
            puesto_recibe=self.puesto,
        )
        RegistroBicicletero.objects.create(
            numero=2,
            puesto_entrega=self.puesto,
            nombre_entrega='Luis',
            apellido_entrega='Gómez',
            dni_entrega='87654321',
            es_personal_entrega=False,
            agente_entrega=self.user,
            fecha_devolucion=timezone.now(),
            agente_recibe=self.user,
            puesto_recibe=self.puesto,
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
        self.assertNotContains(response, 'Puesto de entrega')
        self.assertNotContains(response, 'Puesto de devolución')
        encabezados = response.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertEqual(
            encabezados.index('<th>Fecha y hora de entrega</th>'),
            encabezados.index('<th>'),
        )
        self.assertIn('<th>Fecha y hora de devolución</th>', encabezados)
        self.assertIn('<th>Quién devolvió</th>', encabezados)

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
        self.assertEqual(
            list(rows[0]),
            [
                'Fecha y hora de entrega',
                'Espacio',
                'Quién retiró',
                'DNI',
                'Personal / sector',
                'Agente que entregó',
                'Fecha y hora de devolución',
                'Quién devolvió',
                'DNI de quien devolvió',
                'Personal / sector',
                'Agente que recibió',
            ],
        )
        self.assertNotIn('Puesto entrega', rows[0])
        self.assertNotIn('Puesto devolución', rows[0])
        self.assertEqual(rows[1][1], 3)
        self.assertEqual(rows[1][4], 'Sí — Sistemas')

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
            nombre='Puesto 9',
            edificio=self.edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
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


class ReportesLlavesTests(TestCase):
    def setUp(self):
        self.agente = Usuario.objects.create_user(
            dni='reportes-agente',
            first_name='Agente',
            last_name='Reportante',
            password='reportes-agente',
        )
        self.edificio = Edificio.objects.create(nombre='Edificio Reportes')
        self.oficina = Oficina.objects.create(
            nombre='Oficina Reportes', edificio=self.edificio
        )
        self.puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Reportes',
            edificio=self.edificio,
            modulo_llaves=True,
        )
        self.llave_en_uso = Llave.objects.create(
            codigo_nfc='NFC-EN-USO',
            oficina=self.oficina,
            estado='En Uso',
        )
        self.llave_disponible = Llave.objects.create(
            codigo_nfc='NFC-DISPONIBLE',
            oficina=self.oficina,
        )
        self.client.force_login(self.agente)
        session = self.client.session
        session['puesto_id'] = self.puesto.id
        session.save()

    def test_agent_reports_only_in_use_keys_without_changing_key_state(self):
        dashboard = self.client.get(reverse('dashboard'))

        self.assertContains(dashboard, 'aria-label="Reportar llave NFC-EN-USO"')
        self.assertContains(dashboard, 'name="motivo"')
        self.assertNotContains(dashboard, 'name="tipo"')
        self.assertNotContains(
            dashboard, 'aria-label="Reportar llave NFC-DISPONIBLE"'
        )

        response = self.client.post(
            reverse('reportar_llave', args=[self.llave_en_uso.id]),
            {'motivo': 'La llave se perdió durante el turno.'},
        )

        self.assertRedirects(response, reverse('dashboard'))
        reporte = ReporteLlave.objects.get(llave=self.llave_en_uso)
        self.assertEqual(reporte.motivo, 'La llave se perdió durante el turno.')
        self.assertEqual(reporte.reportante, self.agente)
        self.assertEqual(reporte.reportante_nombre, 'Agente Reportante')
        self.assertFalse(reporte.revisiones.exists())
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, 'badge-llave-reportada">Reportada')
        self.assertNotContains(
            dashboard, 'aria-label="Reportar llave NFC-EN-USO"'
        )
        self.llave_en_uso.refresh_from_db()
        self.assertEqual(self.llave_en_uso.estado, 'En Uso')

        response = self.client.get(reverse('reportes_llaves'))
        self.assertEqual(response.status_code, 403)
        response = self.client.get(reverse('historial_reportes_llaves'))
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            reverse('reportar_llave', args=[self.llave_disponible.id]),
            {'motivo': 'La llave se rompió.'},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(ReporteLlave.objects.count(), 1)

    def test_reported_key_stays_marked_after_becoming_available(self):
        ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave fue reportada como perdida.',
        )
        self.llave_en_uso.estado = 'Disponible'
        self.llave_en_uso.save(update_fields=['estado'])

        dashboard = self.client.get(reverse('dashboard'))

        self.assertContains(dashboard, 'NFC-EN-USO')
        self.assertNotContains(dashboard, 'badge-llave-reportada">Reportada')
        self.assertNotContains(
            dashboard, 'aria-label="Reportar llave NFC-EN-USO"'
        )

    def test_agent_cannot_submit_an_empty_report_reason(self):
        response = self.client.post(
            reverse('reportar_llave', args=[self.llave_en_uso.id]),
            {'motivo': '   '},
        )

        self.assertRedirects(response, reverse('dashboard'))
        self.assertFalse(ReporteLlave.objects.exists())

    def test_jefatura_report_link_is_hidden_without_key_module(self):
        jefatura = Usuario.objects.create_user(
            dni='reportes-jefe-puesto-sin-llaves',
            first_name='Jefa',
            last_name='Puesto',
            password='reportes-jefe-puesto-sin-llaves',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        puesto_sin_llaves = PuestoSeguridad.objects.create(
            nombre='Puesto 14',
            edificio=self.edificio,
            modulo_llaves=False,
        )
        self.client.force_login(jefatura)
        session = self.client.session
        session['puesto_id'] = puesto_sin_llaves.id
        session.save()

        response = self.client.get(reverse('reportes_llaves'))

        self.assertNotContains(
            response, f'href="{reverse("reportes_llaves")}"'
        )

        session = self.client.session
        session.pop('puesto_id', None)
        session.save()
        response_global = self.client.get(reverse('reportes_llaves'))
        self.assertContains(
            response_global, f'href="{reverse("reportes_llaves")}"'
        )

    def test_all_jefaturas_can_review_and_comment_on_reports(self):
        reporte = ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave todavía no fue devuelta.',
        )
        jefaturas = [
            ('SUBDIRECTOR', '', ''),
            ('JEFE_DEPARTAMENTO', 'SEGURIDAD', ''),
            ('JEFE_DIVISION', 'SEGURIDAD', 'SEGURIDAD_MANANA'),
        ]

        for indice, (nivel, departamento, division) in enumerate(jefaturas):
            usuario = Usuario.objects.create_user(
                dni=f'reportes-jefatura-{indice}',
                first_name='Jefatura',
                last_name=str(indice),
                password=f'reportes-jefatura-{indice}',
                nivel_jerarquico=nivel,
                departamento=departamento,
                division=division,
            )
            self.client.force_login(usuario)
            dashboard = self.client.get(reverse('dashboard'))
            self.assertContains(dashboard, reverse('reportes_llaves'))
            self.assertContains(
                dashboard, reverse('historial_reportes_llaves')
            )
            self.assertContains(dashboard, 'badge-llave-reportada">Reportada')
            response = self.client.get(reverse('reportes_llaves'))
            self.assertContains(response, 'NFC-EN-USO')
            self.assertContains(response, 'Oficina Reportes')
            self.assertContains(response, 'Edificio Reportes')
            self.assertContains(response, 'La llave todavía no fue devuelta.')

            comentario = f'Comentario de la jefatura {indice}.'
            response = self.client.post(reverse('reportes_llaves'), {
                'accion': 'comentario',
                'reporte_id': reporte.id,
                'comentario': comentario,
            })
            self.assertRedirects(response, reverse('reportes_llaves'))
            self.assertEqual(
                list(reporte.revisiones.values_list('comentario', flat=True)),
                [
                    f'Comentario de la jefatura {numero}.'
                    for numero in range(indice + 1)
                ],
            )

        response = self.client.get(reverse('reportes_llaves'))
        for indice in range(len(jefaturas)):
            self.assertContains(
                response, f'Comentario de la jefatura {indice}.'
            )
            self.assertContains(response, f'Jefatura {indice}')
        reporte.refresh_from_db()
        self.assertEqual(reporte.revisiones.count(), len(jefaturas))

    def test_jefatura_must_add_a_comment_to_mark_a_report_seen(self):
        reporte = ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave se rompió.',
        )
        jefatura = Usuario.objects.create_user(
            dni='reportes-jefe-sin-comentario',
            first_name='Jefa',
            last_name='Seguridad',
            password='reportes-jefe-sin-comentario',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.client.force_login(jefatura)

        response = self.client.post(reverse('reportes_llaves'), {
            'accion': 'comentario',
            'reporte_id': reporte.id,
            'comentario': '   ',
        })

        self.assertRedirects(response, reverse('reportes_llaves'))
        reporte.refresh_from_db()
        self.assertFalse(reporte.revisiones.exists())

    def test_jefatura_can_close_report_and_find_it_in_history(self):
        reporte = ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave fue reportada como perdida.',
        )
        jefatura = Usuario.objects.create_user(
            dni='reportes-jefe-cierre',
            first_name='Jefa',
            last_name='Cierre',
            password='reportes-jefe-cierre',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.client.force_login(jefatura)

        response = self.client.post(reverse('reportes_llaves'), {
            'accion': 'cerrar',
            'reporte_id': reporte.id,
            'motivo_cierre': 'La llave fue encontrada y no requiere cambio.',
        })

        self.assertRedirects(response, reverse('reportes_llaves'))
        reporte.refresh_from_db()
        self.assertIsNotNone(reporte.fecha_cierre)
        self.assertEqual(reporte.cerrado_por, jefatura)
        self.assertEqual(
            reporte.motivo_cierre,
            'La llave fue encontrada y no requiere cambio.',
        )
        reportes_abiertos = self.client.get(reverse('reportes_llaves'))
        self.assertNotContains(reportes_abiertos, 'NFC-EN-USO')
        self.assertContains(reportes_abiertos, 'class="menu-historial-toggle"')
        self.assertContains(reportes_abiertos, 'Historial')
        self.assertContains(
            reportes_abiertos, reverse('historial_reportes_llaves')
        )
        historial = self.client.get(reverse('historial_reportes_llaves'))
        self.assertContains(historial, 'NFC-EN-USO')
        self.assertContains(
            historial, 'La llave fue encontrada y no requiere cambio.'
        )
        self.assertContains(historial, 'Jefa Cierre')

    def test_jefatura_must_provide_a_reason_to_close_report(self):
        reporte = ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave fue reportada como perdida.',
        )
        jefatura = Usuario.objects.create_user(
            dni='reportes-jefe-cierre-sin-motivo',
            first_name='Jefa',
            last_name='Sin Motivo',
            password='reportes-jefe-cierre-sin-motivo',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.client.force_login(jefatura)

        response = self.client.post(reverse('reportes_llaves'), {
            'accion': 'cerrar',
            'reporte_id': reporte.id,
            'motivo_cierre': '   ',
        })

        self.assertRedirects(response, reverse('reportes_llaves'))
        reporte.refresh_from_db()
        self.assertIsNone(reporte.fecha_cierre)
        self.assertEqual(reporte.motivo_cierre, '')

    def test_returning_key_closes_reports_and_moves_them_to_history(self):
        reporte = ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave todavía no fue devuelta.',
        )
        autorizado = Autorizado.objects.create(
            nombre_completo='Persona que devuelve',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='LEG-DEVOLUCION-REPORTES',
        )
        RegistroMovimiento.objects.create(
            llave=self.llave_en_uso,
            autorizado=autorizado,
            agente_entrega=self.agente,
        )

        response = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave_en_uso.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )

        self.assertEqual(response.json()['status'], 'success')
        reporte.refresh_from_db()
        self.assertIsNotNone(reporte.fecha_cierre)
        self.assertEqual(reporte.cerrado_por, self.agente)
        self.assertEqual(reporte.motivo_cierre, 'Llave devuelta')
        self.llave_en_uso.refresh_from_db()
        self.assertEqual(self.llave_en_uso.estado, 'Disponible')

        jefatura = Usuario.objects.create_user(
            dni='reportes-jefe-devolucion',
            first_name='Jefe',
            last_name='Consulta',
            password='reportes-jefe-devolucion',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.client.force_login(jefatura)
        self.assertNotContains(
            self.client.get(reverse('reportes_llaves')), 'NFC-EN-USO'
        )
        historial = self.client.get(reverse('historial_reportes_llaves'))
        self.assertContains(historial, 'NFC-EN-USO')
        self.assertContains(historial, 'Llave devuelta')

    def test_report_protects_key_from_deletion(self):
        ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave se perdió.',
        )
        admin = Usuario.objects.create_user(
            dni='reportes-admin',
            first_name='Admin',
            last_name='Reportes',
            password='reportes-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.get(
            reverse('eliminar_llave', args=[self.llave_en_uso.id])
        )

        self.assertRedirects(response, reverse('configuracion_sistema'))
        self.assertTrue(Llave.objects.filter(pk=self.llave_en_uso.id).exists())
        self.assertTrue(ReporteLlave.objects.exists())


class HistorialAdminTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user(
            dni='historial-admin',
            first_name='Admin',
            last_name='Historial',
            password='historial-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(self.admin)
        auto = Auto.objects.get(numero=1)
        chofer = Chofer.objects.create(nombre_completo='Chofer de prueba')
        self.registro_automotor = RegistroAutomotor.objects.create(
            auto=auto,
            chofer_salida=chofer,
            destino='Prueba',
        )
        self.registro_bicicletero = RegistroBicicletero.objects.create(
            numero=1,
            nombre_entrega='Ana',
            apellido_entrega='Pérez',
            dni_entrega='30123456',
            es_personal_entrega=False,
            agente_entrega=self.admin,
        )
        edificio = Edificio.objects.create(nombre='Edificio Reporte Admin')
        oficina = Oficina.objects.create(
            nombre='Oficina Reporte Admin', edificio=edificio
        )
        llave = Llave.objects.create(
            codigo_nfc='NFC-REPORTE-ADMIN',
            oficina=oficina,
        )
        self.reporte_llave = ReporteLlave.objects.create(
            llave=llave,
            reportante_nombre='Agente Reportante',
            motivo='La llave se perdió.',
        )

    def test_histories_are_visible_and_deletable_in_admin(self):
        response = self.client.get(reverse('admin:index'))
        self.assertContains(response, 'Registro movimientos')
        self.assertContains(response, 'Reportes de llaves')
        self.assertContains(response, 'Registro bicicletero')
        self.assertContains(response, 'Registro automotor')

        for model_name, date_field, next_field in (
            ('registromovimiento', 'fecha_hora_retiro', 'codigo_llave'),
            ('reportellave', 'fecha_reporte', 'reportante_nombre'),
            ('registrobicicletero', 'fecha_entrega', 'numero'),
            ('registroautomotor', 'fecha_salida', 'auto'),
        ):
            response = self.client.get(
                reverse(f'admin:puesto_{model_name}_changelist')
            )
            self.assertEqual(response.status_code, 200)
            display_fields = [
                field for field in response.context['cl'].list_display
                if field != 'action_checkbox'
            ]
            self.assertEqual(
                display_fields[:2],
                [date_field, next_field],
            )

        registros = (
            (
                'reportellave',
                self.reporte_llave,
                ReporteLlave,
            ),
            (
                'registrobicicletero',
                self.registro_bicicletero,
                RegistroBicicletero,
            ),
            (
                'registroautomotor',
                self.registro_automotor,
                RegistroAutomotor,
            ),
        )

        for model_name, registro, model in registros:
            with self.subTest(model=model_name):
                lista = reverse(
                    f'admin:puesto_{model_name}_changelist'
                )
                response = self.client.get(lista)
                self.assertEqual(response.status_code, 200)

                response = self.client.post(
                    reverse(
                        f'admin:puesto_{model_name}_delete',
                        args=[registro.pk],
                    ),
                    {'post': 'yes'},
                )

                self.assertEqual(response.status_code, 302)
                self.assertFalse(model.objects.filter(pk=registro.pk).exists())
