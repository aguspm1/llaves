from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from .forms import AutorizadoForm
from .models import Autorizado, Usuario, PuestoSeguridad, Edificio, Oficina, Llave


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
            },
            follow=True,
        )

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any(msg.message == 'Usuario creado correctamente.' for msg in messages))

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
