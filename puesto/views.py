# ==========================================
# 1. IMPORTACIONES
# ==========================================

import json
import csv
from io import BytesIO
from xhtml2pdf import pisa
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from django.conf import settings
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.db.models import Exists, Max, OuterRef, Prefetch, Q
from django.http import (
    HttpResponse, HttpResponseForbidden, HttpResponseNotAllowed, JsonResponse,
)
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test, login_required
from django.views.decorators.csrf import csrf_exempt

from django.template.loader import get_template
from django.contrib.staticfiles import finders

from .models import (
    Auto, Autorizado, Chofer, Llave, Oficina, Edificio, PuestoSeguridad,
    RegistroAutomotor, RegistroBicicletero, RegistroMovimiento, ReporteLlave,
    RevisionReporteLlave, Usuario,
)
from .forms import (
    AutoAutomotorForm, AutorizadoForm, DevolucionAutomotorForm,
    EdificioForm, EntregaBicicleteroForm, LlaveForm, OficinaForm,
    PuestoForm, RegistroUsuarioForm, SalidaAutomotorForm,
)


# ==========================================
# 2. FUNCIONES AUXILIARES
# ==========================================

def es_administrador(user):
    return user.is_authenticated and user.es_admin


def puede_descargar_historial(usuario):
    return usuario.is_authenticated and usuario.puede_descargar_historial


def tiene_acceso_control_automotor(usuario, puesto=None):
    return modulo_habilitado(usuario, puesto, 'modulo_automotor')


def modulo_habilitado(usuario, puesto, nombre_modulo):
    if usuario.es_admin:
        return True
    if puesto is not None:
        return getattr(puesto, nombre_modulo)
    if usuario.es_jefatura_operativa:
        return PuestoSeguridad.objects.filter(
            **{nombre_modulo: True}
        ).exists()
    return False


def puede_operar_modulo(usuario, puesto, nombre_modulo):
    return (
        not usuario.es_admin
        and puesto is not None
        and getattr(puesto, nombre_modulo)
    )


def eliminar_auto_o_archivar(auto):
    if RegistroAutomotor.objects.filter(
        auto=auto, fecha_devolucion__isnull=True
    ).exists():
        return (
            False,
            'No se puede eliminar un auto que todavía tiene una salida activa.',
        )
    if RegistroAutomotor.objects.filter(auto=auto).exists():
        auto.activo = False
        auto.save(update_fields=['activo'])
        return (
            True,
            f'{auto.nombre_visible} fue archivado para conservar su historial.',
        )
    auto.delete()
    return True, 'Auto eliminado correctamente.'


def puesto_de_sesion(request):
    puesto_id = request.session.get('puesto_id')
    if not puesto_id:
        return None
    try:
        return PuestoSeguridad.objects.filter(pk=int(puesto_id)).first()
    except (TypeError, ValueError):
        return None


def nombre_puesto_actual(usuario, puesto):
    if puesto:
        return f'{puesto.nombre} - {puesto.edificio.nombre}'
    if usuario.es_admin:
        return 'Vista Global (Admin)'
    if usuario.nivel_jerarquico == 'SUBDIRECTOR':
        return 'Vista Global (Subdirección)'
    return f'Vista Global ({usuario.get_nivel_jerarquico_display()})'


def nombre_y_legajo_autorizado(autorizado):
    if not autorizado:
        return '—', '—'
    nombre = autorizado.nombre_completo
    if autorizado.tipo == 'MAESTRANZA':
        nombre = f'{nombre} (Maestranza)'
    return nombre, autorizado.legajo or 'No registrado'


def etiqueta_personal_sector(es_personal, sector):
    if es_personal is True:
        return f'Sí — {sector}' if sector else 'Sí'
    if es_personal is False:
        return 'No'
    return '—'


def fila_historial_llaves(movimiento):
    nombre_retiro, legajo_retiro = nombre_y_legajo_autorizado(
        movimiento.autorizado
    )
    if movimiento.autorizado_devolucion:
        nombre_devolucion, legajo_devolucion = nombre_y_legajo_autorizado(
            movimiento.autorizado_devolucion
        )
    elif movimiento.fecha_devolucion:
        nombre_devolucion, legajo_devolucion = 'No registrado', 'No registrado'
    else:
        nombre_devolucion, legajo_devolucion = 'En uso', '—'

    fecha_retiro = (
        timezone.localtime(movimiento.fecha_retiro).strftime('%d/%m/%Y %H:%M')
        if movimiento.fecha_retiro else ''
    )
    fecha_devolucion = (
        timezone.localtime(movimiento.fecha_devolucion).strftime('%d/%m/%Y %H:%M')
        if movimiento.fecha_devolucion else 'En uso'
    )
    oficina = movimiento.llave.oficina
    return [
        fecha_retiro,
        movimiento.llave.codigo_nfc,
        oficina.nombre,
        oficina.edificio.nombre,
        nombre_retiro,
        legajo_retiro,
        movimiento.agente_entrega.get_full_name() if movimiento.agente_entrega else '—',
        fecha_devolucion,
        nombre_devolucion,
        legajo_devolucion,
        movimiento.agente_recibe.get_full_name() if movimiento.agente_recibe else '—',
    ]


def link_callback(uri, rel):
    if uri.startswith(settings.STATIC_URL):
        relative_path = uri.replace(settings.STATIC_URL, '')
        match = finders.find(relative_path)
        if match:
            return match
    return uri


def filtrar_registros_bicicletero(request):
    registros = RegistroBicicletero.objects.filter(
        fecha_devolucion__isnull=False
    ).select_related(
        'agente_entrega', 'agente_recibe'
    ).order_by('-fecha_devolucion')

    inicio = request.GET.get('fecha_inicio', '')
    fin = request.GET.get('fecha_fin', '')
    numero = request.GET.get('numero', '').strip()
    usuario = request.GET.get('usuario', '').strip()
    agente_entrega = request.GET.get('agente_entrega', '').strip()
    agente_recibe = request.GET.get('agente_recibe', '').strip()

    fecha_inicio = parse_date(inicio) if inicio else None
    fecha_fin = parse_date(fin) if fin else None
    if fecha_inicio:
        registros = registros.filter(fecha_devolucion__date__gte=fecha_inicio)
    if fecha_fin:
        registros = registros.filter(fecha_devolucion__date__lte=fecha_fin)
    if numero.isdigit() and 1 <= int(numero) <= 8:
        registros = registros.filter(numero=int(numero))
    if usuario:
        from django.db.models import Q
        registros = registros.filter(
            Q(nombre_entrega__icontains=usuario)
            | Q(apellido_entrega__icontains=usuario)
            | Q(dni_entrega__icontains=usuario)
        )
    if agente_entrega:
        from django.db.models import Q
        registros = registros.filter(
            Q(agente_entrega__first_name__icontains=agente_entrega)
            | Q(agente_entrega__last_name__icontains=agente_entrega)
        )
    if agente_recibe:
        from django.db.models import Q
        registros = registros.filter(
            Q(agente_recibe__first_name__icontains=agente_recibe)
            | Q(agente_recibe__last_name__icontains=agente_recibe)
        )

    return registros, {
        'fecha_inicio': inicio,
        'fecha_fin': fin,
        'numero': numero,
        'usuario': usuario,
        'agente_entrega': agente_entrega,
        'agente_recibe': agente_recibe,
    }


def filtrar_registros_automotor(request):
    registros = RegistroAutomotor.objects.select_related(
        'auto', 'chofer_salida__autorizado',
        'chofer_devolucion__autorizado',
        'agente_entrega', 'agente_recibe', 'puesto_entrega', 'puesto_recibe',
    ).order_by('-fecha_salida')

    inicio = request.GET.get('fecha_inicio', '')
    fin = request.GET.get('fecha_fin', '')
    auto = request.GET.get('auto', '').strip()
    chofer = request.GET.get('chofer', '').strip()
    destino = request.GET.get('destino', '').strip()
    agente_entrega = request.GET.get('agente_entrega', '').strip()
    agente_recibe = request.GET.get('agente_recibe', '').strip()

    fecha_inicio = parse_date(inicio) if inicio else None
    fecha_fin = parse_date(fin) if fin else None
    if fecha_inicio:
        registros = registros.filter(fecha_salida__date__gte=fecha_inicio)
    if fecha_fin:
        registros = registros.filter(fecha_salida__date__lte=fecha_fin)
    if auto.isdigit():
        registros = registros.filter(auto__numero=int(auto))
    if chofer:
        from django.db.models import Q
        registros = registros.filter(
            Q(chofer_salida__nombre_completo__icontains=chofer)
            | Q(chofer_devolucion__nombre_completo__icontains=chofer)
        )
    if destino:
        registros = registros.filter(destino__icontains=destino)
    if agente_entrega:
        from django.db.models import Q
        registros = registros.filter(
            Q(agente_entrega__first_name__icontains=agente_entrega)
            | Q(agente_entrega__last_name__icontains=agente_entrega)
        )
    if agente_recibe:
        from django.db.models import Q
        registros = registros.filter(
            Q(agente_recibe__first_name__icontains=agente_recibe)
            | Q(agente_recibe__last_name__icontains=agente_recibe)
        )

    return registros, {
        'fecha_inicio': inicio,
        'fecha_fin': fin,
        'auto': auto,
        'chofer': chofer,
        'destino': destino,
        'agente_entrega': agente_entrega,
        'agente_recibe': agente_recibe,
    }


def generar_reporte_pdf(template_name, context, filename):
    html = get_template(template_name).render(context)
    pdf_buffer = BytesIO()
    status = pisa.CreatePDF(html, dest=pdf_buffer, link_callback=link_callback)
    if status.err:
        return HttpResponse('Error al generar el PDF.', status=500)

    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def generar_reporte_excel(filename, sheet_title, headers, rows):
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = sheet_title
    sheet.append(headers)

    for cell in sheet[1]:
        cell.font = Font(name='Calibri', bold=True, color='FFFFFF')
        cell.fill = PatternFill(
            start_color='3B82F6', end_color='3B82F6', fill_type='solid'
        )
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for row in rows:
        sheet.append(row)

    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        letter = column[0].column_letter
        width = max(len(str(cell.value or '')) for cell in column) + 4
        sheet.column_dimensions[letter].width = min(max(width, 12), 50)

    workbook.save(response)
    return response


def leer_json_request(request):
    if not request.body:
        return None, JsonResponse({'status': 'error', 'mensaje': 'Cuerpo vacío'}, status=400)

    try:
        return json.loads(request.body), None
    except json.JSONDecodeError:
        return None, JsonResponse({'status': 'error', 'mensaje': 'Formato JSON inválido'}, status=400)


# ==========================================
# 3. VISTAS DE ADMINISTRACIÓN
# ==========================================

def construir_organigrama():
    personal = list(
        Usuario.objects.filter(is_active=True, es_admin=False).order_by(
            'last_name', 'first_name'
        )
    )
    administrativos = list(
        Usuario.objects.filter(is_active=True, es_admin=True).order_by(
            'last_name', 'first_name'
        )
    )
    departamentos = []
    for codigo, nombre in Usuario.DEPARTAMENTO_CHOICES:
        divisiones = []
        for codigo_division, nombre_division in Usuario.DIVISION_CHOICES:
            if Usuario.DIVISION_DEPARTAMENTO[codigo_division] != codigo:
                continue
            divisiones.append({
                'nombre': nombre_division,
                'jefaturas': [
                    persona for persona in personal
                    if persona.nivel_jerarquico == 'JEFE_DIVISION'
                    and persona.division == codigo_division
                ],
                'agentes': [
                    persona for persona in personal
                    if persona.nivel_jerarquico == 'AGENTE'
                    and persona.division == codigo_division
                ],
            })
        departamentos.append({
            'nombre': nombre,
            'jefaturas': [
                persona for persona in personal
                if persona.nivel_jerarquico == 'JEFE_DEPARTAMENTO'
                and persona.departamento == codigo
            ],
            'divisiones': divisiones,
        })

    sin_dependencia = [
        persona for persona in personal
        if (
            persona.nivel_jerarquico == 'JEFE_DEPARTAMENTO'
            and not persona.departamento
        ) or (
            persona.nivel_jerarquico in ['JEFE_DIVISION', 'AGENTE']
            and not persona.division
        )
    ]
    return {
        'administrativos': administrativos,
        'subdirectores': [
            persona for persona in personal
            if persona.nivel_jerarquico == 'SUBDIRECTOR'
        ],
        'departamentos': departamentos,
        'sin_dependencia': sin_dependencia,
    }


@user_passes_test(es_administrador, login_url='/')
def registrar_usuario(request):
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError as error:
                if 'legajo' not in str(error).casefold():
                    raise
                form.add_error(
                    'legajo',
                    'Ya existe un usuario con este número de legajo.',
                )
            else:
                messages.success(request, 'Usuario creado correctamente.')
                return redirect('registrar_usuario')
    else:
        form = RegistroUsuarioForm()
    return render(request, 'puesto/registrar_usuario.html', {
        'form': form,
        'organigrama': construir_organigrama(),
    })

@user_passes_test(es_administrador, login_url='/')
def editar_usuario(request, id):
    registro = get_object_or_404(Usuario, id=id)
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                'Usuario actualizado. La contraseña de acceso es el DNI actual.',
            )
            return redirect('registrar_usuario')
    else:
        # Lógica para adivinar el rol previo:
        if registro.es_admin:
            initial_rol = 'ADMIN'
        elif not registro.legajo:
            initial_rol = 'AGENTE_CONTRATADO'
        else:
            initial_rol = 'AGENTE'
            
        form = RegistroUsuarioForm(instance=registro, initial={'rol': initial_rol})
        
    return render(request, 'puesto/editar_generico.html', {
        'form': form, 
        'titulo': 'Editar Usuario', 
        'url_volver': 'registrar_usuario',
    })

@user_passes_test(es_administrador, login_url='/')
def archivar_usuario(request, user_id):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'mensaje': 'Método no permitido'}, status=405)

    usuario = get_object_or_404(Usuario, id=user_id)
    usuario.is_active = False
    usuario.save()
    messages.success(request, 'Usuario archivado correctamente.')
    return redirect('registrar_usuario')

@user_passes_test(es_administrador, login_url='/')
def gestion_autorizados(request):
    # La gestión de autorizados vive en la pestaña "Personal Autorizado"
    # de la pantalla de Configuración (puesto/configuracion.html).
    # No existe un template propio 'gestion_autorizados.html'; si se
    # entra a esta URL directamente, redirigimos a Configuración.
    if request.method == 'POST':
        form = AutorizadoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Autorizado registrado correctamente.')
            return redirect('configuracion_sistema')
    return redirect('configuracion_sistema')

@user_passes_test(es_administrador, login_url='/')
def archivar_autorizado(request, autorizado_id):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'mensaje': 'Método no permitido'}, status=405)

    autorizado = get_object_or_404(Autorizado, id=autorizado_id)
    autorizado.activo = False
    autorizado.save()
    messages.success(request, 'Autorizado archivado correctamente.')
    return redirect('configuracion_sistema')


# ==========================================
# 4. VISTAS DEL PUESTO DE GUARDIA
# ==========================================

@login_required(login_url='login')
def seleccionar_puesto(request):
    if request.user.es_admin:
        return redirect('dashboard')
    if request.user.es_jefatura_operativa and request.method != 'POST':
        return redirect('dashboard')
    if request.method == 'POST':
        puesto_id = request.POST.get('puesto_id')
        if not puesto_id:
            request.session.pop('puesto_id', None)
            return redirect('dashboard')
        puesto = get_object_or_404(PuestoSeguridad, pk=puesto_id)
        request.session['puesto_id'] = puesto.pk
        return redirect('dashboard')
    puestos = PuestoSeguridad.objects.select_related('edificio').order_by(
        'edificio__nombre', 'nombre'
    )
    return render(request, 'puesto/seleccionar_puesto.html', {'puestos': puestos})

@login_required(login_url='login')
def dashboard_guardia(request):
    usuario = request.user
    puesto = None if usuario.es_admin else puesto_de_sesion(request)
    llaves_habilitado = modulo_habilitado(
        usuario, puesto, 'modulo_llaves'
    )
    bicicletero_habilitado = modulo_habilitado(
        usuario, puesto, 'modulo_bicicletero'
    )
    control_automotor_habilitado = tiene_acceso_control_automotor(
        usuario, puesto
    )
    if puesto is not None and not llaves_habilitado:
        if control_automotor_habilitado:
            return redirect('control_automotor')
        if bicicletero_habilitado:
            return redirect('bicicletero')

    if usuario.es_admin or (usuario.es_jefatura_operativa and puesto is None):
        llaves = Llave.objects.all() if llaves_habilitado else Llave.objects.none()
    else:
        if puesto is None:
            return redirect('seleccionar_puesto')
        llaves = (
            Llave.objects.filter(oficina__edificio=puesto.edificio)
            if llaves_habilitado else Llave.objects.none()
        )
    llaves = llaves.annotate(
        tiene_reporte=Exists(
            ReporteLlave.objects.filter(
                llave_id=OuterRef('pk'),
                fecha_cierre__isnull=True,
            )
        )
    )

    vista_global_tablero = (
        puesto is None and (usuario.es_admin or usuario.es_jefatura_operativa)
    )
    tablero_por_edificio = []
    if vista_global_tablero and llaves_habilitado:
        grupos_por_edificio = {}

        def grupo_para_edificio(edificio):
            if edificio.pk not in grupos_por_edificio:
                grupos_por_edificio[edificio.pk] = {
                    'edificio': edificio,
                    'puestos': [],
                    'disponibles': [],
                    'en_uso': [],
                }
            return grupos_por_edificio[edificio.pk]

        puestos_con_llaves = PuestoSeguridad.objects.filter(
            modulo_llaves=True
        ).select_related('edificio').order_by('edificio__nombre', 'nombre')
        for puesto_con_llaves in puestos_con_llaves:
            grupo_para_edificio(puesto_con_llaves.edificio)[
                'puestos'
            ].append(puesto_con_llaves)

        llaves_globales = llaves.select_related(
            'oficina__edificio'
        ).order_by(
            'oficina__edificio__nombre', 'oficina__nombre', 'codigo_nfc'
        )
        for llave in llaves_globales:
            grupo = grupo_para_edificio(llave.oficina.edificio)
            estado = (
                'disponibles' if llave.estado == 'Disponible' else 'en_uso'
            )
            grupo[estado].append(llave)

        tablero_por_edificio = sorted(
            grupos_por_edificio.values(),
            key=lambda grupo: grupo['edificio'].nombre.casefold(),
        )

    contexto = {
        'disponibles': llaves.filter(estado='Disponible').order_by('oficina__nombre'),
        'en_uso': llaves.filter(estado='En Uso'),
        'vista_global_tablero': vista_global_tablero,
        'tablero_por_edificio': tablero_por_edificio,
        'puesto_actual': nombre_puesto_actual(usuario, puesto),
        'operaciones_habilitadas': puede_operar_modulo(
            usuario, puesto, 'modulo_llaves'
        ),
        'llaves_habilitado': llaves_habilitado,
        'solo_lectura_global': (
            (usuario.es_admin or usuario.es_jefatura_operativa)
            and puesto is None
        ),
        'bicicletero_habilitado': bicicletero_habilitado,
        'control_automotor_habilitado': control_automotor_habilitado,
    }
    return render(request, 'puesto/dashboard.html', contexto)


@login_required(login_url='login')
def reportar_llave(request, llave_id):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    puesto = puesto_de_sesion(request)
    if not puede_operar_modulo(request.user, puesto, 'modulo_llaves'):
        return HttpResponseForbidden(
            'Debe tener un puesto habilitado para reportar una llave.'
        )

    llave = get_object_or_404(
        Llave,
        pk=llave_id,
        estado='En Uso',
        oficina__edificio_id=puesto.edificio_id,
    )
    motivo = request.POST.get('motivo', '').strip()
    if not motivo:
        messages.error(request, 'Escriba el motivo del reporte.')
        return redirect('dashboard')

    nombre_reportante = (
        request.user.get_full_name().strip() or request.user.dni
    )
    ReporteLlave.objects.create(
        llave=llave,
        reportante=request.user,
        reportante_nombre=nombre_reportante,
        motivo=motivo,
    )
    messages.success(request, 'El reporte de llave se envió a las jefaturas.')
    return redirect('dashboard')


@login_required(login_url='login')
def reportes_llaves(request):
    if not request.user.es_jefatura_operativa:
        return HttpResponseForbidden(
            'Solo la subdirección y las jefaturas pueden revisar reportes.'
        )

    if request.method == 'POST':
        accion = request.POST.get('accion', '')
        if accion == 'cerrar':
            motivo_cierre = request.POST.get('motivo_cierre', '').strip()
            if not motivo_cierre:
                messages.error(request, 'Escriba el motivo del cierre.')
                return redirect('reportes_llaves')

            reporte = get_object_or_404(
                ReporteLlave,
                pk=request.POST.get('reporte_id'),
                fecha_cierre__isnull=True,
            )
            reporte.fecha_cierre = timezone.now()
            reporte.cerrado_por = request.user
            reporte.motivo_cierre = motivo_cierre
            reporte.save(update_fields=[
                'fecha_cierre', 'cerrado_por', 'motivo_cierre',
            ])
            messages.success(request, 'El reporte se cerró y quedó en el historial.')
            return redirect('reportes_llaves')

        if accion != 'comentario':
            messages.error(request, 'La acción solicitada no es válida.')
            return redirect('reportes_llaves')

        comentario = request.POST.get('comentario', '').strip()
        if not comentario:
            messages.error(request, 'Ingrese un comentario sobre la acción realizada.')
            return redirect('reportes_llaves')

        reporte = get_object_or_404(
            ReporteLlave,
            pk=request.POST.get('reporte_id'),
            fecha_cierre__isnull=True,
        )
        revisor_nombre = (
            request.user.get_full_name().strip() or request.user.dni
        )
        RevisionReporteLlave.objects.create(
            reporte=reporte,
            revisor=request.user,
            revisor_nombre=revisor_nombre,
            comentario=comentario,
        )
        messages.success(
            request, 'Se agregó el comentario y el reporte quedó marcado como visto.'
        )
        return redirect('reportes_llaves')

    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])

    reportes = ReporteLlave.objects.filter(
        fecha_cierre__isnull=True
    ).select_related(
        'llave__oficina__edificio', 'reportante'
    ).prefetch_related('revisiones')
    return render(request, 'puesto/reportes_llaves.html', {
        'reportes': Paginator(reportes, 50).get_page(
            request.GET.get('page')
        ),
        'puesto_actual': nombre_puesto_actual(
            request.user, puesto_de_sesion(request)
        ),
    })


@login_required(login_url='login')
def historial_reportes_llaves(request):
    if not request.user.es_jefatura_operativa:
        return HttpResponseForbidden(
            'Solo la subdirección y las jefaturas pueden consultar el historial de reportes.'
        )

    reportes = ReporteLlave.objects.filter(
        fecha_cierre__isnull=False
    ).select_related(
        'llave__oficina__edificio', 'reportante', 'cerrado_por'
    ).prefetch_related('revisiones').order_by(
        '-fecha_cierre', '-fecha_reporte'
    )
    return render(request, 'puesto/historial_reportes_llaves.html', {
        'reportes': Paginator(reportes, 50).get_page(
            request.GET.get('page')
        ),
        'puesto_actual': nombre_puesto_actual(
            request.user, puesto_de_sesion(request)
        ),
    })


@login_required(login_url='login')
def bicicletero(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    bicicletero_habilitado = modulo_habilitado(
        request.user, puesto, 'modulo_bicicletero'
    )
    if not bicicletero_habilitado:
        if request.method == 'POST':
            return HttpResponseForbidden(
                'El bicicletero no está habilitado para este puesto.'
            )
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(request, 'El bicicletero no está habilitado para este puesto.')
        return redirect('dashboard')
    operaciones_habilitadas = puede_operar_modulo(
        request.user, puesto, 'modulo_bicicletero'
    )
    if request.method == 'POST' and not operaciones_habilitadas:
        return HttpResponseForbidden(
            'El personal administrativo solo puede consultar el bicicletero.'
            if request.user.es_admin
            else 'Seleccione un puesto antes de operar el bicicletero.'
        )

    numeros_ocupados = set(
        RegistroBicicletero.objects.filter(fecha_devolucion__isnull=True)
        .values_list('numero', flat=True)
    )
    numeros_disponibles = [
        numero for numero in range(1, 9) if numero not in numeros_ocupados
    ]
    form_entrega = EntregaBicicleteroForm(
        request.POST if request.method == 'POST' and request.POST.get('accion') == 'entregar' else None,
        numeros_disponibles=numeros_disponibles,
    )
    abrir_modal_entrega = False
    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'entregar':
            if form_entrega.is_valid():
                datos = form_entrega.cleaned_data
                try:
                    with transaction.atomic():
                        RegistroBicicletero.objects.create(
                            numero=datos['numero'],
                            puesto_entrega=puesto,
                            nombre_entrega=datos['nombre'].strip(),
                            apellido_entrega=datos['apellido'].strip(),
                            dni_entrega=datos['dni'].strip(),
                            es_personal_entrega=datos['es_personal'],
                            sector_entrega=datos['sector'].strip() if datos['es_personal'] else '',
                            agente_entrega=request.user,
                        )
                except IntegrityError:
                    messages.error(request, 'Ese número acaba de ser asignado. Actualice la página e intente nuevamente.')
                    abrir_modal_entrega = True
                else:
                    messages.success(request, f'Número {datos["numero"]} entregado correctamente.')
                    return redirect('bicicletero')
            else:
                abrir_modal_entrega = True
        elif accion == 'devolver':
            numero = request.POST.get('numero', '')
            if numero not in {str(n) for n in range(1, 9)}:
                messages.error(request, 'Seleccione un número válido para registrar la devolución.')
            else:
                try:
                    with transaction.atomic():
                        registro = RegistroBicicletero.objects.select_for_update().get(
                            numero=int(numero), fecha_devolucion__isnull=True
                        )
                        registro.nombre_devolucion = registro.nombre_entrega
                        registro.apellido_devolucion = registro.apellido_entrega
                        registro.dni_devolucion = registro.dni_entrega
                        registro.es_personal_devolucion = registro.es_personal_entrega
                        registro.sector_devolucion = registro.sector_entrega
                        registro.agente_recibe = request.user
                        registro.puesto_recibe = puesto
                        registro.fecha_devolucion = timezone.now()
                        registro.save()
                except RegistroBicicletero.DoesNotExist:
                    messages.error(request, 'Ese número ya fue devuelto o no está asignado.')
                else:
                    messages.success(request, f'Número {registro.numero} devuelto correctamente.')
                    return redirect('bicicletero')
        else:
            messages.error(request, 'No se pudo identificar la operación solicitada.')

    registros_activos = {
        registro.numero: registro
        for registro in RegistroBicicletero.objects.filter(
            fecha_devolucion__isnull=True
        ).select_related('puesto_entrega').order_by('numero')
    }
    espacios = []
    for numero in range(1, 9):
        espacios.append({
            'numero': numero,
            'registro': registros_activos.get(numero),
        })

    return render(request, 'puesto/bicicletero.html', {
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'operaciones_habilitadas': operaciones_habilitadas,
        'solo_lectura_global': (
            (request.user.es_admin or request.user.es_jefatura_operativa)
            and puesto is None
        ),
        'control_automotor_habilitado': tiene_acceso_control_automotor(
            request.user, puesto
        ),
        'llaves_habilitado': modulo_habilitado(
            request.user, puesto, 'modulo_llaves'
        ),
        'espacios': espacios,
        'numeros_disponibles': numeros_disponibles,
        'form_entrega': form_entrega,
        'abrir_modal_entrega': abrir_modal_entrega,
    })


@login_required(login_url='login')
def historial_bicicletero(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    bicicletero_habilitado = modulo_habilitado(
        request.user, puesto, 'modulo_bicicletero'
    )
    if not bicicletero_habilitado:
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(request, 'El historial del bicicletero no está habilitado para este puesto.')
        return redirect('dashboard')

    registros, valores_filtro = filtrar_registros_bicicletero(request)
    if puesto is not None:
        registros = registros.filter(
            Q(puesto_entrega=puesto) | Q(puesto_recibe=puesto)
        )
    filtros_query = request.GET.copy()
    filtros_query.pop('page', None)
    return render(request, 'puesto/historial_bicicletero.html', {
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'control_automotor_habilitado': tiene_acceso_control_automotor(
            request.user, puesto
        ),
        'bicicletero_habilitado': bicicletero_habilitado,
        'llaves_habilitado': modulo_habilitado(
            request.user, puesto, 'modulo_llaves'
        ),
        'page_obj': Paginator(registros, 50).get_page(request.GET.get('page')),
        **valores_filtro,
        'filtros_query': filtros_query.urlencode(),
        'export_query': filtros_query.urlencode(),
    })


@login_required(login_url='login')
def historial_automotor(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not tiene_acceso_control_automotor(request.user, puesto):
        messages.error(
            request,
            'El historial automotor no está habilitado para este puesto.',
        )
        return redirect('dashboard')

    registros, filtros = filtrar_registros_automotor(request)
    if puesto is not None:
        registros = registros.filter(
            Q(puesto_entrega=puesto) | Q(puesto_recibe=puesto)
        )
    filtros_query = request.GET.copy()
    filtros_query.pop('page', None)
    return render(request, 'puesto/historial_automotor.html', {
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'bicicletero_habilitado': (
            modulo_habilitado(request.user, puesto, 'modulo_bicicletero')
        ),
        'control_automotor_habilitado': True,
        'llaves_habilitado': modulo_habilitado(
            request.user, puesto, 'modulo_llaves'
        ),
        'page_obj': Paginator(registros, 50).get_page(request.GET.get('page')),
        **filtros,
        'filtros_query': filtros_query.urlencode(),
        'export_query': filtros_query.urlencode(),
    })


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_bicicletero_pdf(request):
    registros, _ = filtrar_registros_bicicletero(request)
    return generar_reporte_pdf(
        'puesto/reporte_pdf_bicicletero.html',
        {'registros': registros},
        'historial_bicicletero.pdf',
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_bicicletero_excel(request):
    registros, _ = filtrar_registros_bicicletero(request)
    filas = [
        [
            timezone.localtime(registro.fecha_entrega).strftime('%d/%m/%Y %H:%M'),
            registro.numero,
            f'{registro.nombre_entrega} {registro.apellido_entrega}',
            registro.dni_entrega,
            etiqueta_personal_sector(
                registro.es_personal_entrega, registro.sector_entrega
            ),
            registro.agente_entrega.get_full_name() if registro.agente_entrega else '-',
            timezone.localtime(registro.fecha_devolucion).strftime('%d/%m/%Y %H:%M') if registro.fecha_devolucion else '-',
            f'{registro.nombre_devolucion} {registro.apellido_devolucion}'.strip() or '-',
            registro.dni_devolucion or '-',
            etiqueta_personal_sector(
                registro.es_personal_devolucion, registro.sector_devolucion
            ),
            registro.agente_recibe.get_full_name() if registro.agente_recibe else '-',
        ]
        for registro in registros
    ]
    return generar_reporte_excel(
        'historial_bicicletero.xlsx',
        'Historial Bicicletero',
        [
            'Fecha y hora de entrega', 'Espacio', 'Quién retiró', 'DNI',
            'Personal / sector', 'Agente que entregó',
            'Fecha y hora de devolución', 'Quién devolvió', 'DNI de quien devolvió',
            'Personal / sector', 'Agente que recibió',
        ],
        filas,
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_automotor_pdf(request):
    registros, _ = filtrar_registros_automotor(request)
    return generar_reporte_pdf(
        'puesto/reporte_pdf_automotor.html',
        {'registros': registros},
        'historial_automotor.pdf',
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_automotor_excel(request):
    registros, _ = filtrar_registros_automotor(request)
    filas = [
        [
            timezone.localtime(registro.fecha_salida).strftime('%d/%m/%Y %H:%M'),
            registro.auto.nombre_visible,
            registro.auto.patente or 'Patente pendiente',
            registro.chofer_salida.nombre_completo,
            (
                registro.chofer_salida.autorizado.legajo
                if registro.chofer_salida.autorizado
                and registro.chofer_salida.autorizado.legajo
                else 'No registrado'
            ),
            registro.destino or 'Destino libre',
            registro.agente_entrega.get_full_name() if registro.agente_entrega else '-',
            registro.chofer_devolucion.nombre_completo if registro.chofer_devolucion else 'En uso',
            (
                registro.chofer_devolucion.autorizado.legajo
                if registro.chofer_devolucion
                and registro.chofer_devolucion.autorizado
                and registro.chofer_devolucion.autorizado.legajo
                else 'No registrado'
                if registro.chofer_devolucion
                else '—'
            ),
            (
                'Sí' if registro.llave_devuelta is True
                else 'No' if registro.llave_devuelta is False
                else '-'
            ),
            registro.agente_recibe.get_full_name() if registro.agente_recibe else '-',
            timezone.localtime(registro.fecha_devolucion).strftime('%d/%m/%Y %H:%M') if registro.fecha_devolucion else 'En uso',
        ]
        for registro in registros
    ]
    return generar_reporte_excel(
        'historial_automotor.xlsx',
        'Historial Automotor',
        [
            'Fecha salida', 'Auto', 'Patente', 'Chofer salida',
            'Legajo chofer salida', 'Destino', 'Agente entrega',
            'Chofer devolución', 'Legajo chofer devolución',
            'Llave devuelta', 'Agente recibe', 'Fecha devolución',
        ],
        filas,
    )


@login_required(login_url='login')
def control_automotor(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not tiene_acceso_control_automotor(request.user, puesto):
        if request.method == 'POST':
            return HttpResponseForbidden(
                'El control automotor no está habilitado para este puesto.'
            )
        messages.error(
            request,
            'El control automotor no está habilitado para este puesto.',
        )
        return redirect('dashboard')
    operaciones_habilitadas = puede_operar_modulo(
        request.user, puesto, 'modulo_automotor'
    )
    acciones_configuracion_auto = {
        'crear_auto', 'editar_auto', 'eliminar_auto', 'restaurar_auto',
    }
    if (
        request.method == 'POST'
        and request.POST.get('accion') in acciones_configuracion_auto
    ):
        return HttpResponseForbidden(
            'La administración de autos está disponible en Configuración.'
        )
    if request.method == 'POST' and not operaciones_habilitadas:
        return HttpResponseForbidden(
            'El personal administrativo solo puede consultar el control automotor.'
            if request.user.es_admin
            else 'Seleccione un puesto antes de operar el control automotor.'
        )

    form_salida = SalidaAutomotorForm()
    form_devolucion = DevolucionAutomotorForm()
    modal_abierto = ''
    auto_modal = None

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'salida':
            auto_modal = get_object_or_404(
                Auto, pk=request.POST.get('auto_id'), activo=True
            )
            form_salida = SalidaAutomotorForm(request.POST)
            if form_salida.is_valid():
                auto_ocupado = False
                try:
                    with transaction.atomic():
                        auto_bloqueado = Auto.objects.select_for_update().get(pk=auto_modal.pk)
                        auto_ocupado = RegistroAutomotor.objects.filter(
                            auto=auto_bloqueado,
                            fecha_devolucion__isnull=True,
                        ).exists()
                        if not auto_ocupado:
                            RegistroAutomotor.objects.create(
                                auto=auto_bloqueado,
                                chofer_salida=form_salida.cleaned_data['chofer'],
                                destino=form_salida.cleaned_data['destino'],
                                agente_entrega=request.user,
                                puesto_entrega=puesto,
                            )
                except IntegrityError:
                    messages.error(request, 'Ese auto acaba de ser asignado. Actualice la página.')
                    return redirect('control_automotor')
                if auto_ocupado:
                    messages.error(request, 'Ese auto ya está asignado.')
                    return redirect('control_automotor')
                messages.success(
                    request, f'{auto_modal.nombre_visible} asignado correctamente.'
                )
                return redirect('control_automotor')
            modal_abierto = 'salida'
        elif accion == 'devolucion':
            auto_modal = get_object_or_404(
                Auto, pk=request.POST.get('auto_id'), activo=True
            )
            form_devolucion = DevolucionAutomotorForm(request.POST)
            if form_devolucion.is_valid():
                with transaction.atomic():
                    registro = RegistroAutomotor.objects.select_for_update().filter(
                        auto=auto_modal,
                        fecha_devolucion__isnull=True,
                    ).first()
                    if registro is None:
                        messages.error(request, 'Ese auto ya fue devuelto.')
                        return redirect('control_automotor')
                    registro.chofer_devolucion = form_devolucion.cleaned_data['chofer']
                    registro.llave_devuelta = form_devolucion.cleaned_data['llave_devuelta']
                    registro.agente_recibe = request.user
                    registro.puesto_recibe = puesto
                    registro.fecha_devolucion = timezone.now()
                    registro.save()
                if registro.llave_devuelta:
                    messages.success(
                        request,
                        f'{auto_modal.nombre_visible} devuelto con su llave.',
                    )
                else:
                    messages.warning(
                        request,
                        f'{auto_modal.nombre_visible} devuelto; no se registró la entrega de la llave.',
                    )
                return redirect('control_automotor')
            modal_abierto = 'devolucion'
        else:
            messages.error(request, 'No se pudo identificar la operación automotor.')
            return redirect('control_automotor')

    autos = list(Auto.objects.filter(activo=True).order_by('numero'))
    auto_ids = [auto.id for auto in autos]
    registros_activos = {
        registro.auto_id: registro
        for registro in RegistroAutomotor.objects.filter(
            auto_id__in=auto_ids,
            fecha_devolucion__isnull=True,
        ).select_related('chofer_salida', 'puesto_entrega')
    }
    ultimas_devoluciones = {}
    for registro in RegistroAutomotor.objects.filter(
        auto_id__in=auto_ids,
        fecha_devolucion__isnull=False,
    ).order_by('-fecha_devolucion'):
        ultimas_devoluciones.setdefault(registro.auto_id, registro)

    choferes = Chofer.objects.filter(activo=True).filter(
        Q(autorizado__isnull=True)
        | Q(autorizado__es_chofer=True, autorizado__activo=True)
    ).select_related('autorizado').order_by('nombre_completo')
    return render(request, 'puesto/control_automotor.html', {
        'autos': [
            {
                'auto': auto,
                'registro': registros_activos.get(auto.id),
                'ultima_devolucion': ultimas_devoluciones.get(auto.id),
            }
            for auto in autos
        ],
        'choferes_destino_libre': list(
            choferes.filter(destino_libre=True).values_list('id', flat=True)
        ),
        'form_salida': form_salida,
        'form_devolucion': form_devolucion,
        'modal_abierto': modal_abierto,
        'auto_modal': auto_modal,
        'bicicletero_habilitado': modulo_habilitado(
            request.user, puesto, 'modulo_bicicletero'
        ),
        'control_automotor_habilitado': True,
        'llaves_habilitado': modulo_habilitado(
            request.user, puesto, 'modulo_llaves'
        ),
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'operaciones_habilitadas': operaciones_habilitadas,
        'solo_lectura_global': (
            (request.user.es_admin or request.user.es_jefatura_operativa)
            and puesto is None
        ),
    })


@csrf_exempt
def procesar_nfc(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)
    if request.method == 'POST':
        if request.user.es_admin:
            return JsonResponse({
                'status': 'error',
                'mensaje': 'El personal administrativo solo puede consultar el tablero.',
            }, status=403)
        data, error_response = leer_json_request(request)
        if error_response is not None: return error_response

        try:
            codigo = (data.get('codigo_nfc') or '').strip()
            if not codigo: return JsonResponse({'status': 'error', 'mensaje': 'Ingrese un código NFC válido'}, status=400)
            puesto = puesto_de_sesion(request)
            if puesto is None:
                return JsonResponse({
                    'status': 'error',
                    'mensaje': 'Seleccione un puesto antes de operar llaves.',
                }, status=403)
            if not puesto.modulo_llaves:
                return JsonResponse({
                    'status': 'error',
                    'mensaje': 'El módulo de llaves no está habilitado para este puesto.',
                }, status=403)
            llave = Llave.objects.get(codigo_nfc=codigo)
            if puesto and llave.oficina.edificio_id != puesto.edificio_id:
                return JsonResponse({'status': 'error', 'mensaje': 'Esta llave pertenece a otro edificio y no puede gestionarse desde aquí.'})

            if llave.estado == 'Disponible':
                return JsonResponse({'status': 'success', 'action': 'retiro_pendiente', 'sector': llave.oficina.nombre, 'es_maestranza': False})
            else:
                movimiento = RegistroMovimiento.objects.filter(llave=llave, fecha_devolucion__isnull=True).last()
                quien_la_tenia = movimiento.autorizado.nombre_completo if movimiento else "Desconocido"
                return JsonResponse({'status': 'success', 'action': 'devolucion_pendiente', 'sector': llave.oficina.nombre, 'autorizado_previo': quien_la_tenia, 'es_maestranza': False})
        except Llave.DoesNotExist:
            return JsonResponse({'status': 'error', 'mensaje': 'Llave no reconocida'})
    return JsonResponse({'status': 'error', 'mensaje': 'Método no permitido'}, status=405)

@csrf_exempt
def buscar_autorizado(request):
    """Busca un Autorizado por legajo o DNI para mostrarlo en el modal antes de confirmar."""
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)

    identificador = (request.GET.get('identificador') or '').strip()
    codigo_llave = (request.GET.get('llave') or '').strip() # Recibimos la llave que se escaneó

    if request.user.es_admin:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'El personal administrativo solo puede consultar el tablero.',
        }, status=403)

    puesto = puesto_de_sesion(request)
    if puesto is None:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'Seleccione un puesto antes de buscar autorizados.',
        }, status=403)
    if not puesto.modulo_llaves:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'El módulo de llaves no está habilitado para este puesto.',
        }, status=403)

    if not identificador:
        return JsonResponse({'status': 'error', 'mensaje': 'Ingrese un legajo o DNI'})

    autorizado = Autorizado.objects.filter(legajo=identificador, activo=True).first() or \
                 Autorizado.objects.filter(dni=identificador, activo=True).first()

    if not autorizado:
        return JsonResponse({'status': 'error', 'mensaje': 'No existe un autorizado activo con ese legajo/DNI'})

    llave = Llave.objects.filter(codigo_nfc=codigo_llave).first() if codigo_llave else None
    if puesto and codigo_llave and llave and llave.oficina.edificio_id != puesto.edificio_id:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'Esta llave pertenece a otro edificio y no puede gestionarse desde aquí.',
        }, status=403)

    # NUEVO: Validar oficina directamente al buscar (Mejora la experiencia del guardia)
    if codigo_llave and autorizado.tipo != 'MAESTRANZA':
        # Solo bloqueamos si es un Retiro (Disponible). Si está devolviendo, dejamos pasar.
        if llave and llave.estado == 'Disponible':
            if autorizado.oficina_id != llave.oficina_id:
                oficina_real = autorizado.oficina.nombre if autorizado.oficina else "ninguna oficina"
                return JsonResponse({
                    'status': 'error', 
                    'mensaje': f'Bloqueado: No puede retirar esta llave.'
                })

    return JsonResponse({
        'status': 'success',
        'id': autorizado.id,
        'nombre_completo': autorizado.nombre_completo,
        'tipo': autorizado.get_tipo_display(),
        'tipo_codigo': autorizado.tipo,
        'oficina': autorizado.oficina.nombre if autorizado.oficina else None,
    })

@csrf_exempt
def confirmar_retiro(request):
    if not request.user.is_authenticated: return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)
    if request.method == 'POST':
        if request.user.es_admin:
            return JsonResponse({
                'status': 'error',
                'mensaje': 'El personal administrativo solo puede consultar el tablero.',
            }, status=403)
        data, error_response = leer_json_request(request)
        if error_response is not None: return error_response

        try:
            codigo = (data.get('codigo_nfc') or '').strip()
            autorizado_id = data.get('autorizado_id')
            identificador = data.get('identificador')
            puesto_operacion = puesto_de_sesion(request)
            if puesto_operacion is None:
                return JsonResponse({
                    'status': 'error',
                    'mensaje': 'Seleccione un puesto antes de operar llaves.',
                }, status=403)
            if not puesto_operacion.modulo_llaves:
                return JsonResponse({
                    'status': 'error',
                    'mensaje': 'El módulo de llaves no está habilitado para este puesto.',
                }, status=403)
            llave = Llave.objects.get(codigo_nfc=codigo)
            if puesto_operacion and llave.oficina.edificio_id != puesto_operacion.edificio_id:
                return JsonResponse({'status': 'error', 'mensaje': 'Esta llave pertenece a otro edificio.'})

            if autorizado_id:
                autorizado = Autorizado.objects.filter(id=autorizado_id, activo=True).first()
            else:
                autorizado = Autorizado.objects.filter(legajo=identificador, activo=True).first() or \
                             Autorizado.objects.filter(dni=identificador, activo=True).first()
            
            if not autorizado: return JsonResponse({'status': 'error', 'mensaje': 'Autorizado no encontrado'})

            if llave.estado == 'En Uso':
                movimiento = RegistroMovimiento.objects.filter(llave=llave, fecha_devolucion__isnull=True).last()
                if movimiento:
                    fecha_devolucion = timezone.now()
                    with transaction.atomic():
                        movimiento.fecha_devolucion = fecha_devolucion
                        movimiento.agente_recibe = request.user
                        movimiento.autorizado_devolucion = autorizado
                        movimiento.puesto_recibe = puesto_operacion
                        movimiento.save()
                        llave.estado = 'Disponible'
                        llave.save(update_fields=['estado'])
                        ReporteLlave.objects.filter(
                            llave=llave,
                            fecha_cierre__isnull=True,
                        ).update(
                            fecha_cierre=fecha_devolucion,
                            cerrado_por=request.user,
                            motivo_cierre='Llave devuelta',
                        )
                    return JsonResponse({'status': 'success', 'es_maestranza': (autorizado.tipo == 'MAESTRANZA'), 'autorizado_nombre': autorizado.nombre_completo, 'mensaje': 'Devolución confirmada'})
                return JsonResponse({'status': 'error', 'mensaje': 'No hay retiro previo activo'})

            # NUEVO: Bloqueo estricto por oficina (Soluciona el bug de retiro)
            if autorizado.tipo != 'MAESTRANZA':
                if autorizado.oficina_id != llave.oficina_id:
                    return JsonResponse({
                        'status': 'error',
                        'mensaje': f'{autorizado.nombre_completo} pertenece a otra oficina y no puede retirar esta llave.'
                    })

            RegistroMovimiento.objects.create(
                llave=llave,
                autorizado=autorizado,
                agente_entrega=request.user,
                puesto_entrega=puesto_operacion,
            )
            llave.estado = 'En Uso'
            llave.save()

            return JsonResponse({'status': 'success', 'es_maestranza': (autorizado.tipo == 'MAESTRANZA'), 'autorizado_id': autorizado.id, 'autorizado_nombre': autorizado.nombre_completo, 'mensaje': 'Retiro registrado'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'mensaje': str(e)})
    return JsonResponse({'status': 'error'}, status=405)


# ==========================================
# 5. VISTAS DE HISTORIAL Y REPORTES (PDF)
# ==========================================

@login_required(login_url='login')
def historial(request):
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina__edificio', 'autorizado', 'agente_entrega', 'agente_recibe',
        'autorizado_devolucion',
    ).order_by('-fecha_retiro')
    puesto = None if request.user.es_admin else puesto_de_sesion(request)

    if not modulo_habilitado(request.user, puesto, 'modulo_llaves'):
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(request, 'El módulo de llaves no está habilitado para este puesto.')
        return redirect('dashboard')

    if not (
        request.user.es_admin
        or (request.user.es_jefatura_operativa and puesto is None)
    ):
        if puesto is None:
            return redirect('seleccionar_puesto')
        movimientos = movimientos.filter(llave__oficina__edificio=puesto.edificio)
    # 1. Captura de filtros de Fecha
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: 
        movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: 
        movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))

    # 2. Captura de nuevos filtros por Texto
    oficina = request.GET.get('oficina', '').strip()
    edificio = request.GET.get('edificio', '').strip()
    retiro = request.GET.get('retiro', '').strip()
    devolucion = request.GET.get('devolucion', '').strip()
    entrega = request.GET.get('agente_entrega', '').strip()
    recibe = request.GET.get('agente_recibe', '').strip()

    # 3. Aplicación de filtros dinámicos parciales e insensibles a mayúsculas
    if oficina:
        movimientos = movimientos.filter(
            llave__oficina__nombre__icontains=oficina
        )
    if edificio:
        movimientos = movimientos.filter(
            llave__oficina__edificio__nombre__icontains=edificio
        )
    
    if retiro:
        movimientos = movimientos.filter(
            Q(autorizado__nombre_completo__icontains=retiro)
            | Q(autorizado__legajo__icontains=retiro)
        )
        
    if devolucion:
        movimientos = movimientos.filter(
            Q(autorizado_devolucion__nombre_completo__icontains=devolucion)
            | Q(autorizado_devolucion__legajo__icontains=devolucion)
        )
        
    if entrega:
        # Filtra si coincide el nombre O el apellido del guardia que entregó
        movimientos = movimientos.filter(
            Q(agente_entrega__first_name__icontains=entrega) | 
            Q(agente_entrega__last_name__icontains=entrega)
        )
        
    if recibe:
        # Filtra si coincide el nombre O el apellido del guardia que recibió
        movimientos = movimientos.filter(
            Q(agente_recibe__first_name__icontains=recibe) | 
            Q(agente_recibe__last_name__icontains=recibe)
        )

    # 4. Empaquetamos todo en el contexto para rellenar los inputs y no perder lo escrito
    contexto = {
        'movimientos': movimientos[:200],  # Limitamos a los últimos 200 por rendimiento
        'fecha_inicio': inicio or '',
        'fecha_fin': fin or '',
        'oficina': oficina,
        'edificio': edificio,
        'retiro': retiro,
        'devolucion': devolucion,
        'agente_entrega': entrega,
        'agente_recibe': recibe,
        'bicicletero_habilitado': modulo_habilitado(
            request.user, puesto, 'modulo_bicicletero'
        ),
        'control_automotor_habilitado': tiene_acceso_control_automotor(
            request.user, puesto
        ),
        'llaves_habilitado': True,
    }
    return render(request, 'puesto/historial.html', contexto)

@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_pdf(request):
    # 1. Base de la consulta optimizada
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina__edificio', 'autorizado', 'agente_entrega', 'agente_recibe',
        'autorizado_devolucion',
    ).order_by('-fecha_retiro')

    # 2. Captura de filtros de Fecha
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
        
    # 3. Captura de filtros de Texto
    oficina = request.GET.get('oficina', '').strip()
    edificio = request.GET.get('edificio', '').strip()
    retiro = request.GET.get('retiro', '').strip()
    devolucion = request.GET.get('devolucion', '').strip()
    entrega = request.GET.get('agente_entrega', '').strip()
    recibe = request.GET.get('agente_recibe', '').strip()

    # 4. Aplicación de los mismos filtros acumulativos
    if oficina:
        movimientos = movimientos.filter(
            llave__oficina__nombre__icontains=oficina
        )
    if edificio:
        movimientos = movimientos.filter(
            llave__oficina__edificio__nombre__icontains=edificio
        )
    if retiro:
        movimientos = movimientos.filter(
            Q(autorizado__nombre_completo__icontains=retiro)
            | Q(autorizado__legajo__icontains=retiro)
        )
    if devolucion:
        movimientos = movimientos.filter(
            Q(autorizado_devolucion__nombre_completo__icontains=devolucion)
            | Q(autorizado_devolucion__legajo__icontains=devolucion)
        )
    if entrega:
        movimientos = movimientos.filter(
            Q(agente_entrega__first_name__icontains=entrega) | Q(agente_entrega__last_name__icontains=entrega)
        )
    if recibe:
        movimientos = movimientos.filter(
            Q(agente_recibe__first_name__icontains=recibe) | Q(agente_recibe__last_name__icontains=recibe)
        )

    # 5. Renderizado y descarga del documento
    template = get_template('puesto/reporte_pdf.html')
    html = template.render({'movimientos': movimientos})
    
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="historial_llaves.pdf"'
    
    pisa_status = pisa.CreatePDF(html, dest=response, link_callback=link_callback)
    return response if not pisa_status.err else HttpResponse('Error al generar PDF')

@user_passes_test(es_administrador, login_url='/')
def configuracion_sistema(request):
    form_edificio = EdificioForm()
    form_oficina = OficinaForm()
    form_puesto = PuestoForm()
    form_llave = LlaveForm()
    form_autorizado = AutorizadoForm() # NUEVO
    form_auto = AutoAutomotorForm()

    if request.method == 'POST':
        if 'crear_edificio' in request.POST:
            form_edificio = EdificioForm(request.POST)
            if form_edificio.is_valid():
                form_edificio.save()
                messages.success(request, 'Edificio creado correctamente.')
                return redirect('configuracion_sistema')
        elif 'crear_oficina' in request.POST:
            form_oficina = OficinaForm(request.POST)
            if form_oficina.is_valid():
                form_oficina.save()
                messages.success(request, 'Oficina creada correctamente.')
                return redirect('configuracion_sistema')
        elif 'crear_puesto' in request.POST:
            form_puesto = PuestoForm(request.POST)
            if form_puesto.is_valid():
                form_puesto.save()
                messages.success(request, 'Puesto creado correctamente.')
                return redirect('configuracion_sistema')
        elif 'crear_llave' in request.POST:
            form_llave = LlaveForm(request.POST)
            if form_llave.is_valid():
                form_llave.save()
                messages.success(request, 'Llave registrada correctamente.')
                return redirect('configuracion_sistema')
        elif 'crear_autorizado' in request.POST: # NUEVO
            form_autorizado = AutorizadoForm(request.POST)
            if form_autorizado.is_valid():
                form_autorizado.save()
                messages.success(request, 'Autorizado registrado correctamente.')
                return redirect('configuracion_sistema')
        elif 'crear_auto' in request.POST:
            form_auto = AutoAutomotorForm(request.POST)
            if form_auto.is_valid():
                with transaction.atomic():
                    ultimo_numero = Auto.objects.aggregate(
                        maximo=Max('numero')
                    )['maximo'] or 0
                    auto = form_auto.save(commit=False)
                    auto.numero = ultimo_numero + 1
                    auto.activo = True
                    auto.save()
                messages.success(
                    request, f'{auto.nombre_visible} agregado correctamente.'
                )
                return redirect('configuracion_sistema')
        elif 'eliminar_auto' in request.POST:
            auto = get_object_or_404(
                Auto, pk=request.POST.get('eliminar_auto'), activo=True
            )
            eliminado, mensaje = eliminar_auto_o_archivar(auto)
            if eliminado:
                messages.success(request, mensaje)
            else:
                messages.error(request, mensaje)
            return redirect('configuracion_sistema')
        elif 'restaurar_auto' in request.POST:
            auto = get_object_or_404(
                Auto, pk=request.POST.get('restaurar_auto'), activo=False
            )
            auto.activo = True
            auto.save(update_fields=['activo'])
            messages.success(request, f'{auto.nombre_visible} restaurado correctamente.')
            return redirect('configuracion_sistema')

    oficinas_con_personal = Oficina.objects.prefetch_related(
        Prefetch(
            'autorizados',
            queryset=Autorizado.objects.filter(activo=True).order_by(
                'nombre_completo'
            ),
            to_attr='personal_activo',
        )
    ).order_by('nombre')
    contexto = {
        'form_edificio': form_edificio,
        'form_oficina': form_oficina,
        'form_puesto': form_puesto,
        'form_llave': form_llave,
        'form_autorizado': form_autorizado,
        'oficinas': Oficina.objects.all().select_related('edificio'),
        'llaves': Llave.objects.all().select_related('oficina'),
        'autorizados': Autorizado.objects.filter(activo=True).order_by('nombre_completo'),
        'conductores': Autorizado.objects.filter(
            activo=True, es_chofer=True
        ).select_related('oficina').order_by('nombre_completo'),
        'edificios': Edificio.objects.prefetch_related(
            'puestoseguridad_set',
            Prefetch('oficina_set', queryset=oficinas_con_personal),
        ).order_by('nombre'),
        'puestos': PuestoSeguridad.objects.select_related('edificio').all().order_by('nombre'),
        'maestranzas': Autorizado.objects.filter(tipo='MAESTRANZA', activo=True).order_by('nombre_completo'),
        'autos': Auto.objects.filter(activo=True).order_by('numero'),
        'autos_archivados': Auto.objects.filter(activo=False).order_by('numero'),
        'form_auto': form_auto,
    }
    return render(request, 'puesto/configuracion.html', contexto)

@user_passes_test(es_administrador, login_url='/')
def editar_autorizado(request, id):
    registro = get_object_or_404(Autorizado, id=id)
    if request.method == 'POST':
        form = AutorizadoForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            return redirect('configuracion_sistema')
    else:
        form = AutorizadoForm(instance=registro)
    
    return render(request, 'puesto/editar_generico.html', {
        'form': form, 
        'titulo': 'Editar Autorizado', 
        'url_volver': 'configuracion_sistema'
    })

@user_passes_test(es_administrador, login_url='/')
def editar_oficina(request, id):
    registro = get_object_or_404(Oficina, id=id)
    if request.method == 'POST':
        form = OficinaForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            return redirect('configuracion_sistema')
    else:
        form = OficinaForm(instance=registro)

    return render(request, 'puesto/editar_generico.html', {
        'form': form,
        'titulo': 'Editar Oficina',
        'url_volver': 'configuracion_sistema'
    })

@user_passes_test(es_administrador, login_url='/')
def editar_edificio(request, id):
    registro = get_object_or_404(Edificio, id=id)
    if request.method == 'POST':
        form = EdificioForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            return redirect('configuracion_sistema')
    else:
        form = EdificioForm(instance=registro)

    return render(request, 'puesto/editar_generico.html', {
        'form': form,
        'titulo': 'Editar Edificio',
        'url_volver': 'configuracion_sistema'
    })

@user_passes_test(es_administrador, login_url='/')
def editar_puesto(request, id):
    registro = get_object_or_404(PuestoSeguridad, id=id)
    if request.method == 'POST':
        form = PuestoForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            return redirect('configuracion_sistema')
    else:
        form = PuestoForm(instance=registro)

    return render(request, 'puesto/editar_generico.html', {
        'form': form,
        'titulo': 'Editar Puesto',
        'url_volver': 'configuracion_sistema'
    })

@user_passes_test(es_administrador, login_url='/')
def editar_llave(request, id):
    registro = get_object_or_404(Llave, id=id)
    if request.method == 'POST':
        form = LlaveForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            return redirect('configuracion_sistema')
    else:
        form = LlaveForm(instance=registro)
        
    return render(request, 'puesto/editar_generico.html', {
        'form': form, 
        'titulo': 'Editar Llave NFC', 
        'url_volver': 'configuracion_sistema'
    })

@user_passes_test(es_administrador, login_url='/')
def editar_auto_configuracion(request, id):
    auto = get_object_or_404(Auto, id=id, activo=True)
    if request.method == 'POST':
        form = AutoAutomotorForm(request.POST, instance=auto)
        if form.is_valid():
            form.save()
            messages.success(request, 'Auto actualizado correctamente.')
            return redirect('configuracion_sistema')
    else:
        form = AutoAutomotorForm(instance=auto)

    return render(request, 'puesto/editar_generico.html', {
        'form': form,
        'titulo': 'Editar Auto',
        'url_volver': 'configuracion_sistema',
    })

@user_passes_test(es_administrador, login_url='/')
def eliminar_autorizado(request, id):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    autorizado = get_object_or_404(Autorizado, id=id)
    chofer = Chofer.objects.filter(autorizado=autorizado).first()
    if chofer and RegistroAutomotor.objects.filter(
        Q(chofer_salida=chofer) | Q(chofer_devolucion=chofer),
        fecha_devolucion__isnull=True,
    ).exists():
        messages.error(
            request,
            'No se puede eliminar a un chofer mientras tenga un auto en uso.',
        )
        return redirect('configuracion_sistema')
    tiene_historial = RegistroMovimiento.objects.filter(
        Q(autorizado=autorizado) | Q(autorizado_devolucion=autorizado)
    ).exists() or (
        chofer is not None
        and RegistroAutomotor.objects.filter(
            Q(chofer_salida=chofer) | Q(chofer_devolucion=chofer)
        ).exists()
    )
    if tiene_historial:
        autorizado.activo = False
        autorizado.save(update_fields=['activo'])
        if chofer:
            chofer.activo = False
            chofer.save(update_fields=['activo'])
        messages.success(
            request,
            'El personal se archivó para conservar sus movimientos históricos.',
        )
        return redirect('configuracion_sistema')
    if chofer:
        chofer.activo = False
        chofer.save(update_fields=['activo'])
    autorizado.delete()
    messages.success(request, 'Personal eliminado correctamente.')
    return redirect('configuracion_sistema')

@user_passes_test(es_administrador, login_url='/')
def eliminar_puesto(request, id):
    get_object_or_404(PuestoSeguridad, id=id).delete()
    messages.success(request, 'Puesto eliminado correctamente.')
    return redirect('configuracion_sistema')

@user_passes_test(es_administrador, login_url='/')
def eliminar_llave(request, id):
    llave = get_object_or_404(Llave, id=id)
    try:
        llave.delete()
    except ProtectedError:
        messages.error(
            request,
            'No se puede eliminar una llave con reportes asociados.',
        )
        return redirect('configuracion_sistema')
    messages.success(request, 'Llave eliminada correctamente.')
    return redirect('configuracion_sistema')

@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_csv(request):
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina__edificio', 'autorizado', 'agente_entrega',
        'agente_recibe', 'autorizado_devolucion',
    ).order_by('-fecha_retiro')

    # Replicar filtros
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
    
    oficina = request.GET.get('oficina', '').strip()
    edificio = request.GET.get('edificio', '').strip()
    if oficina:
        movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)
    if edificio:
        movimientos = movimientos.filter(
            llave__oficina__edificio__nombre__icontains=edificio
        )
    # (Podés sumar el resto de los filtros de texto aquí si querés que Excel también los respete)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="historial_llaves.csv"'
    
    # Esto asegura que Excel lea las tildes y las "ñ" correctamente (Formato UTF-8 con BOM)
    response.write(u'\ufeff'.encode('utf8')) 
    
    writer = csv.writer(response, delimiter=';') # Separador por punto y coma
    writer.writerow([
        'Fecha y hora de retiro', 'Código de llave', 'Oficina', 'Edificio',
        'Retiró (Maestranza indicada)', 'Legajo de quien retiró',
        'Agente que entregó', 'Fecha y hora de devolución', 'Devuelta por',
        'Legajo de quien devolvió', 'Agente que recibió',
    ])

    for mov in movimientos:
        writer.writerow(fila_historial_llaves(mov))

    return response

@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_excel(request):
    # 1. Consulta base y filtros (Igual que antes)
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina__edificio', 'autorizado', 'agente_entrega',
        'agente_recibe', 'autorizado_devolucion',
    ).order_by('-fecha_retiro')

    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
    
    oficina = request.GET.get('oficina', '').strip()
    edificio = request.GET.get('edificio', '').strip()
    if oficina:
        movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)
    if edificio:
        movimientos = movimientos.filter(
            llave__oficina__edificio__nombre__icontains=edificio
        )

    # 2. Configuración del archivo Excel (.xlsx)
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="auditoria_llaves.xlsx"'

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Historial de Llaves"

    # 3. Definir estilos visuales
    fuente_cabecera = Font(name='Calibri', bold=True, color="FFFFFF")
    fondo_cabecera = PatternFill(start_color="3B82F6", end_color="3B82F6", fill_type="solid") # Azul moderno
    alineacion_centro = Alignment(horizontal="center", vertical="center")
    alineacion_izq = Alignment(horizontal="left", vertical="center")

    # 4. Escribir y estilizar la fila de cabecera
    cabeceras = [
        'Fecha y hora de retiro', 'Código de llave', 'Oficina', 'Edificio',
        'Retiró (Maestranza indicada)', 'Legajo de quien retiró',
        'Agente que entregó', 'Fecha y hora de devolución', 'Devuelta por',
        'Legajo de quien devolvió', 'Agente que recibió',
    ]
    ws.append(cabeceras)

    for celda in ws[1]:
        celda.font = fuente_cabecera
        celda.fill = fondo_cabecera
        celda.alignment = alineacion_centro

    # 5. Escribir los datos fila por fila
    for mov in movimientos:
        ws.append(fila_historial_llaves(mov))
    ws.auto_filter.ref = ws.dimensions

    # 6. Auto-ajustar el ancho de las columnas para que todo se lea bien
    for columna in ws.columns:
        longitud_maxima = 0
        letra_columna = columna[0].column_letter
        for celda in columna:
            try:
                if len(str(celda.value)) > longitud_maxima:
                    longitud_maxima = len(str(celda.value))
            except:
                pass
        ajuste = (longitud_maxima + 4) # Le damos un poquito de margen
        ws.column_dimensions[letra_columna].width = ajuste

    wb.save(response)
    return response