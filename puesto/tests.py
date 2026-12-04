from datetime import datetime, timedelta, timezone as datetime_timezone
from io import BytesIO, StringIO
import json
import tempfile
from unittest.mock import patch

from django.contrib import admin
from django.contrib.messages import get_messages
from django.core.management import call_command
from django.db import IntegrityError
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader

from .forms import AutorizadoForm, RegistroUsuarioForm
from .models import (
    ActaHallazgo,
    Auto,
    Autorizado,
    Chofer,
    Edificio,
    Llave,
    Oficina,
    PuestoSeguridad,
    RegistroAutomotor,
    RegistroBicicletero,
    RegistroFaja,
    RegistroMovimiento,
    RegistroVisita,
    ReporteLlave,
    Usuario,
)
from .pisos import clave_orden_piso, etiqueta_piso, piso_por_codigo_ec


class PisosEspacioCulturalTests(SimpleTestCase):
    def test_prefijos_ec_se_convierten_en_niveles_y_se_ordenan(self):
        casos = [
            ('EC-200', 'Segundo subsuelo'),
            ('EC-100', 'Primer subsuelo'),
            ('EC000', 'Planta baja'),
            ('EC100', 'Entrepiso'),
            ('EC200', 'Primer piso'),
            ('EC300', 'Segundo piso'),
            ('EC400', 'Tercer piso'),
            ('EC500', 'Terraza / Azotea'),
        ]

        for codigo, piso in casos:
            with self.subTest(codigo=codigo):
                self.assertEqual(piso_por_codigo_ec(codigo), piso)

        self.assertEqual(piso_por_codigo_ec('EP100'), '')
        self.assertEqual(
            sorted((piso for _, piso in casos), key=clave_orden_piso),
            [piso for _, piso in casos],
        )
        self.assertEqual(etiqueta_piso('Segundo subsuelo'), 'Segundo subsuelo')
        self.assertEqual(etiqueta_piso('2'), 'Piso 2')


class ImportarLlavesConPisoTests(TestCase):
    def test_importador_separa_igual_nombre_por_piso(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Hoja1'
        sheet.append(('Código', 'Oficina'))
        sheet.append(('1° SUBSUELO', None))
        sheet.append(('EC-100', 'Baño'))
        sheet.append(('2° SUBSUELO', None))
        sheet.append(('EC-200', 'Baño'))
        sheet.append(('PLANTA BAJA', None))
        sheet.append(('EC100', 'Baño'))

        with tempfile.TemporaryDirectory() as directorio:
            ruta = f'{directorio}\\oficinas.xlsx'
            workbook.save(ruta)
            call_command('importar_llaves', ruta, stdout=StringIO())

        edificio = Edificio.objects.get(nombre='Espacio Cultural Alsina 1835')
        self.assertCountEqual(
            Oficina.objects.filter(edificio=edificio).values_list(
                'piso', flat=True
            ),
            ['Primer subsuelo', 'Segundo subsuelo', 'Entrepiso'],
        )


class PruebasApiNfcYGeneralTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            dni='12345678',
            first_name='Usuario',
            last_name='Prueba',
            password='12345678',
        )

    def test_procesar_nfc_con_json_invalido_devuelve_error(self):
        self.client.force_login(self.usuario)

        respuesta = self.client.post(
            '/api/procesar-nfc/',
            data='no-es-json',
            content_type='application/json',
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertJSONEqual(
            respuesta.content,
            {'status': 'error', 'mensaje': 'Formato JSON inválido'},
        )

    def test_procesar_nfc_sin_codigo_devuelve_error_claro(self):
        self.client.force_login(self.usuario)

        respuesta = self.client.post(
            '/api/procesar-nfc/',
            data='{}',
            content_type='application/json',
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertJSONEqual(
            respuesta.content,
            {'status': 'error', 'mensaje': 'Ingrese un código NFC válido'},
        )

    def test_archivar_usuario_requiere_post(self):
        admin = Usuario.objects.create_user(
            dni='admin01',
            first_name='Admin',
            last_name='Sistema',
            password='admin01',
            es_admin=True,
            is_staff=True,
        )
        otro_usuario = Usuario.objects.create_user(
            dni='user02',
            first_name='Usuario',
            last_name='Dos',
            password='user02',
        )
        self.client.force_login(admin)

        respuesta = self.client.get(reverse('archivar_usuario', args=[otro_usuario.id]))

        self.assertEqual(respuesta.status_code, 405)
        otro_usuario.refresh_from_db()
        self.assertTrue(otro_usuario.is_active)

    def test_archivar_autorizado_requiere_post(self):
        admin = Usuario.objects.create_user(
            dni='admin02',
            first_name='Admin',
            last_name='Sistema',
            password='admin02',
            es_admin=True,
            is_staff=True,
        )
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado Prueba',
            tipo='PERSONAL',
            activo=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.get(reverse('archivar_autorizado', args=[autorizado.id]))

        self.assertEqual(respuesta.status_code, 405)
        autorizado.refresh_from_db()
        self.assertTrue(autorizado.activo)

    def test_crear_usuario_muestra_mensaje_de_exito(self):
        admin = Usuario.objects.create_user(
            dni='admin03',
            first_name='Admin',
            last_name='Sistema',
            password='admin03',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.post(
            reverse('registrar_usuario'),
            {
                'rol': 'AGENTE',
                'dni': '55555555',
                'first_name': 'Ana',
                'last_name': 'Pérez',
                'legajo': 'L-100',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
            },
            follow=True,
        )

        mensajes = list(get_messages(respuesta.wsgi_request))
        self.assertTrue(any(m.message == 'Usuario creado correctamente.' for m in mensajes))

    def test_nuevo_subdirector_puede_iniciar_sesion_con_dni_como_clave(self):
        admin = Usuario.objects.create_user(
            dni='subdirector-login-admin',
            first_name='Admin',
            last_name='Sistema',
            password='subdirector-login-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': '87654321',
            'first_name': 'Subdirectora',
            'last_name': 'Nueva',
            'legajo': 'SD-001',
            'turno': '',
            'nivel_jerarquico': 'SUBDIRECTOR',
            'departamento': '',
        })

        self.assertRedirects(respuesta, reverse('registrar_usuario'))
        self.client.logout()

        respuesta = self.client.post(reverse('login'), {
            'username': '87654321',
            'password': '87654321',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            self.client.session['_auth_user_id'],
            str(Usuario.objects.get(dni='87654321').pk),
        )

    def test_editar_usuario_actualiza_clave_al_dni_vigente(self):
        admin = Usuario.objects.create_user(
            dni='editar-agente-login-admin',
            first_name='Admin',
            last_name='Acceso',
            password='editar-agente-login-admin',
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

        respuesta = self.client.post(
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
            },
        )

        self.assertRedirects(respuesta, reverse('registrar_usuario'))
        agente.refresh_from_db()
        self.assertEqual(agente.dni, '22222222')
        self.assertTrue(agente.check_password('22222222'))
        self.client.logout()

        ingreso = self.client.post(reverse('login'), {
            'username': '22222222',
            'password': '22222222',
        })
        self.assertEqual(ingreso.status_code, 302)
        self.assertEqual(
            self.client.session['_auth_user_id'],
            str(agente.pk),
        )
        self.client.force_login(admin)

        usuario_con_clave_propia = Usuario.objects.create_user(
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
        respuesta = self.client.post(
            reverse('editar_usuario', args=[usuario_con_clave_propia.id]),
            {
                'rol': 'AGENTE',
                'dni': '55555555',
                'first_name': 'Agente',
                'last_name': 'Clave propia',
                'legajo': 'L555',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
            },
        )
        self.assertRedirects(respuesta, reverse('registrar_usuario'))
        usuario_con_clave_propia.refresh_from_db()
        self.assertTrue(usuario_con_clave_propia.check_password('55555555'))
        self.assertFalse(usuario_con_clave_propia.check_password('clave-propia'))

        usuario_con_clave_anterior = Usuario.objects.create_user(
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
        respuesta = self.client.post(
            reverse('editar_usuario', args=[usuario_con_clave_anterior.id]),
            {
                'rol': 'AGENTE',
                'dni': '33333333',
                'first_name': 'Agente',
                'last_name': 'Pendiente',
                'legajo': 'L333',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
            },
        )

        self.assertRedirects(respuesta, reverse('registrar_usuario'))
        usuario_con_clave_anterior.refresh_from_db()
        self.assertTrue(usuario_con_clave_anterior.check_password('33333333'))

    def test_formulario_registro_usuario_expone_opciones_jerarquicas(self):
        admin = Usuario.objects.create_user(
            dni='jerarquia-form-admin',
            first_name='Admin',
            last_name='Sistema',
            password='jerarquia-form-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.get(reverse('registrar_usuario'))

        self.assertContains(respuesta, '/static/puesto/js/main.js?v=2')
        self.assertContains(respuesta, 'Cargo jerárquico')
        self.assertContains(respuesta, 'Subdirector/a')
        self.assertContains(respuesta, 'Turnos Especiales')
        self.assertContains(respuesta, 'Área / equipo al que pertenece')
        self.assertContains(respuesta, 'Turno de guardia')
        formulario_agente = RegistroUsuarioForm()
        self.assertEqual(
            formulario_agente.fields['departamento'].label,
            'Área / equipo al que pertenece',
        )
        self.assertIn(
            ('SEGURIDAD', 'Seguridad'),
            formulario_agente.fields['departamento'].choices,
        )
        formulario_jefatura = RegistroUsuarioForm(
            data={'nivel_jerarquico': 'JEFE_DEPARTAMENTO'}
        )
        self.assertEqual(
            formulario_jefatura.fields['departamento'].label,
            'Departamento a cargo',
        )
        self.assertEqual(
            formulario_agente.fields['turno'].widget.attrs[
                'data-turnos-por-departamento'
            ],
            '{"SEGURIDAD": ["MANANA", "TARDE", "NOCHE_1", "NOCHE_2"], '
            '"TURNOS_ESPECIALES": ["ESPECIAL_DIURNO", "ESPECIAL_TARDE", '
            '"ESPECIAL_NOCTURNO"]}',
        )

    def test_alta_maneja_error_de_integridad_por_legajo_duplicado(self):
        admin = Usuario.objects.create_user(
            dni='legajo-duplicado-admin',
            first_name='Admin',
            last_name='Sistema',
            password='legajo-duplicado-admin',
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
            respuesta = self.client.post(reverse('registrar_usuario'), {
                'rol': 'AGENTE',
                'dni': '99887766',
                'first_name': 'Nuevo',
                'last_name': 'Usuario',
                'legajo': 'L-999',
                'turno': 'MANANA',
                'nivel_jerarquico': 'AGENTE',
                'departamento': 'SEGURIDAD',
            })

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            'Ya existe un usuario con este número de legajo.',
        )
        self.assertContains(
            respuesta,
            'id="open-modal-marker" data-open-modal="modal-usuario"',
        )
        self.assertIn('legajo', respuesta.context['form'].errors)

    def test_alta_muestra_error_si_el_legajo_ya_existe(self):
        admin = Usuario.objects.create_user(
            dni='legajo-existente-admin',
            first_name='Admin',
            last_name='Sistema',
            password='legajo-existente-admin',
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

        respuesta = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': '87654321',
            'first_name': 'Nuevo',
            'last_name': 'Usuario',
            'legajo': 'L-998',
            'turno': 'MANANA',
            'nivel_jerarquico': 'AGENTE',
            'departamento': 'SEGURIDAD',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            'Ya existe un usuario con este número de legajo.',
        )
        self.assertIn('legajo', respuesta.context['form'].errors)

    def test_pantalla_registro_muestra_organigrama_jerarquico(self):
        admin = Usuario.objects.create_user(
            dni='organigrama-admin',
            first_name='Admin',
            last_name='Sistema',
            password='organigrama-admin',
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
            turno='MANANA',
        )
        agente = Usuario.objects.create_user(
            dni='agente-manana',
            first_name='Ana',
            last_name='Agente',
            password='agente-manana',
            nivel_jerarquico='AGENTE',
            departamento='SEGURIDAD',
            division='SEGURIDAD_MANANA',
            turno='MANANA',
        )
        self.client.force_login(admin)

        respuesta = self.client.get(reverse('registrar_usuario'))

        organigrama = respuesta.context['organigrama']
        self.assertContains(respuesta, 'Organigrama institucional')
        self.assertContains(respuesta, '<details class="organigrama-persona">')
        self.assertContains(
            respuesta, '<summary class="organigrama-persona-nombre">'
        )
        self.assertContains(respuesta, '<div class="organigrama-persona-menu">')
        self.assertContains(
            respuesta,
            'Seleccione un nombre para ver las opciones de edición y archivo.',
        )
        self.assertContains(respuesta, 'División Administrativa')
        self.assertContains(respuesta, 'Personal de seguridad')
        self.assertContains(respuesta, '+ Agregar personal')
        self.assertContains(respuesta, 'Subdirección')
        self.assertContains(respuesta, subdirectora.get_full_name())
        self.assertContains(respuesta, jefa_seguridad.get_full_name())
        self.assertContains(respuesta, jefa_especiales.get_full_name())
        self.assertEqual(organigrama['administrativos'], [admin])
        self.assertNotContains(respuesta, 'Usuarios Activos')
        self.assertContains(
            respuesta, reverse('editar_usuario', args=[agente.id])
        )
        self.assertContains(
            respuesta, reverse('archivar_usuario', args=[agente.id])
        )
        self.assertEqual(len(organigrama['departamentos'][0]['turnos']), 4)
        self.assertEqual(len(organigrama['departamentos'][1]['turnos']), 3)
        self.assertEqual(
            organigrama['departamentos'][0]['turnos'][0]['jefaturas'],
            [jefa_division],
        )
        self.assertEqual(
            organigrama['departamentos'][0]['turnos'][0]['agentes'],
            [agente],
        )

    def test_turno_es_obligatorio_solo_para_jefes_de_division_y_agentes(self):
        roles_sin_turno = [
            ('AGENTE', 'SUBDIRECTOR', ''),
            ('AGENTE', 'JEFE_DEPARTAMENTO', 'SEGURIDAD'),
            ('ADMIN', 'AGENTE', ''),
        ]
        for indice, (rol, nivel, departamento) in enumerate(roles_sin_turno):
            formulario = RegistroUsuarioForm(data={
                'rol': rol,
                'dni': f'9000000{indice}',
                'first_name': 'Persona',
                'last_name': 'SinTurno',
                'legajo': f'ST-{indice}' if rol == 'AGENTE' else '',
                'turno': '',
                'nivel_jerarquico': nivel,
                'departamento': departamento,
            })

            self.assertTrue(formulario.is_valid(), formulario.errors)
            self.assertIsNone(formulario.cleaned_data['turno'])

        for indice, nivel in enumerate(['JEFE_DIVISION', 'AGENTE'], start=3):
            formulario = RegistroUsuarioForm(data={
                'rol': 'AGENTE',
                'dni': f'9000000{indice}',
                'first_name': 'Persona',
                'last_name': 'ConTurno',
                'legajo': f'CT-{indice}',
                'turno': '',
                'nivel_jerarquico': nivel,
                'departamento': 'SEGURIDAD',
            })

            self.assertFalse(formulario.is_valid())
            self.assertIn('turno', formulario.errors)

    def test_turno_debe_corresponder_al_area_seleccionada(self):
        formulario = RegistroUsuarioForm(data={
            'rol': 'AGENTE',
            'dni': '90000099',
            'first_name': 'Persona',
            'last_name': 'TurnoIncompatible',
            'legajo': 'CT-99',
            'turno': 'ESPECIAL_DIURNO',
            'nivel_jerarquico': 'AGENTE',
            'departamento': 'SEGURIDAD',
        })

        self.assertFalse(formulario.is_valid())
        self.assertIn('turno', formulario.errors)
        self.assertIn(
            'Seleccione un turno correspondiente al área elegida.',
            formulario.errors['turno'],
        )

    def test_turnos_incluyen_turnos_especiales(self):
        turnos = dict(Usuario.TURNO_CHOICES)
        self.assertIn('NOCHE_1', turnos)
        self.assertIn('NOCHE_2', turnos)
        self.assertIn('ESPECIAL_DIURNO', turnos)
        self.assertIn('ESPECIAL_TARDE', turnos)
        self.assertIn('ESPECIAL_NOCTURNO', turnos)

    def test_tablero_muestra_puesto_activo_de_sesion(self):
        edificio = Edificio.objects.create(nombre='Edificio Norte')
        puesto = PuestoSeguridad.objects.create(
            nombre='Recepción Norte',
            edificio=edificio,
            modulo_llaves=True,
        )
        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

        respuesta = self.client.get(reverse('dashboard'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Recepción Norte')
        self.assertContains(respuesta, 'Edificio Norte')

    def test_archivar_oficina_la_marca_como_inactiva(self):
        admin = Usuario.objects.create_user(
            dni='admin04',
            first_name='Admin',
            last_name='Sistema',
            password='admin04',
            es_admin=True,
            is_staff=True,
        )
        edificio = Edificio.objects.create(nombre='Edificio Oeste')
        oficina = Oficina.objects.create(nombre='Oficina 200', edificio=edificio, activo=True)
        self.client.force_login(admin)

        respuesta = self.client.post(reverse('archivar_oficina', args=[oficina.id]))

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        oficina.refresh_from_db()
        self.assertFalse(oficina.activo)

    def test_archivar_llave_la_marca_como_inactiva(self):
        admin = Usuario.objects.create_user(
            dni='admin05',
            first_name='Admin',
            last_name='Sistema',
            password='admin05',
            es_admin=True,
            is_staff=True,
        )
        edificio = Edificio.objects.create(nombre='Edificio Este')
        oficina = Oficina.objects.create(nombre='Oficina 300', edificio=edificio, activo=True)
        llave = Llave.objects.create(codigo_nfc='LLAVE-TEST', oficina=oficina, activo=True)
        self.client.force_login(admin)

        respuesta = self.client.post(reverse('archivar_llave', args=[llave.id]))

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        llave.refresh_from_db()
        self.assertFalse(llave.activo)

    def test_alta_autorizado_valida_oficina_legajo_y_dni_segun_tipo(self):
        edificio = Edificio.objects.create(nombre='Edificio Sur')
        oficina = Oficina.objects.create(nombre='Oficina 101', edificio=edificio)
        Autorizado.objects.create(
            nombre_completo='Ana Pérez',
            tipo='PERSONAL',
            oficina=oficina,
            legajo='L-001',
            activo=True,
        )

        formulario = AutorizadoForm(data={
            'nombre_completo': 'Luis Gómez',
            'tipo': 'PERSONAL',
            'oficina': oficina.id,
            'legajo': 'L-002',
        })

        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(formulario.cleaned_data['oficina'], oficina)
        self.assertIsNone(formulario.cleaned_data['dni'])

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


class PersonalSinOficinaTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            dni='personal-sin-oficina-agente',
            first_name='Agente',
            last_name='Puesto',
            password='personal-sin-oficina-agente',
        )
        edificio = Edificio.objects.create(nombre='Edificio Personal Global')
        self.oficina_asignada = Oficina.objects.create(
            nombre='Oficina Asignada Global', edificio=edificio
        )
        self.oficina_destino = Oficina.objects.create(
            nombre='Oficina Destino Global', edificio=edificio
        )
        self.llave = Llave.objects.create(
            codigo_nfc='NFC-PERSONAL-SIN-OFICINA',
            oficina=self.oficina_destino,
        )
        puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Personal Global',
            edificio=edificio,
            modulo_llaves=True,
        )
        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

    def test_personal_sin_oficina_puede_retirar_llaves_de_cualquier_oficina(self):
        formulario = AutorizadoForm(data={
            'nombre_completo': 'Personal sin oficina',
            'tipo': 'PERSONAL',
            'oficina': '',
            'legajo': 'PSO-001',
            'dni': '',
        })
        self.assertTrue(formulario.is_valid(), formulario.errors)

        autorizado = formulario.save()
        self.assertIsNone(autorizado.oficina)
        self.assertTrue(autorizado.acceso_todas_las_oficinas)

        busqueda = self.client.get(reverse('buscar_autorizado'), {
            'identificador': autorizado.legajo,
            'llave': self.llave.codigo_nfc,
        })
        self.assertEqual(busqueda.json()['status'], 'success')
        self.assertTrue(busqueda.json()['acceso_todas_las_oficinas'])

        confirmacion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(confirmacion.json()['status'], 'success')
        self.assertEqual(
            RegistroMovimiento.objects.get(llave=self.llave).autorizado,
            autorizado,
        )

    def test_codigo_de_llave_acepta_minusculas_en_busqueda_y_operacion(self):
        self.llave.codigo_nfc = 'EC205'
        self.llave.save(update_fields=['codigo_nfc'])
        formulario = AutorizadoForm(data={
            'nombre_completo': 'Personal para EC205',
            'tipo': 'PERSONAL',
            'oficina': '',
            'legajo': 'PSO-EC205',
            'dni': '',
        })
        self.assertTrue(formulario.is_valid(), formulario.errors)
        autorizado = formulario.save()

        codigo_en_minusculas = 'ec205'
        procesamiento = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': codigo_en_minusculas}),
            content_type='application/json',
        )
        self.assertEqual(procesamiento.json()['status'], 'success')

        busqueda = self.client.get(reverse('buscar_autorizado'), {
            'identificador': autorizado.legajo,
            'llave': codigo_en_minusculas,
        })
        self.assertEqual(busqueda.json()['status'], 'success')

        confirmacion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': codigo_en_minusculas,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(confirmacion.json()['status'], 'success')
        self.assertTrue(RegistroMovimiento.objects.filter(llave=self.llave).exists())

    def test_personal_sin_oficina_y_sin_permiso_explicitamente_otorgado_es_rechazado(self):
        autorizado = Autorizado.objects.create(
            nombre_completo='Personal sin permiso global',
            tipo='PERSONAL',
            legajo='PSO-002',
        )

        busqueda = self.client.get(reverse('buscar_autorizado'), {
            'identificador': autorizado.legajo,
            'llave': self.llave.codigo_nfc,
        })
        self.assertEqual(busqueda.json()['status'], 'error')

        confirmacion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(confirmacion.json()['status'], 'error')
        self.assertFalse(RegistroMovimiento.objects.exists())

    def test_personal_asignado_a_otra_oficina_sigue_bloqueado(self):
        autorizado = Autorizado.objects.create(
            nombre_completo='Personal de otra oficina',
            tipo='PERSONAL',
            oficina=self.oficina_asignada,
            legajo='PSO-003',
        )

        busqueda = self.client.get(reverse('buscar_autorizado'), {
            'identificador': autorizado.legajo,
            'llave': self.llave.codigo_nfc,
        })
        self.assertEqual(busqueda.json()['status'], 'error')

        confirmacion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(confirmacion.json()['status'], 'error')
        self.assertFalse(RegistroMovimiento.objects.exists())

    def test_maestranza_puede_devolver_llave_retirada_por_otra_persona(self):
        titular = Autorizado.objects.create(
            nombre_completo='Titular de la llave',
            tipo='PERSONAL',
            oficina=self.oficina_destino,
            legajo='PSO-TITULAR',
        )
        maestranza = Autorizado.objects.create(
            nombre_completo='Personal de Maestranza que devuelve',
            tipo='MAESTRANZA',
            legajo='PSO-MAESTRANZA',
        )
        llaves = [
            self.llave,
            Llave.objects.create(
                codigo_nfc='NFC-PERSONAL-SIN-OFICINA-2',
                oficina=self.oficina_destino,
                estado='En Uso',
            ),
        ]
        movimientos = []
        for llave in llaves:
            movimiento = RegistroMovimiento.objects.create(
                llave=llave,
                autorizado=titular,
                agente_entrega=self.usuario,
            )
            llave.estado = 'En Uso'
            llave.save(update_fields=['estado'])
            movimientos.append(movimiento)

        for llave, movimiento in zip(llaves, movimientos):
            escaneo = self.client.post(
                reverse('procesar_nfc'),
                data=json.dumps({'codigo_nfc': llave.codigo_nfc}),
                content_type='application/json',
            )
            self.assertEqual(escaneo.json()['action'], 'devolucion_pendiente')

            devolucion = self.client.post(
                reverse('confirmar_retiro'),
                data=json.dumps({
                    'codigo_nfc': llave.codigo_nfc,
                    'autorizado_id': maestranza.id,
                }),
                content_type='application/json',
            )

            self.assertEqual(devolucion.json()['status'], 'success')
            self.assertEqual(devolucion.json()['action'], 'devolucion_confirmada')
            llave.refresh_from_db()
            movimiento.refresh_from_db()
            self.assertEqual(llave.estado, 'Disponible')
            self.assertIsNotNone(movimiento.fecha_devolucion)
            self.assertEqual(movimiento.autorizado_devolucion, maestranza)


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

    def test_subdirectora_tiene_vista_global_sin_admin_ni_operar_sin_puesto(self):
        PuestoSeguridad.objects.create(
            nombre='Puesto Norte Anexo',
            edificio=self.oficina_norte.edificio,
            modulo_llaves=True,
        )
        tablero = self.client.get(reverse('dashboard'))

        self.assertEqual(tablero.status_code, 200)
        self.assertContains(tablero, 'Vista Global (Subdirección)')
        self.assertContains(
            tablero, 'Tablero compartido por los puestos de este edificio.'
        )
        self.assertContains(tablero, 'Oficina Norte Global')
        self.assertContains(tablero, 'Oficina Sur Global')
        self.assertContains(
            tablero,
            'data-filtro-llaves="disponibles" aria-pressed="false"',
        )
        self.assertContains(
            tablero,
            'data-filtro-llaves="en_uso" aria-pressed="false"',
        )
        self.assertContains(tablero, self.llave_norte.codigo_nfc)
        self.assertContains(tablero, 'Ver puesto')
        self.assertContains(tablero, 'Puesto Norte Global')
        self.assertContains(tablero, 'aria-controls="submenu-puestos"')
        grupos = tablero.context['tablero_por_edificio']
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
        self.assertNotContains(tablero, 'input-nfc')
        self.assertContains(
            self.client.get(reverse('bicicletero')),
            'Vista de consulta. Para operar',
        )
        self.assertNotContains(
            self.client.get(reverse('bicicletero')), 'data-asignar-espacio'
        )
        self.assertNotContains(tablero, 'Personal de seguridad')
        self.assertNotContains(tablero, 'Configuración')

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
        pantalla_historial = self.client.get(reverse('historial'))
        self.assertContains(pantalla_historial, 'Usuario Historial Norte')
        self.assertContains(pantalla_historial, 'Usuario Historial Sur')
        self.assertContains(pantalla_historial, 'NFC-NORTE-GLOBAL')
        self.assertContains(pantalla_historial, 'Oficina Norte')
        self.assertContains(pantalla_historial, 'Edificio Norte')
        self.assertNotContains(pantalla_historial, 'Puesto de retiro')
        encabezados = pantalla_historial.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertIn('<th>Sector</th>', encabezados)
        self.assertContains(pantalla_historial, 'Edificio Norte Global')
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

    def test_subdirector_y_jefe_departamento_pueden_descargar_historiales(self):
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
        pantallas_historial = [
            ('historial', 'Exportar PDF'),
            ('historial_bicicletero', 'Exportar PDF'),
            ('historial_automotor', 'Exportar PDF'),
        ]
        vistas_exportacion = [
            'exportar_pdf',
            'exportar_excel',
            'exportar_historial_bicicletero_pdf',
            'exportar_historial_bicicletero_excel',
            'exportar_historial_automotor_pdf',
            'exportar_historial_automotor_excel',
        ]

        for usuario in (self.subdirectora, jefa_departamento):
            self.client.force_login(usuario)
            for nombre_vista, etiqueta_descarga in pantallas_historial:
                self.assertContains(
                    self.client.get(reverse(nombre_vista)),
                    etiqueta_descarga,
                )
            for vista_exportar in vistas_exportacion:
                respuesta = self.client.get(reverse(vista_exportar))
                self.assertEqual(respuesta.status_code, 200, vista_exportar)

        self.client.force_login(jefa_division)
        self.assertEqual(
            self.client.get(reverse('exportar_historial_automotor_excel')).status_code,
            302,
        )

    def test_subdirectora_debe_elegir_puesto_para_operar_llaves(self):
        escaneo = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(escaneo.status_code, 403)
        self.assertEqual(escaneo.json()['status'], 'error')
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
        escaneo = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )
        self.assertEqual(escaneo.status_code, 200)
        self.assertEqual(escaneo.json()['action'], 'retiro_pendiente')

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

    def test_bicicletero_requiere_y_registra_puesto_seleccionado(self):
        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'False',
            'sector': '',
        })
        self.assertEqual(respuesta.status_code, 403)

        self.client.post(
            reverse('seleccionar_puesto'),
            {'puesto_id': self.puesto_norte.id},
        )
        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'False',
            'sector': '',
        })
        self.assertRedirects(respuesta, reverse('bicicletero'))
        registro = RegistroBicicletero.objects.get(numero=1)
        self.assertEqual(registro.puesto_entrega, self.puesto_norte)

        self.client.post(
            reverse('seleccionar_puesto'),
            {'puesto_id': self.puesto_sur.id},
        )
        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'devolver',
            'numero': '1',
        })
        self.assertRedirects(respuesta, reverse('bicicletero'))
        registro.refresh_from_db()
        self.assertEqual(registro.puesto_recibe, self.puesto_sur)

    def test_agente_sin_puesto_no_puede_escanear_globalmente(self):
        agente = Usuario.objects.create_user(
            dni='agente-local-sin-puesto',
            first_name='Agente',
            last_name='Local',
            password='agente-local-sin-puesto',
        )
        self.client.force_login(agente)

        respuesta = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.json()['status'], 'error')

    def test_agente_con_puesto_queda_restringido_a_su_edificio(self):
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
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

        respuesta = self.client.post(
            reverse('procesar_nfc'),
            data=json.dumps({'codigo_nfc': self.llave_sur.codigo_nfc}),
            content_type='application/json',
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['status'], 'error')


class ControlAutomotorTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(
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
        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion['puesto_id'] = self.puesto.id
        sesion.save()

    def test_pantalla_control_muestra_cuatro_autos_y_patentes_pendientes(self):
        tablero = self.client.get(reverse('dashboard'))
        self.assertRedirects(tablero, reverse('control_automotor'))

        respuesta = self.client.get(reverse('control_automotor'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'Tablero de llaves')
        self.assertContains(respuesta, 'Bicicletero')
        self.assertEqual(
            list(Auto.objects.order_by('numero').values_list('numero', flat=True)),
            [1, 2, 3, 4],
        )
        for numero in range(1, 5):
            self.assertContains(respuesta, f'Vehículo pendiente ({numero})')
        self.assertContains(respuesta, 'Patente pendiente')
        self.assertContains(respuesta, 'Disponible')
        self.assertNotContains(respuesta, 'Cargar chofer')

    def test_puesto_10_no_puede_acceder_al_modulo_de_llaves(self):
        oficina = Oficina.objects.create(
            nombre='Oficina sin entrega', edificio=self.edificio
        )
        llave = Llave.objects.create(codigo_nfc='NFC-SIN-LLAVES', oficina=oficina)
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado de prueba',
            tipo='PERSONAL',
            oficina=oficina,
        )

        escaneo = self.client.post(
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

        self.assertEqual(escaneo.status_code, 403)
        self.assertEqual(confirmacion.status_code, 403)
        self.assertEqual(busqueda.status_code, 403)

    def test_chofer_con_destino_libre_puede_salir_sin_destino(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer Destino Libre',
            destino_libre=True,
        )
        auto = Auto.objects.get(numero=1)

        respuesta = self.client.post(reverse('control_automotor'), {
            'accion': 'salida',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'destino': '',
        })

        self.assertRedirects(respuesta, reverse('control_automotor'))
        registro = RegistroAutomotor.objects.get(auto=auto)
        self.assertEqual(registro.chofer_salida, chofer)
        self.assertEqual(registro.destino, '')
        self.assertEqual(registro.agente_entrega, self.usuario)

    def test_destino_es_obligatorio_para_chofer_sin_destino_libre(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer Con Destino',
            destino_libre=False,
        )
        auto = Auto.objects.get(numero=1)

        respuesta = self.client.post(reverse('control_automotor'), {
            'accion': 'salida',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'destino': '',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(RegistroAutomotor.objects.exists())
        self.assertContains(respuesta, 'El destino es obligatorio para este chofer.')

    def test_devolucion_registra_llave_faltante_y_libera_el_auto(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer Principal',
            destino_libre=True,
        )
        auto = Auto.objects.get(numero=1)
        salida = RegistroAutomotor.objects.create(
            auto=auto,
            chofer_salida=chofer,
            agente_entrega=self.usuario,
        )

        respuesta = self.client.post(reverse('control_automotor'), {
            'accion': 'devolucion',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'llave_devuelta': 'False',
        })

        self.assertRedirects(respuesta, reverse('control_automotor'))
        salida.refresh_from_db()
        self.assertEqual(salida.chofer_devolucion, chofer)
        self.assertFalse(salida.llave_devuelta)
        self.assertEqual(salida.agente_recibe, self.usuario)
        self.assertIsNotNone(salida.fecha_devolucion)

        pantalla = self.client.get(reverse('control_automotor'))
        self.assertContains(pantalla, 'Disponible')
        self.assertContains(pantalla, 'La última devolución no incluyó la llave.')
        self.assertContains(pantalla, 'No')

    def test_devolucion_exige_respuesta_explicita_sobre_la_llave(self):
        chofer = Chofer.objects.create(
            nombre_completo='Chofer de prueba',
            destino_libre=True,
        )
        auto = Auto.objects.get(numero=1)
        registro = RegistroAutomotor.objects.create(
            auto=auto,
            chofer_salida=chofer,
            agente_entrega=self.usuario,
        )

        respuesta = self.client.post(reverse('control_automotor'), {
            'accion': 'devolucion',
            'auto_id': auto.id,
            'chofer': chofer.id,
        })

        self.assertEqual(respuesta.status_code, 200)
        registro.refresh_from_db()
        self.assertIsNone(registro.fecha_devolucion)
        self.assertIn('llave_devuelta', respuesta.context['form_devolucion'].errors)

    def test_admin_no_puede_administrar_autos_desde_control_automotor(self):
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

        pantalla = self.client.get(reverse('control_automotor'))
        self.assertNotContains(pantalla, 'Administrar autos')
        self.assertNotContains(pantalla, 'Choferes habilitados')
        self.assertNotContains(pantalla, 'data-editar-auto')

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
                    self.client.post(reverse('control_automotor'), datos).status_code,
                    403,
                )

        self.assertFalse(Auto.objects.filter(numero=5).exists())
        self.assertTrue(Auto.objects.filter(pk=auto.id, activo=True).exists())
        self.assertTrue(Auto.objects.filter(pk=auto_archivado.id, activo=False).exists())

    def test_admin_puede_crear_chofer_destino_libre_pero_no_despachar_auto(self):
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

        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Chofer Autorizado',
            'tipo': 'PERSONAL',
            'oficina': oficina.id,
            'legajo': 'CH-001',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': 'on',
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        autorizado = Autorizado.objects.get(nombre_completo='Chofer Autorizado')
        self.assertTrue(autorizado.es_chofer)
        self.assertTrue(autorizado.destino_libre)

        chofer = Chofer.objects.get(autorizado=autorizado)
        auto = Auto.objects.get(numero=1)
        respuesta = self.client.post(reverse('control_automotor'), {
            'accion': 'salida',
            'auto_id': auto.id,
            'chofer': chofer.id,
            'destino': '',
        })
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(RegistroAutomotor.objects.filter(auto=auto).exists())

    def test_admin_solo_puede_consultar_modulos_sin_operarlos(self):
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

        tablero = self.client.get(reverse('dashboard'))
        self.assertEqual(tablero.status_code, 200)
        self.assertContains(tablero, llave.codigo_nfc)
        self.assertContains(
            tablero,
            'El personal administrativo no puede entregar ni recibir llaves.',
        )
        self.assertNotContains(tablero, 'input-nfc')

        pantalla_bicicletero = self.client.get(reverse('bicicletero'))
        self.assertEqual(pantalla_bicicletero.status_code, 200)
        self.assertContains(pantalla_bicicletero, 'Estado de los números')
        self.assertContains(
            pantalla_bicicletero,
            'El personal administrativo no puede asignar ni liberar espacios.',
        )
        self.assertNotContains(pantalla_bicicletero, 'data-asignar-espacio')

        pantalla_automotor = self.client.get(reverse('control_automotor'))
        self.assertEqual(pantalla_automotor.status_code, 200)
        self.assertContains(pantalla_automotor, 'Estado de los autos')
        self.assertContains(
            pantalla_automotor,
            'El personal administrativo no puede registrar salidas ni devoluciones.',
        )
        self.assertNotContains(pantalla_automotor, 'Administrar autos')
        self.assertNotContains(pantalla_automotor, 'Choferes habilitados')
        self.assertNotContains(pantalla_automotor, 'Registrar salida')
        self.assertNotContains(pantalla_automotor, 'Registrar devolución')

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

        cuerpo = json.dumps({'codigo_nfc': llave.codigo_nfc})
        self.assertEqual(
            self.client.post(
                reverse('procesar_nfc'),
                data=cuerpo,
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

    def test_historial_llaves_muestra_campos_y_exporta_pdf_y_excel(self):
        oficina = Oficina.objects.create(
            nombre='Oficina Puesto', edificio=self.edificio
        )
        puesto_llaves = PuestoSeguridad.objects.create(
            nombre='Puesto Llaves',
            edificio=self.edificio,
            modulo_llaves=True,
        )
        sesion = self.client.session
        sesion['puesto_id'] = puesto_llaves.id
        sesion.save()

        llave = Llave.objects.create(codigo_nfc='NFC-PUESTO', oficina=oficina)
        autorizado = Autorizado.objects.create(
            nombre_completo='Autorizado Puesto',
            tipo='MAESTRANZA',
            oficina=oficina,
            legajo='P-001',
        )
        datos_peticion = {
            'codigo_nfc': llave.codigo_nfc,
            'autorizado_id': autorizado.id,
        }

        retiro = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps(datos_peticion),
            content_type='application/json',
        )
        devolucion = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps(datos_peticion),
            content_type='application/json',
        )

        self.assertEqual(retiro.json()['status'], 'success')
        self.assertEqual(devolucion.json()['status'], 'success')

        movimiento = RegistroMovimiento.objects.get(llave=llave)
        self.assertEqual(movimiento.puesto_entrega, puesto_llaves)
        self.assertEqual(movimiento.puesto_recibe, puesto_llaves)

        pantalla_historial = self.client.get(reverse('historial'))
        self.assertContains(pantalla_historial, 'NFC-PUESTO')
        self.assertContains(pantalla_historial, 'Oficina Puesto')
        self.assertContains(pantalla_historial, self.edificio.nombre)
        self.assertContains(pantalla_historial, 'Autorizado Puesto')
        self.assertContains(pantalla_historial, 'Maestranza')
        self.assertContains(pantalla_historial, 'P-001')
        self.assertNotContains(pantalla_historial, 'Puesto de retiro')
        encabezados = pantalla_historial.content.decode().split('<thead>', 1)[1].split(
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
        filas = list(
            load_workbook(BytesIO(excel.content), read_only=True).active.values
        )
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        lector_pdf = PdfReader(BytesIO(pdf.content))
        self.assertTrue(lector_pdf.pages[0].images)
        texto_pdf = ' '.join(
            ''.join(
                pagina.extract_text() or ''
                for pagina in lector_pdf.pages
            ).split()
        )
        self.assertIn('Biblioteca del Congreso de la Nación', texto_pdf)
        self.assertIn('Dirección de Seguridad', texto_pdf)
        self.assertEqual(
            list(filas[0]),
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
        self.assertEqual(filas[1][1], 'NFC-PUESTO')
        self.assertEqual(filas[1][2], 'Oficina Puesto')
        self.assertEqual(filas[1][3], self.edificio.nombre)
        self.assertEqual(filas[1][4], 'Autorizado Puesto (Maestranza)')
        self.assertEqual(filas[1][5], 'P-001')
        self.assertEqual(filas[1][8], 'Autorizado Puesto (Maestranza)')
        self.assertEqual(filas[1][9], 'P-001')

    def test_jefaturas_tienen_vista_global_automotor_y_operan_con_puesto(self):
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
            sesion = self.client.session
            sesion.pop('puesto_id', None)
            sesion.save()

            respuesta = self.client.get(reverse('control_automotor'))
            self.assertEqual(respuesta.status_code, 200)
            self.assertContains(respuesta, 'Vista Global')
            self.assertContains(respuesta, 'Vista de consulta. Para operar')
            self.assertNotContains(respuesta, 'Registrar salida')
            self.assertNotContains(respuesta, 'Registrar devolución')

            tablero = self.client.get(reverse('dashboard'))
            self.assertEqual(tablero.status_code, 200)
            self.assertNotContains(tablero, 'input-nfc')

            pantalla_bicicletero = self.client.get(reverse('bicicletero'))
            self.assertEqual(pantalla_bicicletero.status_code, 200)
            self.assertNotContains(pantalla_bicicletero, 'data-asignar-espacio')
            self.assertEqual(
                self.client.post(reverse('bicicletero'), {'accion': 'entregar'}).status_code,
                403,
            )
            self.assertEqual(
                self.client.get(reverse('historial_automotor')).status_code, 200
            )
            self.assertNotContains(respuesta, 'Cargar chofer')
            self.assertNotContains(respuesta, 'Configuración')

            intento_sin_puesto = self.client.post(reverse('control_automotor'), {
                'accion': 'salida',
                'auto_id': Auto.objects.get(numero=1).id,
            })
            self.assertEqual(intento_sin_puesto.status_code, 403)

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

    def test_otros_puestos_sin_automotor_no_pueden_acceder(self):
        otro_puesto = PuestoSeguridad.objects.create(
            nombre='Puesto 9', edificio=self.edificio
        )
        sesion = self.client.session
        sesion['puesto_id'] = otro_puesto.id
        sesion.save()

        respuesta = self.client.get(reverse('control_automotor'))

        self.assertRedirects(respuesta, reverse('dashboard'))
        self.assertRedirects(
            self.client.get(reverse('historial_automotor')),
            reverse('dashboard'),
        )

    def test_movimientos_automotor_se_muestran_en_historial(self):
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
            agente_entrega=self.usuario,
            puesto_entrega=self.puesto,
        )
        RegistroAutomotor.objects.filter(pk=registro.pk).update(
            fecha_salida=datetime(
                2025, 1, 15, 12, 0, tzinfo=datetime_timezone.utc
            )
        )

        pantalla_control = self.client.get(reverse('control_automotor'))
        pantalla_historial = self.client.get(reverse('historial_automotor'))

        self.assertNotContains(pantalla_control, 'Últimos movimientos')
        self.assertNotContains(pantalla_control, 'Archivo Central')
        self.assertContains(pantalla_control, reverse('historial_automotor'))
        self.assertContains(pantalla_historial, 'Archivo Central')
        self.assertContains(pantalla_historial, 'Chofer de historial')
        self.assertContains(pantalla_historial, 'Legajo: CH-001')
        self.assertContains(pantalla_historial, '15/01/2025 09:00')
        self.assertNotContains(pantalla_historial, 'Puesto de salida')
        self.assertNotContains(pantalla_historial, 'Puesto de devolución')
        encabezados = pantalla_historial.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertEqual(
            encabezados.index('<th>Fecha y hora de salida</th>'),
            encabezados.index('<th>'),
        )

    def test_admin_puede_exportar_historial_automotor_filtrado_a_pdf_y_excel(self):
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

        pantalla_historial = self.client.get(reverse('historial_automotor'), {'auto': '1'})
        pdf = self.client.get(
            reverse('exportar_historial_automotor_pdf'), {'auto': '1'}
        )
        excel = self.client.get(
            reverse('exportar_historial_automotor_excel'), {'auto': '1'}
        )

        self.assertContains(pantalla_historial, 'Exportar PDF')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertEqual(
            excel['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        hoja = load_workbook(BytesIO(excel.content), read_only=True).active
        filas = list(hoja.values)
        self.assertEqual(len(filas), 2)
        self.assertEqual(filas[0][0], 'Fecha salida')
        self.assertEqual(filas[0][4], 'Legajo chofer salida')
        self.assertEqual(filas[1][4], 'CH-EXPORT')
        self.assertEqual(filas[1][0], '15/01/2025 09:00')
        self.assertNotIn('Puesto salida', filas[0])
        self.assertNotIn('Puesto devolución', filas[0])
        self.assertEqual(filas[1][5], 'Destino incluido')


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

    def test_modal_autorizado_oculta_dni_y_legajo_hasta_elegir_tipo(self):
        respuesta = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(respuesta, 'id="campo-auth-dni" hidden')
        self.assertContains(respuesta, 'id="campo-auth-legajo" hidden')

    def test_crear_personal_sin_oficina_otorga_acceso_global_y_lo_lista(self):
        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Personal Global Configuracion',
            'tipo': 'PERSONAL',
            'oficina': '',
            'legajo': 'PG-001',
            'dni': '',
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        autorizado = Autorizado.objects.get(
            nombre_completo='Personal Global Configuracion'
        )
        self.assertIsNone(autorizado.oficina)
        self.assertTrue(autorizado.acceso_todas_las_oficinas)

        respuesta = self.client.get(reverse('configuracion_sistema'))
        self.assertContains(respuesta, 'Personal sin oficina')
        self.assertContains(respuesta, 'Personal Global Configuracion')
        self.assertContains(respuesta, 'Sin restricción por oficina')

    def test_editar_autorizado_muestra_busqueda_de_oficinas(self):
        autorizado = Autorizado.objects.create(
            nombre_completo='Personal para editar',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='PE-001',
        )

        respuesta = self.client.get(
            reverse('editar_autorizado', args=[autorizado.id])
        )

        self.assertContains(respuesta, 'id="buscar-oficina"')
        self.assertContains(respuesta, 'aria-controls="resultados-busqueda-oficina"')
        self.assertContains(respuesta, 'id="resultados-busqueda-oficina"')
        self.assertContains(respuesta, 'Quitar oficina asignada')

    def test_nuevo_puesto_inicia_sin_modulos_y_puede_configurarse(self):
        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_puesto': '',
            'nombre': 'Puesto Sin Módulos',
            'edificio': self.edificio.id,
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        puesto = PuestoSeguridad.objects.get(nombre='Puesto Sin Módulos')
        self.assertFalse(puesto.modulo_llaves)
        self.assertFalse(puesto.modulo_bicicletero)
        self.assertFalse(puesto.modulo_automotor)
        self.assertFalse(puesto.modulo_actas)

        respuesta = self.client.post(
            reverse('editar_puesto', args=[puesto.id]),
            {
                'nombre': puesto.nombre,
                'edificio': self.edificio.id,
                'modulo_bicicletero': 'on',
                'modulo_automotor': 'on',
                'modulo_actas': 'on',
            },
        )

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        puesto.refresh_from_db()
        self.assertFalse(puesto.modulo_llaves)
        self.assertTrue(puesto.modulo_bicicletero)
        self.assertTrue(puesto.modulo_automotor)
        self.assertTrue(puesto.modulo_actas)

    def test_puesto_compartido_aparece_en_edificio_adicional(self):
        edificio_adicional = Edificio.objects.create(
            nombre='Edificio Adicional Configuracion'
        )
        puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Compartido Configuracion',
            edificio=self.edificio,
            modulo_llaves=True,
        )
        puesto.edificios_adicionales.add(edificio_adicional)

        respuesta = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(respuesta, 'Puesto Compartido Configuracion')
        self.assertContains(
            respuesta,
            'Compartido · principal en Edificio Configuracion',
        )
        puestos_adicionales = next(
            edificio.puestos_en_edificio
            for edificio in respuesta.context['edificios']
            if edificio == edificio_adicional
        )
        self.assertEqual(len(puestos_adicionales), 1)
        self.assertTrue(puestos_adicionales[0]['compartido'])
        self.assertEqual(puestos_adicionales[0]['puesto'], puesto)

    def test_admin_puede_editar_auto_desde_configuracion(self):
        ultimo_numero = (
            Auto.objects.order_by('-numero').values_list('numero', flat=True).first()
            or 0
        )
        auto = Auto.objects.create(
            numero=ultimo_numero + 1,
            marca='Fiat',
            modelo='Cronos',
            patente='AB123CD',
        )

        respuesta = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(respuesta, 'Fiat Cronos')
        self.assertContains(
            respuesta,
            reverse('editar_auto_configuracion', args=[auto.id]),
        )

        respuesta = self.client.post(
            reverse('editar_auto_configuracion', args=[auto.id]),
            {
                'marca': 'Toyota',
                'modelo': 'Corolla',
                'patente': 'AC456EF',
            },
        )

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        auto.refresh_from_db()
        self.assertEqual(auto.marca, 'Toyota')
        self.assertEqual(auto.modelo, 'Corolla')
        self.assertEqual(auto.patente, 'AC456EF')

    def test_admin_puede_crear_auto_solo_desde_configuracion(self):
        ultimo_numero = (
            Auto.objects.order_by('-numero').values_list('numero', flat=True).first()
            or 0
        )
        respuesta = self.client.get(reverse('configuracion_sistema'))
        self.assertContains(respuesta, 'Agregar auto')

        pantalla_control = self.client.get(reverse('control_automotor'))
        self.assertNotContains(pantalla_control, 'Administrar autos')

        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_auto': '1',
            'marca': 'Fiat',
            'modelo': 'Cronos',
            'patente': 'AB123CD',
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        auto = Auto.objects.get(numero=ultimo_numero + 1)
        self.assertEqual(auto.nombre_visible, 'Fiat Cronos')
        self.assertEqual(auto.patente, 'AB123CD')

    def test_baja_de_auto_conserva_historial_y_bloquea_si_esta_en_uso(self):
        def crear_auto(marca):
            numero = (
                Auto.objects.order_by('-numero').values_list('numero', flat=True).first()
                or 0
            ) + 1
            return Auto.objects.create(numero=numero, marca=marca)

        auto_sin_historial = crear_auto('Temporal')
        respuesta = self.client.post(
            reverse('configuracion_sistema'),
            {'eliminar_auto': auto_sin_historial.id},
        )
        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        self.assertFalse(Auto.objects.filter(pk=auto_sin_historial.pk).exists())

        auto_con_historial = crear_auto('Histórico')
        chofer = Chofer.objects.create(nombre_completo='Chofer Histórico')
        registro = RegistroAutomotor.objects.create(
            auto=auto_con_historial,
            chofer_salida=chofer,
            fecha_devolucion=timezone.now(),
        )
        respuesta = self.client.post(
            reverse('configuracion_sistema'),
            {'eliminar_auto': auto_con_historial.id},
        )
        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        auto_con_historial.refresh_from_db()
        self.assertFalse(auto_con_historial.activo)
        self.assertTrue(RegistroAutomotor.objects.filter(pk=registro.pk).exists())
        self.assertContains(
            self.client.get(reverse('configuracion_sistema')),
            'Autos archivados',
        )

        respuesta = self.client.post(
            reverse('configuracion_sistema'),
            {'restaurar_auto': auto_con_historial.id},
        )
        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        auto_con_historial.refresh_from_db()
        self.assertTrue(auto_con_historial.activo)

        auto_en_uso = crear_auto('En uso')
        RegistroAutomotor.objects.create(
            auto=auto_en_uso,
            chofer_salida=chofer,
        )
        respuesta = self.client.post(
            reverse('configuracion_sistema'),
            {'eliminar_auto': auto_en_uso.id},
        )
        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        auto_en_uso.refresh_from_db()
        self.assertTrue(auto_en_uso.activo)

    def test_alta_de_chofer_aparece_en_listado_de_configuracion(self):
        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Chofer Configuracion',
            'tipo': 'PERSONAL',
            'oficina': self.oficina.id,
            'legajo': 'CF-001',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': '',
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        respuesta = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(respuesta, 'Chofer Configuracion')
        self.assertContains(respuesta, 'Legajo: CF-001')
        self.assertContains(respuesta, 'Oficina Configuracion')
        self.assertContains(respuesta, '1 persona ·')
        self.assertEqual(len(respuesta.context['conductores']), 1)

    def test_maestranza_se_selecciona_con_opcion_independiente_del_chofer(self):
        pantalla = self.client.get(reverse('configuracion_sistema'))
        self.assertContains(pantalla, 'name="es_maestranza"')
        self.assertContains(pantalla, 'Es personal de Maestranza')
        self.assertNotContains(pantalla, '<option value="MAESTRANZA"')

        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Maestranza Chofer Configuracion',
            'tipo': 'PERSONAL',
            'oficina': '',
            'legajo': 'MZ-001',
            'dni': '',
            'es_maestranza': 'on',
            'es_chofer': 'on',
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        autorizado = Autorizado.objects.get(
            nombre_completo='Maestranza Chofer Configuracion'
        )
        self.assertEqual(autorizado.tipo, 'MAESTRANZA')
        self.assertTrue(autorizado.es_maestranza)
        self.assertTrue(autorizado.puede_acceder_todas_las_oficinas)
        self.assertIsNone(autorizado.oficina)
        self.assertTrue(autorizado.es_chofer)
        self.assertTrue(Chofer.objects.filter(autorizado=autorizado).exists())

        edicion = self.client.get(
            reverse('editar_autorizado', args=[autorizado.id])
        )
        self.assertContains(edicion, 'id="id_es_maestranza"')
        self.assertContains(edicion, 'id="id_es_maestranza" checked')

    def test_maestranza_contratada_se_guarda_y_se_busca_por_dni(self):
        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Maestranza Contratada DNI',
            'tipo': 'PERSONAL',
            'oficina': '',
            'legajo': '',
            'dni': '30123456',
            'es_maestranza': 'on',
        })

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        autorizado = Autorizado.objects.get(
            nombre_completo='Maestranza Contratada DNI'
        )
        self.assertEqual(autorizado.tipo, 'MAESTRANZA')
        self.assertIsNone(autorizado.legajo)
        self.assertEqual(autorizado.dni, '30123456')
        self.assertIsNone(autorizado.oficina)

        agente = Usuario.objects.create_user(
            dni='maestranza-dni-agente',
            first_name='Agente',
            last_name='Puesto',
            password='maestranza-dni-agente',
        )
        puesto = PuestoSeguridad.objects.create(
            nombre='Puesto de Maestranza DNI',
            edificio=self.edificio,
            modulo_llaves=True,
        )
        llave = Llave.objects.create(
            codigo_nfc='MZ-DNI-LLAVE',
            oficina=self.oficina,
        )
        self.client.force_login(agente)
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

        busqueda = self.client.get(reverse('buscar_autorizado'), {
            'identificador': '30123456',
            'llave': llave.codigo_nfc,
        })
        self.assertEqual(busqueda.json()['status'], 'success')
        self.assertEqual(busqueda.json()['id'], autorizado.id)
        self.assertEqual(busqueda.json()['tipo_codigo'], 'MAESTRANZA')

    def test_editar_personal_como_maestranza_permite_retirar_varias_llaves(self):
        autorizado = Autorizado.objects.create(
            nombre_completo='Personal que pasa a Maestranza',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='MZ-EDIT',
        )
        puesto = PuestoSeguridad.objects.create(
            nombre='Puesto de Maestranza',
            edificio=self.edificio,
            modulo_llaves=True,
        )
        otra_oficina = Oficina.objects.create(
            nombre='Otra Oficina Configuracion',
            edificio=self.edificio,
        )
        llaves = [
            Llave.objects.create(codigo_nfc='MZ-LLAVE-1', oficina=self.oficina),
            Llave.objects.create(codigo_nfc='MZ-LLAVE-2', oficina=otra_oficina),
        ]

        respuesta = self.client.post(
            reverse('editar_autorizado', args=[autorizado.id]),
            {
                'nombre_completo': autorizado.nombre_completo,
                'tipo': 'PERSONAL',
                'oficina': self.oficina.id,
                'legajo': autorizado.legajo,
                'dni': '',
                'es_maestranza': 'on',
            },
        )
        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        autorizado.refresh_from_db()
        self.assertTrue(autorizado.es_maestranza)

        agente = Usuario.objects.create_user(
            dni='maestranza-multiples-llaves',
            first_name='Agente',
            last_name='Puesto',
            password='maestranza-multiples-llaves',
        )
        self.client.force_login(agente)
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

        tablero = self.client.get(reverse('dashboard'))
        self.assertContains(tablero, 'id="banner-modo-maestranza"')
        self.assertContains(tablero, 'id="btn-finalizar-maestranza"')

        for llave in llaves:
            validacion = self.client.get(reverse('buscar_autorizado'), {
                'identificador': autorizado.legajo,
                'llave': llave.codigo_nfc,
            })
            self.assertEqual(validacion.json()['status'], 'success')
            self.assertEqual(validacion.json()['tipo_codigo'], 'MAESTRANZA')

            confirmacion = self.client.post(
                reverse('confirmar_retiro'),
                data=json.dumps({
                    'codigo_nfc': llave.codigo_nfc,
                    'autorizado_id': autorizado.id,
                }),
                content_type='application/json',
            )
            self.assertEqual(confirmacion.json()['status'], 'success')
            self.assertTrue(confirmacion.json()['es_maestranza'])

        self.assertEqual(
            RegistroMovimiento.objects.filter(autorizado=autorizado).count(),
            2,
        )

    def test_formulario_autorizado_invalido_reabre_modal_con_errores(self):
        Autorizado.objects.create(
            nombre_completo='Personal Existente',
            tipo='PERSONAL',
            oficina=self.oficina,
            legajo='CF-002',
        )

        respuesta = self.client.post(reverse('configuracion_sistema'), {
            'crear_autorizado': '',
            'nombre_completo': 'Chofer Duplicado',
            'tipo': 'PERSONAL',
            'oficina': self.oficina.id,
            'legajo': 'CF-002',
            'dni': '',
            'es_chofer': 'on',
            'destino_libre': '',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta, 'id="open-modal-marker" data-open-modal="modal-autorizado"'
        )
        self.assertTrue(respuesta.context['form_autorizado'].errors)
        self.assertFalse(Autorizado.objects.filter(
            nombre_completo='Chofer Duplicado'
        ).exists())

    def test_resumen_oficina_muestra_personal_activo_sin_expandir_tarjeta(self):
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

        respuesta = self.client.get(reverse('configuracion_sistema'))

        self.assertContains(respuesta, 'Personal Visible')
        self.assertNotContains(respuesta, 'Personal Archivado')
        self.assertContains(respuesta, 'aria-expanded="false"')


class ControlVisitasTests(TestCase):
    def setUp(self):
        self.edificio = Edificio.objects.create(nombre='Edificio Visitas')
        self.puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Visitas',
            edificio=self.edificio,
            modulo_visitas=True,
        )
        self.agente = Usuario.objects.create_user(
            dni='visitas-agente',
            first_name='Agente',
            last_name='Visitas',
            password='visitas-agente',
        )
        self.autoriza = Usuario.objects.create_user(
            dni='visitas-autorizante',
            first_name='Persona',
            last_name='Autoriza',
            password='visitas-autorizante',
            legajo='VIS-001',
        )
        self.admin = Usuario.objects.create_user(
            dni='visitas-admin',
            first_name='Admin',
            last_name='Visitas',
            password='visitas-admin',
            es_admin=True,
            is_staff=True,
        )
        sesion = self.client.session
        sesion['puesto_id'] = self.puesto.id
        sesion.save()

    def test_registra_entrada_salida_y_pdf(self):
        self.client.force_login(self.agente)
        respuesta = self.client.post(reverse('control_visitas'), {
            'accion': 'ingresar',
            'nombre': 'Visitante',
            'apellido': 'Prueba',
            'dni': '30123456',
            'destino': 'Oficina Central',
            'legajo_autoriza': 'VIS-001',
        })
        self.assertRedirects(respuesta, reverse('control_visitas'))

        visita = RegistroVisita.objects.get()
        self.assertEqual(visita.nombre, 'Visitante')
        self.assertEqual(visita.autoriza_legajo, 'VIS-001')
        self.assertEqual(visita.autoriza_nombre, 'Persona Autoriza')
        self.assertIsNone(visita.fecha_salida)

        respuesta = self.client.post(reverse('control_visitas'), {
            'accion': 'retirar',
            'visita_id': visita.id,
        })
        self.assertRedirects(respuesta, reverse('control_visitas'))
        visita.refresh_from_db()
        self.assertIsNotNone(visita.fecha_salida)
        self.assertEqual(visita.agente_salida, self.agente)

    def test_legajo_inexistente_no_registra_ingreso(self):
        self.client.force_login(self.agente)
        respuesta = self.client.post(reverse('control_visitas'), {
            'accion': 'ingresar',
            'nombre': 'Visitante',
            'apellido': 'Prueba',
            'dni': '30123456',
            'destino': 'Oficina Central',
            'legajo_autoriza': 'NO-EXISTE',
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'No se encontró personal activo')
        self.assertFalse(RegistroVisita.objects.exists())

    def test_pdf_historial_funciona(self):
        self.client.force_login(self.admin)
        pdf = self.client.get(reverse('exportar_historial_visitas_pdf'))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))

    def test_historial_filtra_por_visitante_y_estado(self):
        self.client.force_login(self.admin)
        presente = RegistroVisita.objects.create(
            nombre='Ana',
            apellido='Presente',
            dni='11111111',
            destino='Recepción',
            autoriza_nombre='Persona Autoriza',
            autoriza_legajo='VIS-001',
            puesto_ingreso=self.puesto,
        )
        retirada = RegistroVisita.objects.create(
            nombre='Beto',
            apellido='Retirado',
            dni='22222222',
            destino='Archivo',
            autoriza_nombre='Persona Autoriza',
            autoriza_legajo='VIS-001',
            puesto_ingreso=self.puesto,
            fecha_salida=timezone.now(),
            puesto_salida=self.puesto,
        )

        presentes = self.client.get(reverse('historial_visitas'), {
            'estado': 'presentes',
        })
        self.assertContains(presentes, 'Ana Presente')
        self.assertNotContains(presentes, 'Beto Retirado')

        por_dni = self.client.get(reverse('historial_visitas'), {
            'visitante': '22222222',
        })
        self.assertContains(por_dni, 'Beto Retirado')
        self.assertNotContains(por_dni, 'Ana Presente')

        pdf = self.client.get(
            reverse('exportar_historial_visitas_pdf'),
            {'estado': 'presentes'},
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b'%PDF'))

    def test_historial_filtra_por_legajo_autorizante_y_rango_de_ingreso(self):
        dentro = RegistroVisita.objects.create(
            nombre='Visita',
            apellido='Dentro',
            dni='33333333',
            destino='Oficina',
            autoriza_nombre='Persona Autoriza',
            autoriza_legajo='VIS-001',
            puesto_ingreso=self.puesto,
        )
        fuera = RegistroVisita.objects.create(
            nombre='Visita',
            apellido='Fuera',
            dni='44444444',
            destino='Oficina',
            autoriza_nombre='Otra Persona',
            autoriza_legajo='VIS-002',
            puesto_ingreso=self.puesto,
        )
        RegistroVisita.objects.filter(pk=dentro.pk).update(
            fecha_ingreso=timezone.make_aware(datetime(2026, 5, 15, 10, 0))
        )
        RegistroVisita.objects.filter(pk=fuera.pk).update(
            fecha_ingreso=timezone.make_aware(datetime(2026, 4, 30, 10, 0))
        )
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('historial_visitas'), {
            'legajo_autoriza': 'VIS-001',
            'fecha_inicio': '2026-05-01',
            'fecha_fin': '2026-05-31',
        })

        self.assertContains(respuesta, 'Visita Dentro')
        self.assertNotContains(respuesta, 'Visita Fuera')
        self.assertContains(respuesta, 'name="legajo_autoriza"')
        self.assertContains(respuesta, 'value="2026-05-01"')
        self.assertContains(respuesta, 'value="2026-05-31"')


class PlanillaFajasTests(TestCase):
    def setUp(self):
        self.edificio = Edificio.objects.create(nombre='Edificio Fajas')
        self.puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Fajas',
            edificio=self.edificio,
            modulo_fajas=True,
        )
        self.agente = Usuario.objects.create_user(
            dni='fajas-agente',
            first_name='Agente',
            last_name='Fajas',
            password='fajas-agente',
        )
        self.solicitante = Usuario.objects.create_user(
            dni='fajas-solicitante',
            first_name='Persona',
            last_name='Solicitante',
            password='fajas-solicitante',
            legajo='FAJA-001',
        )
        self.client.force_login(self.agente)
        sesion = self.client.session
        sesion['puesto_id'] = self.puesto.id
        sesion.save()

    def datos_colocacion(self, numero='F-100'):
        return {
            'accion': 'colocar',
            'numero': numero,
            'lugar': 'Puerta del depósito',
            'motivo_colocacion': 'No cierra correctamente.',
            'legajo_solicitante': 'FAJA-001',
            'faja_anterior': 'ninguna',
        }

    def test_colocar_nueva_faja_registra_retiro_anterior_aunque_cambie_el_lugar(self):
        anterior = RegistroFaja.objects.create(
            numero='15',
            lugar='Puerta del baño',
            motivo_colocacion='Clausura preventiva.',
            solicita_colocacion_nombre='Persona Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
        )

        respuesta = self.client.get(
            reverse('planilla_fajas'), {'numero': '16'}
        )
        self.assertContains(respuesta, 'N.º 15 — Puerta del baño')

        datos = self.datos_colocacion('16')
        datos.update({
            'lugar': 'Puerta del sanitario',
            'faja_anterior': str(anterior.pk),
            'motivo_retiro': 'Se retiró para habilitar el acceso.',
            'legajo_solicitante_retiro': 'FAJA-001',
        })
        respuesta = self.client.post(reverse('planilla_fajas'), datos)

        self.assertRedirects(
            respuesta, reverse('planilla_fajas') + '?numero=16'
        )
        anterior.refresh_from_db()
        nueva = RegistroFaja.objects.get(numero='16')
        self.assertEqual(anterior.estado, RegistroFaja.ESTADO_RETIRADA)
        self.assertEqual(
            anterior.motivo_apertura,
            'Se retiró para habilitar el acceso.',
        )
        self.assertEqual(anterior.solicita_apertura_legajo, 'FAJA-001')
        self.assertEqual(nueva.reemplaza, anterior)
        self.assertEqual(nueva.lugar, 'Puerta del sanitario')
        self.assertEqual(nueva.estado, RegistroFaja.ESTADO_COLOCADA)

    def test_al_registrar_nueva_faja_debe_declarar_si_reemplaza_otra(self):
        anterior = RegistroFaja.objects.create(
            numero='15',
            lugar='Puerta del baño',
            motivo_colocacion='Clausura preventiva.',
            solicita_colocacion_nombre='Persona Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
        )
        datos = self.datos_colocacion('16')
        datos['faja_anterior'] = ''

        respuesta = self.client.post(reverse('planilla_fajas'), datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            'Indique si la nueva faja reemplaza una que ya figura colocada.',
        )
        self.assertFalse(RegistroFaja.objects.filter(numero='16').exists())
        anterior.refresh_from_db()
        self.assertEqual(anterior.estado, RegistroFaja.ESTADO_COLOCADA)

    def test_numero_nuevo_registra_clausura_y_numero_existente_abre(self):
        respuesta = self.client.get(
            reverse('planilla_fajas'), {'numero': 'F-100'}
        )
        self.assertContains(respuesta, 'La faja F-100 no está registrada')

        respuesta = self.client.post(
            reverse('planilla_fajas'), self.datos_colocacion()
        )
        self.assertRedirects(
            respuesta, reverse('planilla_fajas') + '?numero=F-100'
        )
        faja = RegistroFaja.objects.get(numero='F-100')
        self.assertEqual(faja.estado, RegistroFaja.ESTADO_COLOCADA)
        self.assertEqual(faja.solicita_colocacion_legajo, 'FAJA-001')
        self.assertEqual(faja.agente_colocacion, self.agente)

        respuesta = self.client.post(reverse('planilla_fajas'), {
            'accion': 'abrir',
            'numero_actual': faja.numero,
            'faja_id': faja.id,
            'motivo_apertura': 'Reparación terminada.',
            'legajo_solicitante': 'FAJA-001',
            'violada': 'on',
            'numero_reemplazo': 'F-101',
        })
        self.assertRedirects(respuesta, reverse('planilla_fajas'))
        faja.refresh_from_db()
        reemplazo = RegistroFaja.objects.get(numero='F-101')
        self.assertEqual(faja.estado, RegistroFaja.ESTADO_VIOLADA)
        self.assertEqual(faja.solicita_apertura_legajo, 'FAJA-001')
        self.assertEqual(reemplazo.reemplaza, faja)
        self.assertEqual(reemplazo.lugar, faja.lugar)
        self.assertEqual(reemplazo.estado, RegistroFaja.ESTADO_COLOCADA)
        historial_faja = self.client.get(
            reverse('planilla_fajas'), {'numero': faja.numero}
        )
        self.assertEqual(historial_faja.status_code, 200)
        self.assertContains(historial_faja, 'Violada')
        self.assertContains(historial_faja, 'Reemplazada por la faja F-101')

    def test_violacion_requiere_numero_nuevo_y_legajo_valido(self):
        faja = RegistroFaja.objects.create(
            numero='F-200',
            lugar='Puerta principal',
            motivo_colocacion='Clausura preventiva.',
            solicita_colocacion_nombre='Persona Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
        )

        respuesta = self.client.post(reverse('planilla_fajas'), {
            'accion': 'abrir',
            'numero_actual': faja.numero,
            'faja_id': faja.id,
            'motivo_apertura': 'Revisar el acceso.',
            'legajo_solicitante': 'FAJA-001',
            'violada': 'on',
            'numero_reemplazo': '',
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Indique el número de la faja de reemplazo')
        faja.refresh_from_db()
        self.assertEqual(faja.estado, RegistroFaja.ESTADO_COLOCADA)

    def test_legajo_invalido_no_registra_faja(self):
        respuesta = self.client.post(
            reverse('planilla_fajas'),
            {
                **self.datos_colocacion('F-300'),
                'legajo_solicitante': 'NO-EXISTE',
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'No se encontró personal activo')
        self.assertFalse(RegistroFaja.objects.exists())

    def test_faja_violada_acepta_motivo_y_solicitante_desconocidos(self):
        faja = RegistroFaja.objects.create(
            numero='F-500',
            lugar='Puerta del depósito',
            motivo_colocacion='Clausura preventiva.',
            solicita_colocacion_nombre='Persona Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
        )

        respuesta = self.client.post(reverse('planilla_fajas'), {
            'accion': 'abrir',
            'numero_actual': faja.numero,
            'faja_id': faja.id,
            'motivo_apertura': '',
            'legajo_solicitante': '',
            'violada': 'on',
            'numero_reemplazo': 'F-501',
        })

        self.assertRedirects(respuesta, reverse('planilla_fajas'))
        faja.refresh_from_db()
        self.assertEqual(faja.estado, RegistroFaja.ESTADO_VIOLADA)
        self.assertEqual(faja.motivo_apertura, '')
        self.assertEqual(faja.solicita_apertura_legajo, '')

    def test_administracion_y_jefatura_pueden_ver_reporte_y_pdf(self):
        RegistroFaja.objects.create(
            numero='F-600',
            lugar='Acceso lateral',
            motivo_colocacion='Puerta sin cierre.',
            solicita_colocacion_nombre='Persona Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
        )
        faja_violada = RegistroFaja.objects.create(
            numero='F-601',
            lugar='Puerta del depósito',
            motivo_colocacion='Cierre defectuoso.',
            solicita_colocacion_nombre='Personal Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
            estado=RegistroFaja.ESTADO_VIOLADA,
            fecha_apertura=timezone.now(),
        )
        RegistroFaja.objects.create(
            numero='F-602',
            lugar='Puerta del depósito',
            motivo_colocacion='Reposición de seguridad por violación de faja.',
            solicita_colocacion_nombre='Personal Solicitante',
            solicita_colocacion_legajo='FAJA-001',
            agente_colocacion=self.agente,
            puesto_colocacion=self.puesto,
            reemplaza=faja_violada,
        )
        RegistroFaja.objects.filter(numero='F-600').update(
            fecha_colocacion=timezone.make_aware(
                datetime(2026, 8, 17, 9, 0)
            )
        )
        jefatura = Usuario.objects.create_user(
            dni='fajas-jefatura',
            first_name='Jefa',
            last_name='Operativa',
            password='fajas-jefatura',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        for usuario in (self.admin_user(), jefatura):
            self.client.force_login(usuario)
            reporte = self.client.get(reverse('reporte_fajas'))
            self.assertEqual(reporte.status_code, 200)
            self.assertContains(reporte, 'FAJA-001')
            self.assertContains(reporte, 'Acceso lateral')
            self.assertContains(reporte, 'Clausura')
            self.assertContains(reporte, 'Apertura')
            self.assertContains(reporte, 'Nro.<br>de faja')
            self.assertContains(reporte, 'Motivo de apertura')
            self.assertContains(reporte, 'F-601')
            self.assertContains(reporte, 'Reemplaza a F-601')
            self.assertContains(reporte, 'No informado')
            pdf = self.client.get(reverse('exportar_reporte_fajas_pdf'))
            self.assertEqual(pdf.status_code, 200)
            self.assertTrue(pdf.content.startswith(b'%PDF'))
            texto_pdf = ''.join(
                pagina.extract_text() or ''
                for pagina in PdfReader(BytesIO(pdf.content)).pages
            )
            self.assertIn('17/08/2026', texto_pdf)
            self.assertIn('Reemplaza a F-601', texto_pdf)

        self.client.force_login(self.agente)
        self.assertEqual(
            self.client.get(reverse('reporte_fajas')).status_code,
            403,
        )

    def admin_user(self):
        return Usuario.objects.create_user(
            dni='fajas-admin',
            first_name='Admin',
            last_name='Fajas',
            password='fajas-admin',
            es_admin=True,
            is_staff=True,
        )

    def test_administracion_no_ve_accesos_de_fajas_en_el_menu(self):
        admin = self.admin_user()
        self.client.force_login(admin)

        tablero = self.client.get(reverse('dashboard'))
        self.assertNotContains(tablero, reverse('planilla_fajas'))
        self.assertNotContains(tablero, reverse('reporte_fajas'))
        self.assertNotContains(tablero, reverse('actas_violacion_fajas'))
        self.assertContains(tablero, 'Actas')

        respuesta = self.client.get(reverse('planilla_fajas'))
        self.assertRedirects(respuesta, reverse('reporte_fajas'))

        actas = self.client.get(reverse('actas_hallazgo'))
        self.assertEqual(actas.status_code, 200)
        self.assertNotContains(actas, 'Registrar un objeto hallado')

    def test_jefatura_no_ve_accesos_de_fajas_en_el_menu(self):
        jefatura = Usuario.objects.create_user(
            dni='fajas-jefatura-menu',
            first_name='Jefa',
            last_name='Operativa',
            password='fajas-jefatura-menu',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.puesto.modulo_llaves = True
        self.puesto.modulo_actas = True
        self.puesto.save(update_fields=['modulo_llaves', 'modulo_actas'])
        self.client.force_login(jefatura)
        sesion = self.client.session
        sesion['puesto_id'] = self.puesto.id
        sesion.save()

        tablero = self.client.get(reverse('dashboard'))
        self.assertEqual(tablero.status_code, 200)
        for ruta in ('planilla_fajas', 'reporte_fajas', 'actas_violacion_fajas'):
            self.assertNotContains(tablero, reverse(ruta))
        self.assertContains(tablero, 'Actas')


class BicicleteroTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(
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
        self.client.force_login(self.usuario)
        self.seleccionar_puesto(self.puesto)

    def seleccionar_puesto(self, puesto):
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

    def test_tablero_muestra_bicicletero_para_puesto_10(self):
        respuesta = self.client.get(reverse('dashboard'))

        self.assertRedirects(respuesta, reverse('control_automotor'))
        pantalla_control = self.client.get(reverse('control_automotor'))
        self.assertContains(pantalla_control, reverse('bicicletero'))
        self.assertContains(pantalla_control, 'Bicicletero')
        self.assertNotContains(pantalla_control, 'Tablero de llaves')

    def test_menu_historial_enlaza_a_bicicletero_y_llaves(self):
        puesto_llaves = PuestoSeguridad.objects.create(
            nombre='Puesto Llaves',
            edificio=self.edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
        )
        self.seleccionar_puesto(puesto_llaves)
        respuesta = self.client.get(reverse('historial'))

        self.assertContains(respuesta, reverse('historial_bicicletero'))
        self.assertContains(respuesta, 'Retiro y entrega de llaves')

    def test_espacios_libres_tienen_boton_de_asignacion(self):
        respuesta = self.client.get(reverse('bicicletero'))

        self.assertContains(respuesta, 'data-asignar-espacio="1"')
        self.assertContains(respuesta, 'boton-espacio espacio-disponible')

    def test_entrega_y_devolucion_quedan_registradas(self):
        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Ana',
            'apellido': 'Pérez',
            'dni': '12345678',
            'es_personal': 'True',
            'sector': 'Sistemas',
        })

        self.assertRedirects(respuesta, reverse('bicicletero'))
        registro = RegistroBicicletero.objects.get(numero=1)
        self.assertEqual(registro.nombre_entrega, 'Ana')
        self.assertEqual(registro.agente_entrega, self.usuario)
        self.assertIsNone(registro.fecha_devolucion)

        pantalla = self.client.get(reverse('bicicletero'))
        self.assertContains(pantalla, 'Espacio 1')
        self.assertContains(pantalla, 'Confirmar devolución')
        self.assertContains(pantalla, 'btn-primario btn-pequeno btn-devolver')
        self.assertContains(pantalla, 'modal-confirmar-devolucion')
        self.assertNotContains(pantalla, 'window.confirm')
        self.assertNotContains(pantalla, 'Ana')
        self.assertNotContains(pantalla, '12345678')

        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'devolver',
            'numero': '1',
        })

        self.assertRedirects(respuesta, reverse('bicicletero'))
        self.assertNotContains(
            self.client.get(reverse('bicicletero')), 'Devoluciones recientes'
        )
        pantalla_historial = self.client.get(reverse('historial_bicicletero'))
        self.assertContains(pantalla_historial, 'Historial del Bicicletero')
        self.assertContains(pantalla_historial, 'Sistemas')

        registro.refresh_from_db()
        self.assertEqual(registro.nombre_devolucion, 'Ana')
        self.assertEqual(registro.dni_devolucion, '12345678')
        self.assertTrue(registro.es_personal_devolucion)
        self.assertEqual(registro.sector_devolucion, 'Sistemas')
        self.assertEqual(registro.agente_recibe, self.usuario)
        self.assertIsNotNone(registro.fecha_devolucion)

    def test_historial_bicicletero_filtra_por_espacio_y_usuario(self):
        RegistroBicicletero.objects.create(
            numero=1,
            puesto_entrega=self.puesto,
            nombre_entrega='Ana',
            apellido_entrega='Pérez',
            dni_entrega='12345678',
            es_personal_entrega=False,
            agente_entrega=self.usuario,
            fecha_devolucion=timezone.now(),
            agente_recibe=self.usuario,
            puesto_recibe=self.puesto,
        )
        RegistroBicicletero.objects.create(
            numero=2,
            puesto_entrega=self.puesto,
            nombre_entrega='Luis',
            apellido_entrega='Gómez',
            dni_entrega='87654321',
            es_personal_entrega=False,
            agente_entrega=self.usuario,
            fecha_devolucion=timezone.now(),
            agente_recibe=self.usuario,
            puesto_recibe=self.puesto,
        )

        respuesta = self.client.get(reverse('historial_bicicletero'), {
            'numero': '1',
            'usuario': '12345678',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['page_obj'].paginator.count, 1)
        self.assertContains(respuesta, 'Desde fecha de devolución')
        self.assertContains(respuesta, 'Aplicar filtros')
        self.assertContains(respuesta, 'Pérez')
        self.assertNotContains(respuesta, 'Gómez')
        self.assertNotContains(respuesta, 'Puesto de entrega')
        self.assertNotContains(respuesta, 'Puesto de devolución')
        encabezados = respuesta.content.decode().split('<thead>', 1)[1].split(
            '</thead>', 1
        )[0]
        self.assertEqual(
            encabezados.index('<th>Fecha y hora de entrega</th>'),
            encabezados.index('<th>'),
        )
        self.assertIn('<th>Fecha y hora de devolución</th>', encabezados)
        self.assertIn('<th>Quién devolvió</th>', encabezados)

    def test_admin_puede_exportar_historial_bicicletero_a_pdf_y_excel(self):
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

        pantalla_historial = self.client.get(reverse('historial_bicicletero'), {
            'numero': '3',
        })
        pdf = self.client.get(
            reverse('exportar_historial_bicicletero_pdf'), {'numero': '3'}
        )
        excel = self.client.get(
            reverse('exportar_historial_bicicletero_excel'), {'numero': '3'}
        )

        self.assertContains(pantalla_historial, 'Exportar PDF')
        self.assertContains(pantalla_historial, 'Exportar Excel')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertEqual(
            excel['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        hoja = load_workbook(BytesIO(excel.content), read_only=True).active
        filas = list(hoja.values)
        self.assertEqual(len(filas), 2)
        self.assertEqual(
            list(filas[0]),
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
        self.assertNotIn('Puesto entrega', filas[0])
        self.assertNotIn('Puesto devolución', filas[0])
        self.assertEqual(filas[1][1], 3)
        self.assertEqual(filas[1][4], 'Sí — Sistemas')

    def test_no_admin_no_puede_descargar_historial_bicicletero(self):
        respuesta = self.client.get(reverse('exportar_historial_bicicletero_excel'))

        self.assertEqual(respuesta.status_code, 302)

    def test_personal_requiere_sector_al_entregar_espacio(self):
        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': 'Luis',
            'apellido': 'Gómez',
            'dni': '22334455',
            'es_personal': 'True',
            'sector': '',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(RegistroBicicletero.objects.exists())
        self.assertContains(
            respuesta, 'Indique el sector para personal de la biblioteca.'
        )

    def test_sector_se_oculta_para_persona_que_no_es_personal(self):
        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'entregar',
            'numero': '1',
            'nombre': '',
            'apellido': 'Gómez',
            'dni': '22334455',
            'es_personal': 'False',
            'sector': '',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(
            respuesta.content.decode(),
            r'id="campo-sector-entrega"\s+hidden',
        )
        self.assertContains(respuesta, "selectorPersonal.value === 'True'")
        self.assertFalse(RegistroBicicletero.objects.exists())

    def test_devolucion_reutiliza_datos_de_quien_retiro(self):
        RegistroBicicletero.objects.create(
            numero=1,
            nombre_entrega='Luis',
            apellido_entrega='Gómez',
            dni_entrega='22334455',
            es_personal_entrega=True,
            sector_entrega='Hemeroteca',
            agente_entrega=self.usuario,
        )

        respuesta = self.client.post(reverse('bicicletero'), {
            'accion': 'devolver',
            'numero': '1',
        })

        self.assertRedirects(respuesta, reverse('bicicletero'))
        registro = RegistroBicicletero.objects.get(numero=1)
        self.assertEqual(registro.nombre_devolucion, 'Luis')
        self.assertEqual(registro.apellido_devolucion, 'Gómez')
        self.assertEqual(registro.dni_devolucion, '22334455')
        self.assertTrue(registro.es_personal_devolucion)
        self.assertEqual(registro.sector_devolucion, 'Hemeroteca')
        self.assertIsNotNone(registro.fecha_devolucion)

    def test_espacio_asignado_no_puede_asignarse_dos_veces(self):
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
        respuesta = self.client.post(reverse('bicicletero'), datos_entrega)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            RegistroBicicletero.objects.filter(
                numero=1, fecha_devolucion__isnull=True
            ).count(),
            1,
        )

    def test_agentes_de_otros_puestos_pueden_acceder_al_bicicletero(self):
        otro_puesto = PuestoSeguridad.objects.create(
            nombre='Puesto 9',
            edificio=self.edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
        )
        self.seleccionar_puesto(otro_puesto)

        tablero = self.client.get(reverse('dashboard'))
        self.assertContains(tablero, reverse('bicicletero'))
        self.assertEqual(self.client.get(reverse('bicicletero')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('historial_bicicletero')).status_code, 200
        )
        self.assertContains(
            self.client.get(reverse('historial')), reverse('bicicletero')
        )

    def test_jerarquia_de_agente_se_guarda_con_area_y_turno(self):
        admin = Usuario.objects.create_user(
            dni='hierarchy-admin',
            first_name='Admin',
            last_name='Sistema',
            password='hierarchy-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': 'hierarchy-agent',
            'first_name': 'Ana',
            'last_name': 'Pérez',
            'legajo': 'L-200',
            'turno': 'ESPECIAL_DIURNO',
            'nivel_jerarquico': 'JEFE_DIVISION',
            'departamento': 'TURNOS_ESPECIALES',
        })

        self.assertRedirects(respuesta, reverse('registrar_usuario'))
        agente = Usuario.objects.get(dni='hierarchy-agent')
        self.assertEqual(agente.nivel_jerarquico, 'JEFE_DIVISION')
        self.assertEqual(agente.departamento, 'TURNOS_ESPECIALES')
        self.assertEqual(agente.turno, 'ESPECIAL_DIURNO')
        self.assertEqual(agente.division, '')

    def test_jerarquia_de_agente_exige_area(self):
        admin = Usuario.objects.create_user(
            dni='hierarchy-admin-2',
            first_name='Admin',
            last_name='Sistema',
            password='hierarchy-admin-2',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.post(reverse('registrar_usuario'), {
            'rol': 'AGENTE',
            'dni': 'hierarchy-agent-2',
            'first_name': 'Luis',
            'last_name': 'Pérez',
            'legajo': 'L-201',
            'turno': 'MANANA',
            'nivel_jerarquico': 'AGENTE',
            'departamento': '',
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Usuario.objects.filter(dni='hierarchy-agent-2').exists())
        self.assertContains(
            respuesta, 'Seleccione el área o equipo al que pertenece.'
        )
        self.assertIn('departamento', respuesta.context['form'].errors)
        self.assertNotIn('turno', respuesta.context['form'].errors)

    def test_admin_puede_acceder_al_bicicletero_desde_el_tablero(self):
        admin = Usuario.objects.create_user(
            dni='bicicletero-admin',
            first_name='Admin',
            last_name='Biblioteca',
            password='bicicletero-admin',
            es_admin=True,
            is_staff=True,
        )
        self.client.force_login(admin)

        tablero = self.client.get(reverse('dashboard'))
        self.assertContains(tablero, reverse('bicicletero'))

        pantalla_bicicletero = self.client.get(reverse('bicicletero'))
        self.assertEqual(pantalla_bicicletero.status_code, 200)
        self.assertContains(pantalla_bicicletero, 'Vista Global (Admin)')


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
        sesion = self.client.session
        sesion['puesto_id'] = self.puesto.id
        sesion.save()

    def test_busqueda_de_legajo_se_indica_con_enter_y_sin_boton(self):
        tablero = self.client.get(reverse('dashboard'))

        self.assertContains(
            tablero,
            'placeholder="Ingrese legajo o DNI y presione Enter..."',
        )
        self.assertContains(tablero, "inputIdentificador?.addEventListener('keydown'")
        self.assertContains(tablero, "event.key === 'Enter'")
        self.assertNotContains(tablero, 'Buscar persona')
        self.assertNotContains(tablero, 'id="btn-buscar-autorizado"')

    def test_agente_reporta_solo_llaves_en_uso_sin_cambiar_su_estado(self):
        tablero = self.client.get(reverse('dashboard'))

        self.assertContains(
            tablero,
            f'aria-label="Reportar incidente de llave {self.llave_en_uso.codigo_nfc}"',
        )
        self.assertContains(tablero, 'data-filtro-llaves="disponibles"')
        self.assertContains(tablero, 'data-filtro-llaves="en_uso"')
        self.assertContains(tablero, self.llave_en_uso.codigo_nfc)
        self.assertContains(tablero, 'name="motivo"')
        self.assertNotContains(tablero, 'name="tipo"')
        self.assertNotContains(
            tablero,
            f'aria-label="Reportar incidente de llave {self.llave_disponible.codigo_nfc}"',
        )

        respuesta = self.client.post(
            reverse('reportar_llave', args=[self.llave_en_uso.id]),
            {'motivo': 'La llave se perdió durante el turno.'},
        )

        self.assertRedirects(respuesta, reverse('dashboard'))
        reporte = ReporteLlave.objects.get(llave=self.llave_en_uso)
        self.assertEqual(reporte.motivo, 'La llave se perdió durante el turno.')
        self.assertEqual(reporte.reportante, self.agente)
        self.assertEqual(reporte.reportante_nombre, 'Agente Reportante')
        self.assertFalse(reporte.revisiones.exists())

        tablero = self.client.get(reverse('dashboard'))
        self.assertContains(tablero, 'badge-incidente-abierto">Incidente abierto')
        self.assertNotContains(
            tablero,
            f'aria-label="Reportar incidente de llave {self.llave_en_uso.codigo_nfc}"',
        )
        self.llave_en_uso.refresh_from_db()
        self.assertEqual(self.llave_en_uso.estado, 'En Uso')

        self.assertEqual(self.client.get(reverse('reportes_llaves')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('historial_reportes_llaves')).status_code, 403
        )

        respuesta_invalida = self.client.post(
            reverse('reportar_llave', args=[self.llave_disponible.id]),
            {'motivo': 'La llave se rompió.'},
        )
        self.assertEqual(respuesta_invalida.status_code, 404)
        self.assertEqual(ReporteLlave.objects.count(), 1)

    def test_llave_reportada_muestra_aviso_si_vuelve_a_disponible(self):
        ReporteLlave.objects.create(
            llave=self.llave_en_uso,
            reportante=self.agente,
            reportante_nombre=self.agente.get_full_name(),
            motivo='La llave fue reportada como perdida.',
        )
        self.llave_en_uso.estado = 'Disponible'
        self.llave_en_uso.save(update_fields=['estado'])

        tablero = self.client.get(reverse('dashboard'))

        self.assertContains(tablero, self.llave_en_uso.codigo_nfc)
        self.assertNotContains(tablero, 'badge-incidente-abierto">Incidente abierto')
        self.assertNotContains(
            tablero,
            f'aria-label="Reportar incidente de llave {self.llave_en_uso.codigo_nfc}"',
        )

    def test_agente_no_puede_enviar_reporte_con_motivo_vacio(self):
        respuesta = self.client.post(
            reverse('reportar_llave', args=[self.llave_en_uso.id]),
            {'motivo': '   '},
        )

        self.assertRedirects(respuesta, reverse('dashboard'))
        self.assertFalse(ReporteLlave.objects.exists())

    def test_estado_de_copia_no_crea_un_incidente(self):
        jefatura = Usuario.objects.create_user(
            dni='reportes-jefe-copia-independiente',
            first_name='Jefa',
            last_name='Copias',
            password='reportes-jefe-copia-independiente',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.client.force_login(jefatura)

        tablero = self.client.get(reverse('dashboard'))

        self.assertContains(tablero, 'Copia 4.º piso: no')
        self.assertNotContains(tablero, 'Reportar sin copia')
        self.assertEqual(ReporteLlave.objects.count(), 0)

    def test_enlace_reportes_se_oculta_en_puesto_sin_modulo_llaves(self):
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
        sesion = self.client.session
        sesion['puesto_id'] = puesto_sin_llaves.id
        sesion.save()

        respuesta = self.client.get(reverse('reportes_llaves'))
        self.assertNotContains(
            respuesta, f'href="{reverse("reportes_llaves")}"'
        )

        sesion = self.client.session
        sesion.pop('puesto_id', None)
        sesion.save()
        respuesta_global = self.client.get(reverse('reportes_llaves'))
        self.assertContains(
            respuesta_global, f'href="{reverse("reportes_llaves")}"'
        )

    def test_jefaturas_pueden_revisar_y_comentar_reportes_abiertos(self):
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

            tablero = self.client.get(reverse('dashboard'))
            self.assertContains(tablero, reverse('reportes_llaves'))
            self.assertContains(tablero, reverse('historial_reportes_llaves'))
            self.assertContains(tablero, 'badge-incidente-abierto">Incidente abierto')

            pantalla_reportes = self.client.get(reverse('reportes_llaves'))
            self.assertContains(pantalla_reportes, 'NFC-EN-USO')
            self.assertContains(pantalla_reportes, 'Oficina Reportes')
            self.assertContains(pantalla_reportes, 'Edificio Reportes')
            self.assertContains(
                pantalla_reportes, 'La llave todavía no fue devuelta.'
            )
            self.assertContains(pantalla_reportes, 'class="tarjeta-reporte-llave"')
            self.assertContains(
                pantalla_reportes,
                '<details class="panel-accion-reporte panel-seguimiento-reporte">',
            )
            self.assertContains(pantalla_reportes, 'Añadir seguimiento')
            self.assertContains(pantalla_reportes, 'Cerrar incidente')

            comentario = f'Comentario de la jefatura {indice}.'
            respuesta = self.client.post(reverse('reportes_llaves'), {
                'accion': 'comentario',
                'reporte_id': reporte.id,
                'comentario': comentario,
            })
            self.assertRedirects(respuesta, reverse('reportes_llaves'))
            self.assertEqual(
                list(reporte.revisiones.values_list('comentario', flat=True)),
                [
                    f'Comentario de la jefatura {numero}.'
                    for numero in range(indice + 1)
                ],
            )

        pantalla_reportes = self.client.get(reverse('reportes_llaves'))
        for indice in range(len(jefaturas)):
            self.assertContains(
                pantalla_reportes, f'Comentario de la jefatura {indice}.'
            )
            self.assertContains(pantalla_reportes, f'Jefatura {indice}')

        reporte.refresh_from_db()
        self.assertEqual(reporte.revisiones.count(), len(jefaturas))

    def test_jefatura_debe_escribir_comentario_para_marcar_visto(self):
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

        respuesta = self.client.post(reverse('reportes_llaves'), {
            'accion': 'comentario',
            'reporte_id': reporte.id,
            'comentario': '   ',
        })

        self.assertRedirects(respuesta, reverse('reportes_llaves'))
        reporte.refresh_from_db()
        self.assertFalse(reporte.revisiones.exists())

    def test_jefatura_puede_cerrar_reporte_y_verlo_en_historial(self):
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

        respuesta = self.client.post(reverse('reportes_llaves'), {
            'accion': 'cerrar',
            'reporte_id': reporte.id,
            'motivo_cierre': 'La llave fue encontrada y no requiere cambio.',
        })

        self.assertRedirects(respuesta, reverse('reportes_llaves'))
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

        pantalla_historial = self.client.get(reverse('historial_reportes_llaves'))
        self.assertContains(pantalla_historial, 'NFC-EN-USO')
        self.assertContains(
            pantalla_historial, 'La llave fue encontrada y no requiere cambio.'
        )
        self.assertContains(pantalla_historial, 'Jefa Cierre')

    def test_jefatura_debe_indicar_motivo_para_cerrar_reporte(self):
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

        respuesta = self.client.post(reverse('reportes_llaves'), {
            'accion': 'cerrar',
            'reporte_id': reporte.id,
            'motivo_cierre': '   ',
        })

        self.assertRedirects(respuesta, reverse('reportes_llaves'))
        reporte.refresh_from_db()
        self.assertIsNone(reporte.fecha_cierre)
        self.assertEqual(reporte.motivo_cierre, '')

    def test_devolver_llave_cierra_reportes_abiertos_y_los_pasa_al_historial(self):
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

        respuesta = self.client.post(
            reverse('confirmar_retiro'),
            data=json.dumps({
                'codigo_nfc': self.llave_en_uso.codigo_nfc,
                'autorizado_id': autorizado.id,
            }),
            content_type='application/json',
        )

        self.assertEqual(respuesta.json()['status'], 'success')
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
        pantalla_historial = self.client.get(reverse('historial_reportes_llaves'))
        self.assertContains(pantalla_historial, 'NFC-EN-USO')
        self.assertContains(pantalla_historial, 'Llave devuelta')

    def test_reporte_impide_eliminar_llave_asociada(self):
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

        respuesta = self.client.post(
            reverse('eliminar_llave', args=[self.llave_en_uso.id])
        )

        self.assertRedirects(respuesta, reverse('configuracion_sistema'))
        self.assertTrue(Llave.objects.filter(pk=self.llave_en_uso.id).exists())
        self.assertTrue(ReporteLlave.objects.exists())


class ActasHallazgoTests(TestCase):
    def setUp(self):
        self.agente = Usuario.objects.create_user(
            dni='actas-agente',
            first_name='Agente',
            last_name='Hallazgo',
            password='actas-agente',
            legajo='LEG-001',
            turno='MANANA',
        )
        edificio_actas = Edificio.objects.create(nombre='Edificio Actas')
        puesto_actas = PuestoSeguridad.objects.create(
            nombre='Puesto Actas',
            edificio=edificio_actas,
            modulo_actas=True,
        )
        sesion = self.client.session
        sesion['puesto_id'] = puesto_actas.id
        sesion.save()
        self.jefatura = Usuario.objects.create_user(
            dni='actas-jefatura',
            first_name='Jefa',
            last_name='Operativa',
            password='actas-jefatura',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.admin = Usuario.objects.create_user(
            dni='actas-admin',
            first_name='Administrativa',
            last_name='Hallazgos',
            password='actas-admin',
            es_admin=True,
            is_staff=True,
        )
        self.datos_formulario = {
            'accion': 'registrar',
            'fecha_hallazgo': '2026-02-01T10:30',
            'descripcion': 'Un paraguas negro.',
            'lugar': 'Pasillo del segundo piso.',
        }

    def crear_acta(self, **campos):
        valores = {
            'numero': 1,
            'anio': 2026,
            'agente': self.agente,
            'agente_nombre': self.agente.get_full_name(),
            'descripcion': 'Un objeto encontrado.',
            'lugar': 'Hall central.',
        }
        valores.update(campos)
        return ActaHallazgo.objects.create(**valores)

    def test_sidebar_de_actas_conserva_los_modulos_del_puesto_actual(self):
        edificio = Edificio.objects.create(nombre='Edificio Sidebar Actas')
        puesto = PuestoSeguridad.objects.create(
            nombre='Puesto Sidebar Actas',
            edificio=edificio,
            modulo_llaves=True,
            modulo_bicicletero=True,
            modulo_automotor=True,
            modulo_actas=True,
            modulo_fajas=True,
        )
        self.client.force_login(self.agente)
        sesion = self.client.session
        sesion['puesto_id'] = puesto.id
        sesion.save()

        respuesta = self.client.get(reverse('actas_hallazgo'))

        for ruta in ('dashboard', 'bicicletero', 'control_automotor'):
            self.assertContains(respuesta, reverse(ruta))
        self.assertContains(respuesta, 'Actas')
        self.assertContains(respuesta, 'Acta de hallazgo')
        self.assertContains(respuesta, 'puesto/images/logo-bcn.jpg')
        self.assertNotContains(respuesta, reverse('actas_violacion_fajas'))
        self.assertNotContains(respuesta, 'Actas por violación de faja')

        bicicletero = self.client.get(reverse('bicicletero'))
        self.assertContains(bicicletero, reverse('bicicletero'))
        self.assertContains(bicicletero, 'Bicicletero')

    def test_actas_se_ocultan_y_bloquean_si_el_puesto_lo_saca(self):
        puesto = PuestoSeguridad.objects.get(nombre='Puesto Actas')
        puesto.modulo_actas = False
        puesto.save(update_fields=['modulo_actas'])
        self.client.force_login(self.agente)

        respuesta = self.client.get(reverse('actas_hallazgo'))

        self.assertRedirects(respuesta, reverse('dashboard'))
        dashboard = self.client.get(reverse('dashboard'))
        self.assertNotContains(dashboard, reverse('actas_hallazgo'))

    def test_ver_todas_muestra_el_historial_sin_escribir_busqueda(self):
        self.crear_acta(
            numero=1,
            estado=ActaHallazgo.ESTADO_PENDIENTE,
        )
        self.crear_acta(
            numero=2,
            estado=ActaHallazgo.ESTADO_ENTREGADO,
        )
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('actas_hallazgo'),
            {'historial': '1'},
        )

        self.assertContains(respuesta, 'Todas las actas')
        self.assertContains(respuesta, 'Un objeto encontrado.')
        self.assertContains(respuesta, 'Ver todas las actas')

    def test_actas_por_violacion_estan_aparte_y_admin_puede_imprimirlas(self):
        puesto = PuestoSeguridad.objects.get(nombre='Puesto Actas')
        puesto.modulo_fajas = True
        puesto.save(update_fields=['modulo_fajas'])
        RegistroFaja.objects.create(
            numero='FC-100',
            lugar='Puerta del depósito',
            motivo_colocacion='Cierre defectuoso.',
            solicita_colocacion_nombre='Personal Solicitante',
            solicita_colocacion_legajo='LEG-002',
            agente_colocacion=self.agente,
            puesto_colocacion=puesto,
            estado=RegistroFaja.ESTADO_VIOLADA,
            motivo_apertura='Se encontró el precinto cortado.',
            solicita_apertura_nombre='Otra Persona',
            solicita_apertura_legajo='LEG-003',
            agente_apertura=self.agente,
            fecha_apertura=timezone.now(),
        )
        RegistroFaja.objects.create(
            numero='FC-101',
            lugar='Acceso fuera del puesto',
            motivo_colocacion='Cierre defectuoso.',
            solicita_colocacion_nombre='Personal Solicitante',
            solicita_colocacion_legajo='LEG-002',
            agente_colocacion=self.agente,
            estado=RegistroFaja.ESTADO_VIOLADA,
        )
        RegistroFaja.objects.create(
            numero='FC-102',
            lugar='Puerta lateral',
            motivo_colocacion='Reparación pendiente.',
            solicita_colocacion_nombre='Personal Solicitante',
            solicita_colocacion_legajo='LEG-002',
            agente_colocacion=self.agente,
            puesto_colocacion=puesto,
            estado=RegistroFaja.ESTADO_COLOCADA,
        )
        self.client.force_login(self.agente)

        actas_hallazgo = self.client.get(reverse('actas_hallazgo'))
        self.assertNotContains(
            actas_hallazgo, 'Actas por violación de faja de clausura'
        )
        self.assertNotContains(actas_hallazgo, 'FC-100')

        respuesta_agente = self.client.get(reverse('actas_violacion_fajas'))
        self.assertEqual(respuesta_agente.status_code, 403)

        faja = RegistroFaja.objects.get(numero='FC-100')
        pdf_agente = self.client.get(
            reverse('acta_violacion_faja_pdf', args=[faja.id])
        )
        self.assertEqual(pdf_agente.status_code, 403)

        jefatura = Usuario.objects.create_user(
            dni='actas-fajas-jefatura',
            first_name='Jefa',
            last_name='Operativa',
            password='actas-fajas-jefatura',
            nivel_jerarquico='JEFE_DEPARTAMENTO',
            departamento='SEGURIDAD',
        )
        self.client.force_login(jefatura)
        reporte_jefatura = self.client.get(reverse('actas_violacion_fajas'))
        self.assertContains(reporte_jefatura, 'FC-100')
        self.assertNotContains(
            reporte_jefatura, reverse('actas_violacion_fajas')
        )
        self.assertNotContains(reporte_jefatura, 'Imprimir acta')

        self.client.force_login(self.admin)
        reporte_admin = self.client.get(reverse('actas_violacion_fajas'))
        self.assertContains(
            reporte_admin, 'Actas por violación de faja de clausura'
        )
        self.assertContains(reporte_admin, 'FC-100')
        self.assertContains(reporte_admin, 'FC-101')
        self.assertContains(reporte_admin, 'Imprimir acta')
        self.assertNotContains(reporte_admin, 'FC-102')

        pdf = self.client.get(
            reverse('acta_violacion_faja_pdf', args=[faja.id])
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        lector_pdf = PdfReader(BytesIO(pdf.content))
        self.assertTrue(lector_pdf.pages[0].images)
        texto_pdf = ' '.join(
            ''.join(
                pagina.extract_text() or ''
                for pagina in lector_pdf.pages
            ).split()
        )
        self.assertIn('ACTA POR VIOLACIÓN DE FAJA DE CLAUSURA', texto_pdf)
        self.assertIn('Biblioteca del Congreso de la Nación', texto_pdf)
        self.assertIn('Dirección de Seguridad', texto_pdf)
        self.assertIn('FC-100', texto_pdf)
        self.assertIn('Se encontró el precinto cortado.', texto_pdf)

    def test_busqueda_muestra_coincidencias_vigentes_y_pagina_las_anteriores(self):
        for numero in range(1, 12):
            self.crear_acta(
                numero=numero,
                estado=ActaHallazgo.ESTADO_RESGUARDADO,
                fecha_resguardo=timezone.now(),
                descripcion=f'Objeto encontrado {numero:02d}.',
            )
        self.client.force_login(self.agente)

        primera_pagina = self.client.get(
            reverse('actas_hallazgo'), {'q': 'objeto'}
        )

        self.assertContains(
            primera_pagina, '11 actas vigentes encontradas'
        )
        self.assertContains(primera_pagina, 'Acta N.º 0011/2026')
        self.assertNotContains(primera_pagina, 'Acta N.º 0001/2026')
        self.assertContains(primera_pagina, 'Página 1 de 2')

        segunda_pagina = self.client.get(
            reverse('actas_hallazgo'), {'q': 'objeto', 'page': 2}
        )
        self.assertContains(segunda_pagina, 'Acta N.º 0001/2026')
        self.assertContains(segunda_pagina, 'Página 2 de 2')

    def test_busqueda_solo_incluye_objetos_en_custodia_que_siguen_vigentes(self):
        ahora = timezone.now()
        self.crear_acta(
            numero=1,
            descripcion='Bufanda roja de lana.',
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=ahora,
        )
        self.crear_acta(
            numero=2,
            descripcion='Bufanda azul.',
            estado=ActaHallazgo.ESTADO_ENTREGADO_ADMIN,
        )
        self.crear_acta(
            numero=3,
            descripcion='Bufanda vencida.',
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=ahora - timedelta(days=100),
        )
        self.crear_acta(
            numero=4,
            descripcion='Bufanda ya entregada.',
            estado=ActaHallazgo.ESTADO_ENTREGADO,
        )
        self.crear_acta(
            numero=5,
            descripcion='Bufanda todavía con la jefatura.',
            estado=ActaHallazgo.ESTADO_PENDIENTE,
        )
        self.crear_acta(
            numero=6,
            descripcion='Guantes resguardados.',
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=ahora,
        )
        self.client.force_login(self.admin)

        resultados = self.client.get(
            reverse('actas_hallazgo'), {'q': 'bufanda'}
        )

        self.assertContains(resultados, '2 actas vigentes encontradas')
        self.assertContains(resultados, 'Bufanda roja de lana.')
        self.assertContains(resultados, 'Bufanda azul.')
        self.assertNotContains(resultados, 'Bufanda vencida.')
        self.assertNotContains(resultados, 'Bufanda ya entregada.')
        self.assertNotContains(resultados, 'Bufanda todavía con la jefatura.')
        self.assertNotContains(resultados, 'Guantes resguardados.')

    def test_agente_registra_acta_con_numero_anual_y_datos_de_agente(self):
        self.client.force_login(self.agente)

        respuesta = self.client.post(
            reverse('actas_hallazgo'), self.datos_formulario
        )

        self.assertRedirects(respuesta, reverse('actas_hallazgo'))
        acta = ActaHallazgo.objects.get()
        self.assertEqual(acta.numero, 1)
        self.assertEqual(acta.anio, timezone.localdate().year)
        self.assertEqual(acta.agente, self.agente)
        self.assertEqual(acta.agente_nombre, 'Agente Hallazgo')
        self.assertEqual(acta.agente_legajo, 'LEG-001')
        self.assertEqual(acta.agente_turno, 'Mañana')
        self.assertEqual(acta.estado, ActaHallazgo.ESTADO_PENDIENTE)

        self.client.post(reverse('actas_hallazgo'), self.datos_formulario)
        self.assertEqual(
            list(
                ActaHallazgo.objects.order_by('numero').values_list(
                    'numero', flat=True
                )
            ),
            [1, 2],
        )

    def test_agente_solo_ve_sus_actas_y_administracion_no_puede_registrar(self):
        acta_propia = self.crear_acta(
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=timezone.now(),
        )
        otro_agente = Usuario.objects.create_user(
            dni='actas-otro-agente',
            first_name='Otro',
            last_name='Agente',
            password='actas-otro-agente',
        )
        self.crear_acta(
            numero=2,
            agente=otro_agente,
            agente_nombre='Otro Agente',
            descripcion='Un objeto hallado por otra persona.',
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=timezone.now(),
        )
        self.client.force_login(self.agente)

        listado = self.client.get(
            reverse('actas_hallazgo'), {'q': 'objeto'}
        )
        self.assertContains(listado, acta_propia.descripcion)
        self.assertNotContains(listado, 'otra persona')

        self.client.force_login(self.jefatura)
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.post(
                reverse('actas_hallazgo'), self.datos_formulario
            ).status_code,
            403,
        )

    def test_jefatura_con_puesto_seleccionado_puede_registrar_acta(self):
        self.client.force_login(self.jefatura)

        listado = self.client.get(reverse('actas_hallazgo'))
        self.assertContains(listado, 'Registrar un objeto hallado')

        respuesta = self.client.post(
            reverse('actas_hallazgo'), self.datos_formulario
        )

        self.assertRedirects(respuesta, reverse('actas_hallazgo'))
        acta = ActaHallazgo.objects.get()
        self.assertEqual(acta.agente, self.jefatura)
        self.assertEqual(acta.agente_nombre, 'Jefa Operativa')
        self.assertEqual(acta.descripcion, 'Un paraguas negro.')
        self.assertEqual(acta.estado, ActaHallazgo.ESTADO_PENDIENTE)

    def test_jefatura_sin_puesto_seleccionado_no_puede_registrar_acta(self):
        self.client.force_login(self.jefatura)
        sesion = self.client.session
        sesion.pop('puesto_id', None)
        sesion.save()

        listado = self.client.get(reverse('actas_hallazgo'))
        self.assertNotContains(listado, 'Registrar un objeto hallado')

        respuesta = self.client.post(
            reverse('actas_hallazgo'), self.datos_formulario
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(ActaHallazgo.objects.exists())

    def test_jefatura_confirma_entrega_y_administracion_resguarda(self):
        acta = self.crear_acta()
        self.client.force_login(self.jefatura)

        listado = self.client.get(reverse('actas_hallazgo'))
        self.assertContains(listado, acta.descripcion)
        self.assertContains(listado, 'Confirmar entrega a División Administrativa')

        respuesta = self.client.post(reverse('actas_hallazgo'), {
            'accion': 'entregar_administracion',
            'acta_id': acta.id,
        })

        self.assertRedirects(respuesta, reverse('actas_hallazgo'))
        acta.refresh_from_db()
        self.assertEqual(acta.estado, ActaHallazgo.ESTADO_ENTREGADO_ADMIN)
        self.assertEqual(acta.entregado_administracion_por, self.jefatura)
        self.assertIsNotNone(acta.fecha_entrega_administracion)

        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('actas_hallazgo'), {
            'accion': 'resguardar',
            'acta_id': acta.id,
        })

        self.assertRedirects(respuesta, reverse('actas_hallazgo'))
        acta.refresh_from_db()
        self.assertEqual(acta.estado, ActaHallazgo.ESTADO_RESGUARDADO)
        self.assertEqual(acta.resguardado_por, self.admin)
        self.assertIsNotNone(acta.fecha_resguardo)

    def test_vencimiento_se_calcula_dos_meses_desde_el_resguardo(self):
        acta = self.crear_acta(
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=timezone.make_aware(datetime(2026, 1, 31, 12, 0)),
        )

        self.assertEqual(acta.fecha_vencimiento.isoformat(), '2026-03-31')
        with patch('puesto.models.timezone.localdate', return_value=datetime(2026, 3, 30).date()):
            self.assertFalse(acta.vencida)
        with patch('puesto.models.timezone.localdate', return_value=datetime(2026, 3, 31).date()):
            self.assertTrue(acta.vencida)

        self.client.force_login(self.admin)
        with patch('puesto.models.timezone.localdate', return_value=datetime(2026, 3, 31).date()):
            respuesta = self.client.get(
                reverse('actas_hallazgo'),
                {'q': 'objeto', 'historial': '1'},
            )
        self.assertContains(respuesta, 'Acta vencida')

        acta.estado = ActaHallazgo.ESTADO_ENTREGADO
        self.assertFalse(acta.vencida)

    def test_administracion_registra_entrega_y_descarga_pdf(self):
        acta = self.crear_acta(
            estado=ActaHallazgo.ESTADO_RESGUARDADO,
            fecha_resguardo=timezone.now(),
        )
        self.client.force_login(self.admin)

        listado_vigente = self.client.get(
            reverse('actas_hallazgo'), {'q': 'objeto'}
        )
        self.assertContains(listado_vigente, 'Generar / imprimir PDF')

        respuesta = self.client.post(reverse('actas_hallazgo'), {
            'accion': 'entregar_objeto',
            'acta_id': acta.id,
            'receptor_nombre': 'Persona Retira',
            'receptor_dni': '12345678',
        })

        self.assertRedirects(respuesta, reverse('actas_hallazgo'))
        acta.refresh_from_db()
        self.assertEqual(acta.estado, ActaHallazgo.ESTADO_ENTREGADO)
        self.assertEqual(acta.receptor_nombre, 'Persona Retira')
        self.assertEqual(acta.receptor_dni, '12345678')

        listado = self.client.get(
            reverse('actas_hallazgo'),
            {'q': 'objeto', 'historial': '1'},
        )
        self.assertContains(listado, 'Generar / imprimir PDF')
        self.assertContains(listado, 'Persona Retira')

        pdf = self.client.get(reverse('acta_hallazgo_pdf', args=[acta.id]))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        lector_pdf = PdfReader(BytesIO(pdf.content))
        self.assertTrue(lector_pdf.pages[0].images)
        texto_pdf = ' '.join(
            ''.join(
                pagina.extract_text() or ''
                for pagina in lector_pdf.pages
            ).split()
        )
        self.assertIn('Acta de hallazgo', texto_pdf)
        self.assertIn('Biblioteca del Congreso de la Nación', texto_pdf)
        self.assertIn('Dirección de Seguridad', texto_pdf)
        self.assertIn('Hall central.', texto_pdf)
        self.assertIn('Un objeto encontrado.', texto_pdf)
        self.assertIn('Persona Retira', texto_pdf)

        self.client.force_login(self.agente)
        self.assertEqual(
            self.client.get(
                reverse('acta_hallazgo_pdf', args=[acta.id])
            ).status_code,
            403,
        )

    def test_administracion_no_puede_registrar_entrega_sin_identificar_receptor(self):
        acta = self.crear_acta(
            estado=ActaHallazgo.ESTADO_ENTREGADO_ADMIN,
        )
        self.client.force_login(self.admin)

        respuesta = self.client.post(reverse('actas_hallazgo'), {
            'accion': 'entregar_objeto',
            'acta_id': acta.id,
            'receptor_nombre': '   ',
            'receptor_dni': '',
        })

        self.assertRedirects(respuesta, reverse('actas_hallazgo'))
        acta.refresh_from_db()
        self.assertEqual(acta.estado, ActaHallazgo.ESTADO_ENTREGADO_ADMIN)
        self.assertIsNone(acta.fecha_entrega_objeto)


class HistorialAdminTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_superuser(
            dni='historial-admin',
            first_name='Admin',
            last_name='Historial',
            password='historial-admin',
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

    def test_historiales_son_visibles_y_eliminables_en_admin(self):
        inicio_admin = self.client.get(reverse('admin:index'))
        self.assertContains(inicio_admin, 'Registro movimientos')
        self.assertContains(inicio_admin, 'Reportes de llaves')
        self.assertContains(inicio_admin, 'Registro bicicletero')
        self.assertContains(inicio_admin, 'Registro automotor')

        for nombre_modelo, campo_fecha, campo_siguiente in (
            ('registromovimiento', 'fecha_retiro', 'codigo_llave'),
            ('reportellave', 'fecha_reporte', 'reportante_nombre'),
            ('registrobicicletero', 'fecha_entrega', 'numero'),
            ('registroautomotor', 'fecha_salida', 'auto'),
        ):
            listado = self.client.get(
                reverse(f'admin:puesto_{nombre_modelo}_changelist')
            )
            self.assertEqual(listado.status_code, 200)
            campos_visibles = [
                campo for campo in listado.context['cl'].list_display
                if campo != 'action_checkbox'
            ]
            self.assertEqual(
                campos_visibles[:2],
                [campo_fecha, campo_siguiente],
            )

        registros = (
            ('reportellave', self.reporte_llave, ReporteLlave),
            ('registrobicicletero', self.registro_bicicletero, RegistroBicicletero),
            ('registroautomotor', self.registro_automotor, RegistroAutomotor),
        )

        for nombre_modelo, registro, modelo in registros:
            with self.subTest(modelo=nombre_modelo):
                url_listado = reverse(f'admin:puesto_{nombre_modelo}_changelist')
                self.assertEqual(self.client.get(url_listado).status_code, 200)

                respuesta_borrado = self.client.post(
                    reverse(
                        f'admin:puesto_{nombre_modelo}_delete',
                        args=[registro.pk],
                    ),
                    {'post': 'yes'},
                )

                self.assertEqual(respuesta_borrado.status_code, 302)
                self.assertFalse(modelo.objects.filter(pk=registro.pk).exists())

    def test_movimientos_de_llave_se_buscan_y_filtran_por_devolucion(self):
        autorizado = Autorizado.objects.create(
            nombre_completo='Persona con llave',
            legajo='LEG-MOV-01',
        )
        llave = Llave.objects.get(codigo_nfc='NFC-REPORTE-ADMIN')
        pendiente = RegistroMovimiento.objects.create(
            llave=llave,
            autorizado=autorizado,
            agente_entrega=self.admin,
        )
        devuelto = RegistroMovimiento.objects.create(
            llave=llave,
            autorizado=autorizado,
            agente_entrega=self.admin,
            autorizado_devolucion=autorizado,
            agente_recibe=self.admin,
            fecha_devolucion=timezone.now(),
        )
        url_listado = reverse('admin:puesto_registromovimiento_changelist')

        for estado, esperado in (
            ('pendiente', pendiente),
            ('devuelta', devuelto),
        ):
            with self.subTest(estado=estado):
                respuesta = self.client.get(
                    url_listado,
                    {'estado_devolucion': estado},
                )
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(
                    list(respuesta.context['cl'].result_list),
                    [esperado],
                )

        respuesta_busqueda = self.client.get(url_listado, {'q': 'LEG-MOV-01'})
        self.assertEqual(respuesta_busqueda.status_code, 200)
        self.assertEqual(
            len(respuesta_busqueda.context['cl'].result_list),
            2,
        )

    def test_modulos_recientes_estan_registrados_en_admin(self):
        for modelo in (ActaHallazgo, RegistroVisita, RegistroFaja):
            with self.subTest(modelo=modelo.__name__):
                self.assertIn(modelo, admin.site._registry)

        for nombre_modelo in ('actahallazgo', 'registrovisita', 'registrofaja'):
            with self.subTest(modelo=nombre_modelo):
                respuesta = self.client.get(
                    reverse(f'admin:puesto_{nombre_modelo}_changelist')
                )
                self.assertEqual(respuesta.status_code, 200)

        request = RequestFactory().get('/admin/')
        self.assertFalse(
            admin.site._registry[ActaHallazgo].has_add_permission(request)
        )
        self.assertFalse(
            admin.site._registry[RegistroFaja].has_add_permission(request)
        )
        self.assertIn(
            'nombre_devolucion',
            admin.site._registry[RegistroBicicletero].list_display,
        )