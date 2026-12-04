# ==========================================
# 1. IMPORTACIONES
# ==========================================

import csv
import json
from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from xhtml2pdf import pisa

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.staticfiles import finders
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Exists, Max, OuterRef, Prefetch, Q
from django.db.models.deletion import ProtectedError
from django.http import (
    HttpResponse,
    HttpResponseForbidden,
    HttpResponseNotAllowed,
    HttpResponseServerError,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import get_template
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    ActaHallazgoForm,
    AbrirFajaForm,
    AutoAutomotorForm,
    AutorizadoForm,
    ColocarFajaForm,
    DevolucionAutomotorForm,
    EdificioForm,
    EntregaBicicleteroForm,
    EntregaObjetoHallazgoForm,
    LlaveForm,
    OficinaForm,
    PuestoForm,
    RegistroUsuarioForm,
    RegistroVisitaForm,
    SalidaAutomotorForm,
)
from .pisos import clave_orden_piso, etiqueta_piso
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
    RevisionReporteLlave,
    Usuario,
    desplazar_fecha_meses,
)


# ==========================================
# 2. FUNCIONES AUXILIARES DE PERMISOS Y SESIÓN
# ==========================================

def es_administrador(user):
    """Verifica si el usuario inició sesión y pertenece a División Administrativa."""
    return user.is_authenticated and user.es_admin


def puede_descargar_historial(usuario):
    """Habilita descargas PDF/Excel solo para Admin, Subdirección y Jefes de Departamento."""
    return usuario.is_authenticated and usuario.puede_descargar_historial


def modulo_habilitado(usuario, puesto, nombre_modulo):
    """
    Determina si un usuario puede VER un módulo ('modulo_llaves', 'modulo_bicicletero' o 'modulo_automotor'):
    - Admin: siempre puede ver todos los módulos en modo lectura.
    - Con puesto seleccionado en sesión: depende de si ese puesto tiene activado el módulo.
    - Jefatura sin puesto seleccionado (vista global): puede verlo si al menos un puesto lo tiene activo.
    """
    if usuario.es_admin:
        return True
    if puesto is not None:
        return getattr(puesto, nombre_modulo)
    if usuario.es_jefatura_operativa:
        return PuestoSeguridad.objects.filter(**{nombre_modulo: True}).exists()
    return False


def tiene_acceso_control_automotor(usuario, puesto=None):
    """Atajo semántico para consultar si el usuario puede ver Control Automotor."""
    return modulo_habilitado(usuario, puesto, 'modulo_automotor')


def puede_operar_modulo(usuario, puesto, nombre_modulo):
    """
    Determina si el usuario puede OPERAR (registrar salidas/entregas/devoluciones):
    - El personal administrativo nunca opera (solo consulta).
    - Agentes y jefaturas necesitan tener un puesto activo en sesión con ese módulo habilitado.
    """
    return (
        not usuario.es_admin
        and puesto is not None
        and getattr(puesto, nombre_modulo)
    )


def puesto_de_sesion(request):
    """Recupera el objeto PuestoSeguridad guardado en la sesión actual del navegador."""
    puesto_id = request.session.get('puesto_id')
    if not puesto_id:
        return None
    try:
        return PuestoSeguridad.objects.select_related('edificio').filter(pk=int(puesto_id)).first()
    except (TypeError, ValueError):
        return None


def nombre_puesto_actual(usuario, puesto):
    """Genera el texto descriptivo que se muestra en el encabezado de cada pantalla."""
    if puesto:
        return f'{puesto.nombre} - {puesto.edificio.nombre}'
    if usuario.es_admin:
        return 'Vista Global (Admin)'
    if usuario.nivel_jerarquico == 'SUBDIRECTOR':
        return 'Vista Global (Subdirección)'
    return f'Vista Global ({usuario.get_nivel_jerarquico_display()})'


def edificios_ids_de_puesto(puesto):
    """Devuelve el conjunto de IDs de edificios (principal + adicionales) de un puesto."""
    if not puesto:
        return set()
    ids = {puesto.edificio_id}
    ids.update(puesto.edificios_adicionales.values_list('id', flat=True))
    return ids


def agrupar_llaves_por_piso(llaves_qs):
    """Agrupa un iterable de llaves (con oficina precargada) por piso ordenadamente."""
    por_piso = {}
    for llave in llaves_qs:
        piso_limpio = (llave.oficina.piso or '').strip()
        clave = piso_limpio.casefold() if piso_limpio else 'zzz_sin_piso'
        if clave not in por_piso:
            por_piso[clave] = {
                'titulo': etiqueta_piso(piso_limpio),
                'piso': piso_limpio,
                'llaves': [],
            }
        por_piso[clave]['llaves'].append(llave)
    return sorted(
        por_piso.values(),
        key=lambda grupo: clave_orden_piso(grupo['piso']),
    )


# ==========================================
# 3. FUNCIONES AUXILIARES DE FORMATO, FILTROS Y EXPORTACIÓN
# ==========================================

def eliminar_auto_o_archivar(auto):
    """
    Intenta borrar un vehículo:
    1. Si está en la calle (salida sin devolución), impide borrarlo.
    2. Si ya tuvo viajes históricos, lo archiva (activo=False) para no perder auditoría.
    3. Si nunca se usó, lo elimina físicamente de la base de datos.
    """
    if RegistroAutomotor.objects.filter(auto=auto, fecha_devolucion__isnull=True).exists():
        return False, 'No se puede eliminar un auto que todavía tiene una salida activa.'
    if RegistroAutomotor.objects.filter(auto=auto).exists():
        auto.activo = False
        auto.save(update_fields=['activo'])
        return True, f'{auto.nombre_visible} fue archivado para conservar su historial.'
    auto.delete()
    return True, 'Auto eliminado correctamente.'


def nombre_y_legajo_autorizado(autorizado):
    """Devuelve tupla (nombre formateado, legajo) aclarando si la persona es de Maestranza."""
    if not autorizado:
        return '—', '—'
    nombre = autorizado.nombre_completo
    if autorizado.tipo == 'MAESTRANZA':
        nombre = f'{nombre} (Maestranza)'
    return nombre, autorizado.legajo or 'No registrado'


def etiqueta_personal_sector(es_personal, sector):
    """Formatea la columna 'Personal / sector' para reportes del bicicletero."""
    if es_personal is True:
        return f'Sí — {sector}' if sector else 'Sí'
    if es_personal is False:
        return 'No'
    return '—'


def fila_historial_llaves(movimiento):
    """Convierte un objeto RegistroMovimiento en una lista plana lista para exportar a Excel o CSV."""
    nombre_retiro, legajo_retiro = nombre_y_legajo_autorizado(movimiento.autorizado)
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
    """Permite a xhtml2pdf resolver rutas de archivos estáticos (como reporte.css) en el disco."""
    if uri.startswith(settings.STATIC_URL):
        relative_path = uri.replace(settings.STATIC_URL, '')
        match = finders.find(relative_path)
        if match:
            return match
    return uri


def filtrar_movimientos_llaves(request):
    """
    Centraliza la consulta y los 8 filtros de búsqueda del historial de llaves.
    Se reutiliza tanto en la pantalla de historial como en las exportaciones PDF, Excel y CSV.
    """
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina__edificio',
        'autorizado',
        'agente_entrega',
        'agente_recibe',
        'autorizado_devolucion',
    ).order_by('-fecha_retiro')

    inicio = request.GET.get('fecha_inicio', '')
    fin = request.GET.get('fecha_fin', '')
    oficina = request.GET.get('oficina', '').strip()
    edificio = request.GET.get('edificio', '').strip()
    retiro = request.GET.get('retiro', '').strip()
    devolucion = request.GET.get('devolucion', '').strip()
    entrega = request.GET.get('agente_entrega', '').strip()
    recibe = request.GET.get('agente_recibe', '').strip()

    fecha_inicio = parse_date(inicio) if inicio else None
    fecha_fin = parse_date(fin) if fin else None
    if fecha_inicio:
        movimientos = movimientos.filter(fecha_retiro__date__gte=fecha_inicio)
    if fecha_fin:
        movimientos = movimientos.filter(fecha_retiro__date__lte=fecha_fin)
    if oficina:
        movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)
    if edificio:
        movimientos = movimientos.filter(llave__oficina__edificio__nombre__icontains=edificio)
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
            Q(agente_entrega__first_name__icontains=entrega)
            | Q(agente_entrega__last_name__icontains=entrega)
        )
    if recibe:
        movimientos = movimientos.filter(
            Q(agente_recibe__first_name__icontains=recibe)
            | Q(agente_recibe__last_name__icontains=recibe)
        )

    return movimientos, {
        'fecha_inicio': inicio,
        'fecha_fin': fin,
        'oficina': oficina,
        'edificio': edificio,
        'retiro': retiro,
        'devolucion': devolucion,
        'agente_entrega': entrega,
        'agente_recibe': recibe,
    }


def filtrar_registros_bicicletero(request):
    """Aplica filtros de fecha, espacio, usuario y agentes al historial de devoluciones del bicicletero."""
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
        registros = registros.filter(
            Q(nombre_entrega__icontains=usuario)
            | Q(apellido_entrega__icontains=usuario)
            | Q(dni_entrega__icontains=usuario)
        )
    if agente_entrega:
        registros = registros.filter(
            Q(agente_entrega__first_name__icontains=agente_entrega)
            | Q(agente_entrega__last_name__icontains=agente_entrega)
        )
    if agente_recibe:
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
    """Aplica filtros de fecha, número de auto, chofer, destino y agentes al historial automotor."""
    registros = RegistroAutomotor.objects.select_related(
        'auto',
        'chofer_salida__autorizado',
        'chofer_devolucion__autorizado',
        'agente_entrega',
        'agente_recibe',
        'puesto_entrega',
        'puesto_recibe',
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
        registros = registros.filter(
            Q(chofer_salida__nombre_completo__icontains=chofer)
            | Q(chofer_devolucion__nombre_completo__icontains=chofer)
        )
    if destino:
        registros = registros.filter(destino__icontains=destino)
    if agente_entrega:
        registros = registros.filter(
            Q(agente_entrega__first_name__icontains=agente_entrega)
            | Q(agente_entrega__last_name__icontains=agente_entrega)
        )
    if agente_recibe:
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
    """Renderiza una plantilla HTML y la transforma en un archivo PDF descargable."""
    html = get_template(template_name).render(context)
    pdf_buffer = BytesIO()
    status = pisa.CreatePDF(html, dest=pdf_buffer, link_callback=link_callback)
    if status.err:
        return HttpResponse('Error al generar el PDF.', status=500)

    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def generar_reporte_excel(filename, sheet_title, headers, rows):
    """Construye un archivo Excel (.xlsx) estilizado con cabecera fija, autofiltro y ancho automático."""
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
    """Intenta parsear el cuerpo JSON de una petición fetch y devuelve un error 400 claro si falla."""
    if not request.body:
        return None, JsonResponse({'status': 'error', 'mensaje': 'Cuerpo vacío'}, status=400)

    try:
        return json.loads(request.body), None
    except json.JSONDecodeError:
        return None, JsonResponse({'status': 'error', 'mensaje': 'Formato JSON inválido'}, status=400)


# ==========================================
# 4. VISTAS DE GESTIÓN DE USUARIOS Y PERSONAL (ADMIN)
# ==========================================

def construir_organigrama():
    """Agrupa usuarios activos por departamento y turno para dibujarlos en árbol."""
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
        turnos = []
        turnos_permitidos = Usuario.DEPARTAMENTO_TURNOS.get(codigo, ())
        for codigo_turno, nombre_turno in Usuario.TURNO_CHOICES:
            if codigo_turno not in turnos_permitidos:
                continue
            turnos.append({
                'codigo': codigo_turno,
                'nombre': nombre_turno,
                'jefaturas': [
                    persona for persona in personal
                    if persona.nivel_jerarquico == 'JEFE_DIVISION'
                    and persona.departamento == codigo
                    and persona.turno == codigo_turno
                ],
                'agentes': [
                    persona for persona in personal
                    if persona.nivel_jerarquico == 'AGENTE'
                    and persona.departamento == codigo
                    and persona.turno == codigo_turno
                ],
            })
        departamentos.append({
            'nombre': nombre,
            'jefaturas': [
                persona for persona in personal
                if persona.nivel_jerarquico == 'JEFE_DEPARTAMENTO'
                and persona.departamento == codigo
            ],
            'turnos': turnos,
        })

    sin_dependencia = [
        persona for persona in personal
        if (
            persona.nivel_jerarquico == 'JEFE_DEPARTAMENTO'
            and not persona.departamento
        ) or (
            persona.nivel_jerarquico in ['JEFE_DIVISION', 'AGENTE']
            and (
                persona.turno
                not in Usuario.DEPARTAMENTO_TURNOS.get(persona.departamento, ())
            )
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
    """Muestra el organigrama institucional y procesa el alta de nuevo personal de seguridad o admin."""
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
    """Permite modificar los datos, turno o cargo de un usuario existente."""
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
    """Desactiva la cuenta de un usuario (is_active=False) para impedir su ingreso sin borrar su historial."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'mensaje': 'Método no permitido'}, status=405)

    usuario = get_object_or_404(Usuario, id=user_id)
    usuario.is_active = False
    usuario.save(update_fields=['is_active'])
    messages.success(request, 'Usuario archivado correctamente.')
    return redirect('registrar_usuario')


@user_passes_test(es_administrador, login_url='/')
def gestion_autorizados(request):
    """Ruta de compatibilidad para alta de autorizados; redirige al panel de Configuración."""
    if request.method == 'POST':
        form = AutorizadoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Autorizado registrado correctamente.')
            return redirect('configuracion_sistema')
    return redirect('configuracion_sistema')


@user_passes_test(es_administrador, login_url='/')
def archivar_autorizado(request, autorizado_id):
    """Desactiva un personal autorizado (y su perfil de chofer si lo tuviera) conservando sus registros."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'mensaje': 'Método no permitido'}, status=405)

    autorizado = get_object_or_404(Autorizado, id=autorizado_id)
    autorizado.activo = False
    autorizado.save(update_fields=['activo'])
    Chofer.objects.filter(autorizado=autorizado).update(activo=False)
    messages.success(request, 'Autorizado archivado correctamente.')
    return redirect('configuracion_sistema')


# ==========================================
# 5. VISTAS OPERATIVAS DEL PUESTO DE GUARDIA
# ==========================================

@login_required(login_url='login')
def seleccionar_puesto(request):
    """
    Permite al agente elegir en qué puesto físico está trabajando y lo guarda en sesión.
    Para jefaturas permite cambiar entre 'Vista global' (puesto_id vacío) y un puesto puntual.
    """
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
    """
    Pantalla principal (Tablero de Llaves):
    - Si el puesto actual no usa llaves pero sí Automotor o Bicicletero, redirige automáticamente.
    - Si el usuario es Admin o Jefatura sin puesto elegido, arma el tablero global agrupado por edificio y piso.
    - Si tiene puesto elegido, muestra las llaves activas de los edificios asignados al puesto, agrupadas por edificio y piso.
    """
    usuario = request.user
    puesto = None if usuario.es_admin else puesto_de_sesion(request)
    llaves_habilitado = modulo_habilitado(usuario, puesto, 'modulo_llaves')
    bicicletero_habilitado = modulo_habilitado(usuario, puesto, 'modulo_bicicletero')
    control_automotor_habilitado = tiene_acceso_control_automotor(usuario, puesto)
    actas_habilitado = modulo_habilitado(usuario, puesto, 'modulo_actas')
    visitas_habilitado = modulo_habilitado(usuario, puesto, 'modulo_visitas')
    fajas_habilitado = modulo_habilitado(usuario, puesto, 'modulo_fajas')

    if puesto is not None and not llaves_habilitado:
        if control_automotor_habilitado:
            return redirect('control_automotor')
        if bicicletero_habilitado:
            return redirect('bicicletero')
        if actas_habilitado:
            return redirect('actas_hallazgo')
        if visitas_habilitado:
            return redirect('control_visitas')
        if fajas_habilitado:
            return redirect('planilla_fajas')

    llaves_base = Llave.objects.filter(activo=True, oficina__activo=True)
    if usuario.es_admin or (usuario.es_jefatura_operativa and puesto is None):
        llaves = llaves_base if llaves_habilitado else Llave.objects.none()
    else:
        if puesto is None:
            return redirect('seleccionar_puesto')
        ids_edificios = edificios_ids_de_puesto(puesto)
        llaves = (
            llaves_base.filter(oficina__edificio_id__in=ids_edificios)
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
    if llaves_habilitado:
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

        if vista_global_tablero:
            puestos_con_llaves = PuestoSeguridad.objects.filter(
                modulo_llaves=True
            ).select_related('edificio').prefetch_related('edificios_adicionales').order_by(
                'edificio__nombre', 'nombre'
            )
            for puesto_con_llaves in puestos_con_llaves:
                grupo_para_edificio(puesto_con_llaves.edificio)['puestos'].append(
                    puesto_con_llaves
                )
                for edificio_extra in puesto_con_llaves.edificios_adicionales.all():
                    grupo_para_edificio(edificio_extra)['puestos'].append(
                        puesto_con_llaves
                    )
        else:
            edificios_del_puesto = Edificio.objects.filter(
                pk__in=edificios_ids_de_puesto(puesto)
            ).order_by('nombre')
            for edificio_puesto in edificios_del_puesto:
                grupo_para_edificio(edificio_puesto)

        llaves_tablero = list(
            llaves.select_related('oficina__edificio').order_by(
                'oficina__edificio__nombre', 'oficina__piso', 'oficina__nombre', 'codigo_nfc'
            )
        )
        for llave in llaves_tablero:
            grupo = grupo_para_edificio(llave.oficina.edificio)
            estado = 'disponibles' if llave.estado == 'Disponible' else 'en_uso'
            grupo[estado].append(llave)

        for grupo in grupos_por_edificio.values():
            grupo['disponibles_por_piso'] = agrupar_llaves_por_piso(grupo['disponibles'])
            grupo['en_uso_por_piso'] = agrupar_llaves_por_piso(grupo['en_uso'])

        tablero_por_edificio = sorted(
            grupos_por_edificio.values(),
            key=lambda grupo: grupo['edificio'].nombre.casefold(),
        )

    disponibles_lista = list(
        llaves.filter(estado='Disponible').select_related('oficina').order_by('oficina__piso', 'oficina__nombre')
    )
    en_uso_lista = list(
        llaves.filter(estado='En Uso').select_related('oficina').order_by('oficina__piso', 'oficina__nombre')
    )

    contexto = {
        'disponibles': disponibles_lista,
        'en_uso': en_uso_lista,
        'disponibles_por_piso': agrupar_llaves_por_piso(disponibles_lista),
        'en_uso_por_piso': agrupar_llaves_por_piso(en_uso_lista),
        'vista_global_tablero': vista_global_tablero,
        'tablero_por_edificio': tablero_por_edificio,
        'puesto_actual': nombre_puesto_actual(usuario, puesto),
        'operaciones_habilitadas': puede_operar_modulo(usuario, puesto, 'modulo_llaves'),
        'llaves_habilitado': llaves_habilitado,
        'solo_lectura_global': (
            (usuario.es_admin or usuario.es_jefatura_operativa) and puesto is None
        ),
        'bicicletero_habilitado': bicicletero_habilitado,
        'control_automotor_habilitado': control_automotor_habilitado,
        'actas_habilitado': actas_habilitado,
        'visitas_habilitado': visitas_habilitado,
        'fajas_habilitado': fajas_habilitado,
    }
    return render(request, 'puesto/dashboard.html', contexto)


@login_required(login_url='login')
def reportar_llave(request, llave_id):
    """Permite a un guardia generar una alerta/reporte sobre una llave que figura 'En Uso'."""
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
        activo=True,
        estado='En Uso',
        oficina__edificio_id__in=edificios_ids_de_puesto(puesto),
    )
    motivo = request.POST.get('motivo', '').strip()
    if not motivo:
        messages.error(request, 'Escriba el motivo del reporte.')
        return redirect('dashboard')

    nombre_reportante = request.user.get_full_name().strip() or request.user.dni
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
    """Bandeja exclusiva de jefaturas para agregar comentarios de seguimiento o cerrar reportes abiertos."""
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
            reporte.save(update_fields=['fecha_cierre', 'cerrado_por', 'motivo_cierre'])
            messages.success(request, 'El incidente se cerró y quedó en el historial.')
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
        revisor_nombre = request.user.get_full_name().strip() or request.user.dni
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
        'reportes': Paginator(reportes, 50).get_page(request.GET.get('page')),
        'puesto_actual': nombre_puesto_actual(request.user, puesto_de_sesion(request)),
    })


@login_required(login_url='login')
def historial_reportes_llaves(request):
    """Muestra todos los reportes de llaves que ya fueron cerrados (manualmente o por devolución)."""
    if not request.user.es_jefatura_operativa:
        return HttpResponseForbidden(
            'Solo la subdirección y las jefaturas pueden consultar el historial de reportes.'
        )

    reportes = ReporteLlave.objects.filter(
        fecha_cierre__isnull=False
    ).select_related(
        'llave__oficina__edificio', 'reportante', 'cerrado_por'
    ).prefetch_related('revisiones').order_by('-fecha_cierre', '-fecha_reporte')
    return render(request, 'puesto/historial_reportes_llaves.html', {
        'reportes': Paginator(reportes, 50).get_page(request.GET.get('page')),
        'puesto_actual': nombre_puesto_actual(request.user, puesto_de_sesion(request)),
    })


ACTAS_HALLAZGO_POR_PAGINA = 10


def actas_hallazgo_queryset(usuario):
    actas = ActaHallazgo.objects.select_related(
        'agente',
        'entregado_administracion_por',
        'resguardado_por',
        'entregado_por',
    )
    if not usuario.es_admin and not usuario.es_jefatura_operativa:
        actas = actas.filter(agente=usuario)
    return actas


def listar_actas_hallazgo(usuario, termino, pagina, incluir_historial=False):
    actas = actas_hallazgo_queryset(usuario)
    if incluir_historial and not termino:
        pass
    elif termino:
        if not incluir_historial:
            fecha_limite = desplazar_fecha_meses(timezone.localdate(), -2)
            vigentes = (
                Q(estado=ActaHallazgo.ESTADO_ENTREGADO_ADMIN)
                | Q(
                    estado=ActaHallazgo.ESTADO_RESGUARDADO,
                    fecha_resguardo__date__gt=fecha_limite,
                )
            )
        coincidencias = (
            Q(descripcion__icontains=termino)
            | Q(lugar__icontains=termino)
        )
        if incluir_historial:
            actas = actas.filter(coincidencias)
        else:
            actas = actas.filter(vigentes, coincidencias)
    elif usuario.es_jefatura_operativa:
        actas = actas.filter(estado=ActaHallazgo.ESTADO_PENDIENTE)
    elif usuario.es_admin:
        actas = actas.filter(
            estado=ActaHallazgo.ESTADO_ENTREGADO_ADMIN
        )
    else:
        actas = actas.none()
    return Paginator(
        actas, ACTAS_HALLAZGO_POR_PAGINA
    ).get_page(pagina)


def fajas_violadas_para_usuario(usuario, puesto):
    if not modulo_habilitado(usuario, puesto, 'modulo_fajas'):
        return RegistroFaja.objects.none()

    fajas = RegistroFaja.objects.filter(
        estado=RegistroFaja.ESTADO_VIOLADA
    ).select_related(
        'puesto_colocacion',
        'agente_colocacion',
        'agente_apertura',
    ).prefetch_related('reemplazos')
    if puesto is not None:
        fajas = fajas.filter(puesto_colocacion=puesto)
    return fajas


@login_required(login_url='login')
def actas_hallazgo(request):
    usuario = request.user
    puesto = None if usuario.es_admin else puesto_de_sesion(request)
    es_agente = not usuario.es_admin and not usuario.es_jefatura_operativa
    puede_registrar = es_agente or (
        usuario.es_jefatura_operativa and puesto is not None
    )
    termino_busqueda = request.GET.get('q', '').strip()
    incluir_historial = request.GET.get('historial') == '1'
    actas_habilitado = modulo_habilitado(
        usuario, puesto, 'modulo_actas'
    )
    if not actas_habilitado:
        if request.method == 'POST':
            return HttpResponseForbidden(
                'El módulo de Actas de hallazgo no está habilitado para este puesto.'
            )
        if not usuario.es_admin and not usuario.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(
            request,
            'El módulo de Actas de hallazgo no está habilitado para este puesto.',
        )
        return redirect('dashboard')
    contexto_sidebar = {
        'llaves_habilitado': modulo_habilitado(
            usuario, puesto, 'modulo_llaves'
        ),
        'bicicletero_habilitado': modulo_habilitado(
            usuario, puesto, 'modulo_bicicletero'
        ),
        'control_automotor_habilitado': tiene_acceso_control_automotor(
            usuario, puesto
        ),
        'actas_habilitado': actas_habilitado,
    }
    formulario = ActaHallazgoForm()

    if request.method == 'POST':
        accion = request.POST.get('accion', '')

        if accion == 'registrar':
            if not puede_registrar:
                return HttpResponseForbidden(
                    'Solo los agentes o las jefaturas con un puesto seleccionado pueden registrar objetos hallados.'
                )
            formulario = ActaHallazgoForm(request.POST)
            if not formulario.is_valid():
                actas = listar_actas_hallazgo(
                    usuario,
                    termino_busqueda,
                    request.GET.get('page'),
                    incluir_historial,
                )
                return render(request, 'puesto/actas_hallazgo.html', {
                    'actas': actas,
                    'actas_por_pagina': ACTAS_HALLAZGO_POR_PAGINA,
                    'termino_busqueda': termino_busqueda,
                    'incluir_historial': incluir_historial,
                    'formulario': formulario,
                    'es_agente': es_agente,
                    'puede_registrar': puede_registrar,
                    'jefatura': usuario.es_jefatura_operativa,
                    'administracion': usuario.es_admin,
                    'vista_activa': 'actas_hallazgo',
                    **contexto_sidebar,
                })

            datos = formulario.cleaned_data
            anio_actual = timezone.localdate().year
            for intento in range(3):
                try:
                    with transaction.atomic():
                        ultimo_numero = ActaHallazgo.objects.filter(
                            anio=anio_actual
                        ).aggregate(maximo=Max('numero'))['maximo'] or 0
                        nombre_agente = (
                            usuario.get_full_name().strip() or usuario.dni
                        )
                        acta = ActaHallazgo.objects.create(
                            numero=ultimo_numero + 1,
                            anio=anio_actual,
                            fecha_hallazgo=datos['fecha_hallazgo'],
                            agente=usuario,
                            agente_nombre=nombre_agente,
                            agente_legajo=usuario.legajo or '',
                            agente_turno=usuario.get_turno_display() or '',
                            descripcion=datos['descripcion'].strip(),
                            lugar=datos['lugar'].strip(),
                        )
                    break
                except IntegrityError:
                    if intento == 2:
                        raise

            messages.success(
                request,
                f'Acta de hallazgo {acta} registrada y enviada a la jefatura.',
            )
            return redirect('actas_hallazgo')

        if accion == 'entregar_administracion':
            if not usuario.es_jefatura_operativa:
                return HttpResponseForbidden(
                    'Solo las jefaturas pueden confirmar la entrega a División Administrativa.'
                )
            with transaction.atomic():
                acta = get_object_or_404(
                    ActaHallazgo.objects.select_for_update(),
                    pk=request.POST.get('acta_id'),
                    estado=ActaHallazgo.ESTADO_PENDIENTE,
                )
                acta.estado = ActaHallazgo.ESTADO_ENTREGADO_ADMIN
                acta.fecha_entrega_administracion = timezone.now()
                acta.entregado_administracion_por = usuario
                acta.save(update_fields=[
                    'estado',
                    'fecha_entrega_administracion',
                    'entregado_administracion_por',
                ])
            messages.success(
                request, f'El acta {acta} quedó entregada a División Administrativa.'
            )
            return redirect('actas_hallazgo')

        if accion in ('resguardar', 'entregar_objeto'):
            if not usuario.es_admin:
                return HttpResponseForbidden(
                    'Solo División Administrativa puede registrar el resguardo o la entrega.'
                )
            estado_permitido = (
                [ActaHallazgo.ESTADO_ENTREGADO_ADMIN]
                if accion == 'resguardar'
                else [
                    ActaHallazgo.ESTADO_ENTREGADO_ADMIN,
                    ActaHallazgo.ESTADO_RESGUARDADO,
                ]
            )
            with transaction.atomic():
                acta = get_object_or_404(
                    ActaHallazgo.objects.select_for_update(),
                    pk=request.POST.get('acta_id'),
                    estado__in=estado_permitido,
                )
                if accion == 'resguardar':
                    acta.estado = ActaHallazgo.ESTADO_RESGUARDADO
                    acta.fecha_resguardo = timezone.now()
                    acta.resguardado_por = usuario
                    acta.save(update_fields=[
                        'estado', 'fecha_resguardo', 'resguardado_por',
                    ])
                else:
                    formulario_entrega = EntregaObjetoHallazgoForm(
                        request.POST
                    )
                    if not formulario_entrega.is_valid():
                        messages.error(
                            request,
                            'Para registrar la entrega, indique el nombre y DNI de quien retira.',
                        )
                        return redirect('actas_hallazgo')
                    acta.estado = ActaHallazgo.ESTADO_ENTREGADO
                    acta.fecha_entrega_objeto = timezone.now()
                    acta.entregado_por = usuario
                    acta.receptor_nombre = (
                        formulario_entrega.cleaned_data['receptor_nombre']
                    )
                    acta.receptor_dni = (
                        formulario_entrega.cleaned_data['receptor_dni']
                    )
                    acta.save(update_fields=[
                        'estado',
                        'fecha_entrega_objeto',
                        'entregado_por',
                        'receptor_nombre',
                        'receptor_dni',
                    ])
            mensaje = (
                f'El objeto del acta {acta} quedó resguardado.'
                if accion == 'resguardar'
                else f'La entrega del objeto del acta {acta} quedó registrada.'
            )
            messages.success(request, mensaje)
            return redirect('actas_hallazgo')

        messages.error(request, 'La acción solicitada no es válida.')
        return redirect('actas_hallazgo')

    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])

    actas = listar_actas_hallazgo(
        usuario,
        termino_busqueda,
        request.GET.get('page'),
        incluir_historial,
    )
    return render(request, 'puesto/actas_hallazgo.html', {
        'actas': actas,
        'actas_por_pagina': ACTAS_HALLAZGO_POR_PAGINA,
        'termino_busqueda': termino_busqueda,
        'incluir_historial': incluir_historial,
        'formulario': formulario,
        'es_agente': es_agente,
        'puede_registrar': puede_registrar,
        'jefatura': usuario.es_jefatura_operativa,
        'administracion': usuario.es_admin,
        'vista_activa': 'actas_hallazgo',
        **contexto_sidebar,
    })


@login_required(login_url='login')
def actas_violacion_fajas(request):
    usuario = request.user
    if not (usuario.es_admin or usuario.es_jefatura_operativa):
        return HttpResponseForbidden(
            'Solo Administración y las jefaturas pueden consultar estas actas.'
        )
    puesto = None if usuario.es_admin else puesto_de_sesion(request)
    if not modulo_habilitado(usuario, puesto, 'modulo_actas'):
        if not usuario.es_admin and not usuario.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(
            request,
            'El módulo de Actas no está habilitado para este puesto.',
        )
        return redirect('dashboard')
    if not modulo_habilitado(usuario, puesto, 'modulo_fajas'):
        messages.error(
            request,
            'El módulo de fajas no está habilitado para este puesto.',
        )
        return redirect('actas_hallazgo')

    fajas = fajas_violadas_para_usuario(usuario, puesto).order_by(
        '-fecha_apertura',
        '-fecha_colocacion',
    )
    return render(request, 'puesto/actas_violacion_fajas.html', {
        'fajas': fajas,
        'administracion': usuario.es_admin,
        'puesto_actual': nombre_puesto_actual(usuario, puesto),
        'vista_activa': 'actas_violacion_fajas',
    })


@login_required(login_url='login')
def acta_violacion_faja_pdf(request, faja_id):
    if not request.user.es_admin:
        return HttpResponseForbidden(
            'Solo División Administrativa puede imprimir estas actas.'
        )

    faja = get_object_or_404(
        RegistroFaja.objects.select_related(
            'puesto_colocacion',
            'agente_colocacion',
            'agente_apertura',
        ).prefetch_related('reemplazos'),
        pk=faja_id,
        estado=RegistroFaja.ESTADO_VIOLADA,
    )
    html = get_template(
        'puesto/acta_violacion_faja_pdf.html'
    ).render({'faja': faja})
    contenido = BytesIO()
    resultado = pisa.CreatePDF(
        html,
        dest=contenido,
        encoding='utf-8',
        link_callback=link_callback,
    )
    if resultado.err:
        return HttpResponseServerError(
            'No se pudo generar el PDF del acta por violación de faja.'
        )

    respuesta = HttpResponse(
        contenido.getvalue(),
        content_type='application/pdf',
    )
    respuesta['Content-Disposition'] = (
        f'inline; filename="acta-violacion-faja-{faja.numero}.pdf"'
    )
    return respuesta


@login_required(login_url='login')
def acta_hallazgo_pdf(request, acta_id):
    if not request.user.es_admin:
        return HttpResponseForbidden(
            'Solo División Administrativa puede generar el PDF del acta.'
        )

    acta = get_object_or_404(ActaHallazgo, pk=acta_id)
    html = get_template('puesto/acta_hallazgo_pdf.html').render({
        'acta': acta,
    })
    contenido = BytesIO()
    resultado = pisa.CreatePDF(
        html,
        dest=contenido,
        encoding='utf-8',
        link_callback=link_callback,
    )
    if resultado.err:
        return HttpResponseServerError(
            'No se pudo generar el PDF del acta de hallazgo.'
        )

    respuesta = HttpResponse(contenido.getvalue(), content_type='application/pdf')
    respuesta['Content-Disposition'] = (
        f'inline; filename="acta-hallazgo-{acta.anio}-{acta.numero:04d}.pdf"'
    )
    return respuesta


# ==========================================
# 6. MÓDULO BICICLETERO Y CONTROL AUTOMOTOR
# ==========================================

@login_required(login_url='login')
def bicicletero(request):
    """Gestiona la grilla de 8 espacios del bicicletero (asignación y liberación con bloqueo transaccional)."""
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    bicicletero_habilitado = modulo_habilitado(request.user, puesto, 'modulo_bicicletero')
    if not bicicletero_habilitado:
        if request.method == 'POST':
            return HttpResponseForbidden('El bicicletero no está habilitado para este puesto.')
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(request, 'El bicicletero no está habilitado para este puesto.')
        return redirect('dashboard')

    operaciones_habilitadas = puede_operar_modulo(request.user, puesto, 'modulo_bicicletero')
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
                    messages.error(
                        request,
                        'Ese número acaba de ser asignado. Actualice la página e intente nuevamente.',
                    )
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
    espacios = [
        {'numero': numero, 'registro': registros_activos.get(numero)}
        for numero in range(1, 9)
    ]

    return render(request, 'puesto/bicicletero.html', {
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'operaciones_habilitadas': operaciones_habilitadas,
        'solo_lectura_global': (
            (request.user.es_admin or request.user.es_jefatura_operativa) and puesto is None
        ),
        'control_automotor_habilitado': tiene_acceso_control_automotor(request.user, puesto),
        'llaves_habilitado': modulo_habilitado(request.user, puesto, 'modulo_llaves'),
        'espacios': espacios,
        'numeros_disponibles': numeros_disponibles,
        'form_entrega': form_entrega,
        'abrir_modal_entrega': abrir_modal_entrega,
    })


@login_required(login_url='login')
def control_automotor(request):
    """Gestiona la salida y devolución de vehículos oficiales verificando chofer, destino y entrega de llave."""
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not tiene_acceso_control_automotor(request.user, puesto):
        if request.method == 'POST':
            return HttpResponseForbidden('El control automotor no está habilitado para este puesto.')
        messages.error(request, 'El control automotor no está habilitado para este puesto.')
        return redirect('dashboard')

    operaciones_habilitadas = puede_operar_modulo(request.user, puesto, 'modulo_automotor')
    acciones_configuracion_auto = {
        'crear_auto', 'editar_auto', 'eliminar_auto', 'restaurar_auto',
    }
    if request.method == 'POST' and request.POST.get('accion') in acciones_configuracion_auto:
        return HttpResponseForbidden('La administración de autos está disponible en Configuración.')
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
            auto_modal = get_object_or_404(Auto, pk=request.POST.get('auto_id'), activo=True)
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
                messages.success(request, f'{auto_modal.nombre_visible} asignado correctamente.')
                return redirect('control_automotor')
            modal_abierto = 'salida'
        elif accion == 'devolucion':
            auto_modal = get_object_or_404(Auto, pk=request.POST.get('auto_id'), activo=True)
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
                    messages.success(request, f'{auto_modal.nombre_visible} devuelto con su llave.')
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
        'bicicletero_habilitado': modulo_habilitado(request.user, puesto, 'modulo_bicicletero'),
        'control_automotor_habilitado': True,
        'llaves_habilitado': modulo_habilitado(request.user, puesto, 'modulo_llaves'),
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'operaciones_habilitadas': operaciones_habilitadas,
        'solo_lectura_global': (
            (request.user.es_admin or request.user.es_jefatura_operativa) and puesto is None
        ),
    })


@login_required(login_url='login')
def control_visitas(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    visitas_habilitado = modulo_habilitado(
        request.user, puesto, 'modulo_visitas'
    )
    if not visitas_habilitado:
        if request.method == 'POST':
            return HttpResponseForbidden(
                'El control de visitas no está habilitado para este puesto.'
            )
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(
            request,
            'El control de visitas no está habilitado para este puesto.',
        )
        return redirect('dashboard')

    operaciones_habilitadas = puede_operar_modulo(
        request.user, puesto, 'modulo_visitas'
    )
    if request.method == 'POST' and not operaciones_habilitadas:
        return HttpResponseForbidden(
            'El personal administrativo solo puede consultar las visitas.'
            if request.user.es_admin
            else 'Seleccione un puesto antes de operar el control de visitas.'
        )

    form_visita = RegistroVisitaForm(
        request.POST
        if request.method == 'POST'
        and request.POST.get('accion') == 'ingresar'
        else None
    )
    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'ingresar':
            if form_visita.is_valid():
                datos = form_visita.cleaned_data
                RegistroVisita.objects.create(
                    nombre=datos['nombre'].strip(),
                    apellido=datos['apellido'].strip(),
                    dni=datos['dni'].strip(),
                    destino=datos['destino'].strip(),
                    autoriza_nombre=datos['autoriza_nombre'],
                    autoriza_legajo=datos['autoriza_legajo'],
                    agente_ingreso=request.user,
                    puesto_ingreso=puesto,
                )
                messages.success(
                    request,
                    'Ingreso de visita registrado correctamente.',
                )
                return redirect('control_visitas')
        elif accion == 'retirar':
            registro = get_object_or_404(
                RegistroVisita,
                pk=request.POST.get('visita_id'),
                fecha_salida__isnull=True,
            )
            registro.agente_salida = request.user
            registro.puesto_salida = puesto
            registro.fecha_salida = timezone.now()
            registro.save(update_fields=[
                'agente_salida',
                'puesto_salida',
                'fecha_salida',
            ])
            messages.success(
                request,
                'Salida de visita registrada correctamente.',
            )
            return redirect('control_visitas')
        else:
            messages.error(
                request,
                'No se pudo identificar la operación solicitada.',
            )

    visitas_presentes = RegistroVisita.objects.filter(
        fecha_salida__isnull=True
    ).select_related(
        'agente_ingreso', 'puesto_ingreso'
    )
    if puesto is not None:
        visitas_presentes = visitas_presentes.filter(puesto_ingreso=puesto)

    return render(request, 'puesto/control_visitas.html', {
        'form_visita': form_visita,
        'visitas_presentes': visitas_presentes,
        'operaciones_habilitadas': operaciones_habilitadas,
        'solo_lectura_global': (
            (request.user.es_admin or request.user.es_jefatura_operativa)
            and puesto is None
        ),
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'vista_activa': 'control_visitas',
    })


@login_required(login_url='login')
def planilla_fajas(request):
    if request.user.es_admin:
        if request.method == 'POST':
            return HttpResponseForbidden(
                'Administración solo puede consultar el reporte de fajas.'
            )
        return redirect('reporte_fajas')

    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not modulo_habilitado(request.user, puesto, 'modulo_fajas'):
        if request.method == 'POST':
            return HttpResponseForbidden(
                'La planilla de fajas no está habilitada para este puesto.'
            )
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(
            request,
            'La planilla de fajas no está habilitada para este puesto.',
        )
        return redirect('dashboard')

    operaciones_habilitadas = puede_operar_modulo(
        request.user, puesto, 'modulo_fajas'
    )
    if request.method == 'POST' and not operaciones_habilitadas:
        return HttpResponseForbidden(
            'El personal administrativo solo puede consultar la planilla de fajas.'
        )

    fajas_activas = RegistroFaja.objects.filter(
        estado=RegistroFaja.ESTADO_COLOCADA
    ).select_related('puesto_colocacion').order_by('-fecha_colocacion')
    if puesto is not None:
        fajas_activas = fajas_activas.filter(puesto_colocacion=puesto)

    numero_busqueda = request.GET.get('numero', '').strip()
    if request.method == 'POST':
        numero_busqueda = (
            request.POST.get('numero', '')
            if request.POST.get('accion') == 'colocar'
            else request.POST.get('numero_actual', '')
        ).strip()
    faja_seleccionada = None
    numero_registrado_en_otro_puesto = False
    form_colocar = None
    form_abrir = AbrirFajaForm()

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'colocar':
            form_colocar = ColocarFajaForm(
                request.POST,
                fajas_activas=fajas_activas,
            )
            if form_colocar.is_valid():
                with transaction.atomic():
                    faja_anterior = None
                    faja_anterior_id = (
                        form_colocar.cleaned_data['faja_anterior_obj'].pk
                        if form_colocar.cleaned_data['faja_anterior_obj']
                        else None
                    )
                    if faja_anterior_id:
                        filtro_faja_anterior = {
                            'pk': faja_anterior_id,
                            'estado': RegistroFaja.ESTADO_COLOCADA,
                        }
                        if puesto is not None:
                            filtro_faja_anterior['puesto_colocacion'] = puesto
                        faja_anterior = RegistroFaja.objects.select_for_update().filter(
                            **filtro_faja_anterior
                        ).first()
                        if faja_anterior is None:
                            messages.error(
                                request,
                                'La faja anterior ya no figura colocada. '
                                'Vuelva a buscarla antes de registrar el reemplazo.',
                            )
                            return redirect(
                                f'{reverse("planilla_fajas")}?numero={numero_busqueda}'
                            )

                        solicitante_retiro = form_colocar.cleaned_data[
                            'solicitante_retiro'
                        ]
                        faja_anterior.estado = RegistroFaja.ESTADO_RETIRADA
                        faja_anterior.motivo_apertura = (
                            form_colocar.cleaned_data['motivo_retiro'].strip()
                        )
                        faja_anterior.solicita_apertura_nombre = (
                            solicitante_retiro.get_full_name().strip()
                            or solicitante_retiro.dni
                        )
                        faja_anterior.solicita_apertura_legajo = (
                            solicitante_retiro.legajo
                        )
                        faja_anterior.agente_apertura = request.user
                        faja_anterior.puesto_apertura = puesto
                        faja_anterior.fecha_apertura = timezone.now()
                        faja_anterior.save(update_fields=[
                            'estado',
                            'motivo_apertura',
                            'solicita_apertura_nombre',
                            'solicita_apertura_legajo',
                            'agente_apertura',
                            'puesto_apertura',
                            'fecha_apertura',
                        ])

                    faja_nueva = form_colocar.save(commit=False)
                    faja_nueva.agente_colocacion = request.user
                    faja_nueva.puesto_colocacion = puesto
                    faja_nueva.reemplaza = faja_anterior
                    faja_nueva.save()
                if faja_anterior:
                    messages.success(
                        request,
                        f'Faja {faja_anterior.numero} retirada y reemplazada '
                        f'por la faja {faja_nueva.numero}.',
                    )
                else:
                    messages.success(
                        request,
                        f'Faja {faja_nueva.numero} colocada correctamente.',
                    )
                return redirect(
                    f'{reverse("planilla_fajas")}?numero={faja_nueva.numero}'
                )
        elif accion == 'abrir':
            form_abrir = AbrirFajaForm(request.POST)
            if form_abrir.is_valid():
                with transaction.atomic():
                    faja = get_object_or_404(
                        RegistroFaja.objects.select_for_update(),
                        pk=request.POST.get('faja_id'),
                        estado=RegistroFaja.ESTADO_COLOCADA,
                    )
                    if puesto is not None and faja.puesto_colocacion_id != puesto.id:
                        return HttpResponseForbidden(
                            'Solo se puede abrir una faja colocada por este puesto.'
                        )
                    solicitante = form_abrir.cleaned_data.get('solicitante')
                    faja.estado = (
                        RegistroFaja.ESTADO_VIOLADA
                        if form_abrir.cleaned_data['violada']
                        else RegistroFaja.ESTADO_RETIRADA
                    )
                    faja.motivo_apertura = (
                        form_abrir.cleaned_data['motivo_apertura'].strip()
                    )
                    faja.solicita_apertura_nombre = (
                        (
                            solicitante.get_full_name().strip()
                            or solicitante.dni
                        )
                        if solicitante else ''
                    )
                    faja.solicita_apertura_legajo = (
                        solicitante.legajo if solicitante else ''
                    )
                    faja.agente_apertura = request.user
                    faja.puesto_apertura = puesto
                    faja.fecha_apertura = timezone.now()
                    faja.save(update_fields=[
                        'estado',
                        'motivo_apertura',
                        'solicita_apertura_nombre',
                        'solicita_apertura_legajo',
                        'agente_apertura',
                        'puesto_apertura',
                        'fecha_apertura',
                    ])
                    if form_abrir.cleaned_data['violada']:
                        nueva_faja = RegistroFaja.objects.create(
                            numero=form_abrir.cleaned_data['numero_reemplazo'],
                            lugar=faja.lugar,
                            motivo_colocacion=(
                                'Reposición de seguridad por violación de faja.'
                            ),
                            solicita_colocacion_nombre=faja.solicita_apertura_nombre,
                            solicita_colocacion_legajo=faja.solicita_apertura_legajo,
                            agente_colocacion=request.user,
                            puesto_colocacion=puesto,
                            reemplaza=faja,
                        )
                if form_abrir.cleaned_data['violada']:
                    messages.success(
                        request,
                        f'Faja {faja.numero} registrada como violada y reemplazada '
                        f'por la faja {nueva_faja.numero}.',
                    )
                else:
                    messages.success(
                        request,
                        f'Faja {faja.numero} retirada correctamente.',
                    )
                return redirect('planilla_fajas')
        else:
            messages.error(
                request,
                'No se pudo identificar la operación solicitada.',
            )

    if numero_busqueda:
        faja_seleccionada = RegistroFaja.objects.filter(
            numero__iexact=numero_busqueda
        ).select_related(
            'agente_colocacion',
            'puesto_colocacion',
            'agente_apertura',
        ).first()
        if (
            faja_seleccionada
            and puesto is not None
            and faja_seleccionada.puesto_colocacion_id != puesto.id
        ):
            numero_registrado_en_otro_puesto = True
            faja_seleccionada = None
        if (
            faja_seleccionada is None
            and not numero_registrado_en_otro_puesto
            and form_colocar is None
        ):
            form_colocar = ColocarFajaForm(
                initial={'numero': numero_busqueda},
                fajas_activas=fajas_activas,
            )

    fajas = RegistroFaja.objects.select_related(
        'puesto_colocacion',
        'agente_colocacion',
        'reemplaza',
    )
    if puesto is not None:
        fajas = fajas.filter(puesto_colocacion=puesto)

    return render(request, 'puesto/planilla_fajas.html', {
        'numero_busqueda': numero_busqueda,
        'faja_seleccionada': faja_seleccionada,
        'numero_registrado_en_otro_puesto': numero_registrado_en_otro_puesto,
        'form_colocar': form_colocar,
        'form_abrir': form_abrir,
        'fajas': fajas[:100],
        'operaciones_habilitadas': operaciones_habilitadas,
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'vista_activa': 'planilla_fajas',
    })


def queryset_reporte_fajas(puesto):
    fajas = RegistroFaja.objects.select_related(
        'agente_colocacion',
        'puesto_colocacion',
        'agente_apertura',
        'puesto_apertura',
        'reemplaza',
    ).prefetch_related('reemplazos').order_by('-fecha_colocacion')
    if puesto is not None:
        fajas = fajas.filter(puesto_colocacion=puesto)
    return fajas


def preparar_reporte_fajas(request):
    if not (request.user.es_admin or request.user.es_jefatura_operativa):
        return None, None, HttpResponseForbidden(
            'Solo Administración y las jefaturas pueden consultar el reporte de fajas.'
        )
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not modulo_habilitado(request.user, puesto, 'modulo_fajas'):
        messages.error(
            request,
            'La planilla de fajas no está habilitada para este puesto.',
        )
        return None, None, redirect('dashboard')
    return puesto, queryset_reporte_fajas(puesto), None


@login_required(login_url='login')
def reporte_fajas(request):
    puesto, fajas, respuesta = preparar_reporte_fajas(request)
    if respuesta is not None:
        return respuesta
    return render(request, 'puesto/reporte_fajas.html', {
        'fajas': fajas,
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'vista_activa': 'reporte_fajas',
    })


@login_required(login_url='login')
def exportar_reporte_fajas_pdf(request):
    puesto, fajas, respuesta = preparar_reporte_fajas(request)
    if respuesta is not None:
        return respuesta
    return generar_reporte_pdf(
        'puesto/reporte_pdf_fajas.html',
        {'fajas': fajas},
        'reporte_fajas.pdf',
    )


@login_required(login_url='login')
def historial_visitas(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not modulo_habilitado(request.user, puesto, 'modulo_visitas'):
        messages.error(
            request,
            'El historial de visitas no está habilitado para este puesto.',
        )
        return redirect('dashboard')

    registros = RegistroVisita.objects.select_related(
        'agente_ingreso',
        'agente_salida',
        'puesto_ingreso',
        'puesto_salida',
    ).order_by('-fecha_ingreso')
    if puesto is not None:
        registros = registros.filter(
            Q(puesto_ingreso=puesto) | Q(puesto_salida=puesto)
        )

    registros, filtros = filtrar_visitas(request, registros)

    filtros_query = request.GET.copy()
    filtros_query.pop('page', None)
    export_query = filtros_query.urlencode()

    return render(request, 'puesto/historial_visitas.html', {
        'page_obj': Paginator(
            registros, 50
        ).get_page(request.GET.get('page')),
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'vista_activa': 'historial_visitas',
        **filtros,
        'filtros_query': export_query,
        'export_query': export_query,
    })


def filtrar_visitas(request, registros):
    visitante = request.GET.get('visitante', '').strip()
    legajo_autoriza = request.GET.get('legajo_autoriza', '').strip()
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    estado = request.GET.get('estado', '').strip()

    fecha_inicio_valida = parse_date(fecha_inicio) if fecha_inicio else None
    fecha_fin_valida = parse_date(fecha_fin) if fecha_fin else None
    if visitante:
        registros = registros.filter(
            Q(nombre__icontains=visitante)
            | Q(apellido__icontains=visitante)
            | Q(dni__icontains=visitante)
        )
    if legajo_autoriza:
        registros = registros.filter(
            autoriza_legajo__icontains=legajo_autoriza
        )
    if fecha_inicio_valida:
        registros = registros.filter(
            fecha_ingreso__date__gte=fecha_inicio_valida
        )
    if fecha_fin_valida:
        registros = registros.filter(
            fecha_ingreso__date__lte=fecha_fin_valida
        )
    if estado == 'presentes':
        registros = registros.filter(fecha_salida__isnull=True)
    elif estado == 'retiradas':
        registros = registros.filter(fecha_salida__isnull=False)

    return registros, {
        'visitante': visitante,
        'legajo_autoriza': legajo_autoriza,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'estado': estado,
    }


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_visitas_pdf(request):
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    registros = RegistroVisita.objects.select_related(
        'agente_ingreso',
        'agente_salida',
        'puesto_ingreso',
        'puesto_salida',
    ).order_by('-fecha_ingreso')
    if puesto is not None:
        registros = registros.filter(
            Q(puesto_ingreso=puesto) | Q(puesto_salida=puesto)
        )
    registros, _ = filtrar_visitas(request, registros)
    return generar_reporte_pdf(
        'puesto/reporte_pdf_visitas.html',
        {'registros': registros},
        'historial_visitas.pdf',
    )


# ==========================================
# 7. API JSON PARA ESCÁNER NFC (LLAVES)
# ==========================================

@require_POST
def procesar_nfc(request):
    """
    Paso 1 del escaneo NFC:
    Recibe el código leído, verifica que pertenezca a los edificios asignados al puesto actual
    e informa al frontend si corresponde abrir el modal en modo 'retiro' o 'devolución'.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)
    if request.user.es_admin:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'El personal administrativo solo puede consultar el tablero.',
        }, status=403)

    data, error_response = leer_json_request(request)
    if error_response is not None:
        return error_response

    codigo = (data.get('codigo_nfc') or '').strip()
    if not codigo:
        return JsonResponse({'status': 'error', 'mensaje': 'Ingrese un código NFC válido'}, status=400)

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

    try:
        llave = Llave.objects.select_related('oficina').get(
            codigo_nfc__iexact=codigo, activo=True, oficina__activo=True
        )
    except Llave.DoesNotExist:
        return JsonResponse({'status': 'error', 'mensaje': 'Llave no reconocida'})

    if llave.oficina.edificio_id not in edificios_ids_de_puesto(puesto):
        return JsonResponse({
            'status': 'error',
            'mensaje': 'Esta llave pertenece a otro edificio y no puede gestionarse desde aquí.',
        })

    if llave.estado == 'Disponible':
        return JsonResponse({
            'status': 'success',
            'action': 'retiro_pendiente',
            'sector': llave.oficina.nombre,
            'es_maestranza': False,
        })

    movimiento = RegistroMovimiento.objects.select_related('autorizado').filter(
        llave=llave, fecha_devolucion__isnull=True
    ).last()
    quien_la_tenia = movimiento.autorizado.nombre_completo if movimiento else 'Desconocido'
    return JsonResponse({
        'status': 'success',
        'action': 'devolucion_pendiente',
        'sector': llave.oficina.nombre,
        'autorizado_previo': quien_la_tenia,
        'es_maestranza': False,
    })


@require_GET
def buscar_autorizado(request):
    """
    Paso 2 del escaneo NFC:
    Busca una persona activa por legajo o DNI y valida su permiso para la oficina de la llave.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)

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

    identificador = (request.GET.get('identificador') or '').strip()
    codigo_llave = (request.GET.get('llave') or '').strip()
    if not identificador:
        return JsonResponse({'status': 'error', 'mensaje': 'Ingrese un legajo o DNI'})

    autorizado = (
        Autorizado.objects.select_related('oficina').filter(legajo=identificador, activo=True).first()
        or Autorizado.objects.select_related('oficina').filter(dni=identificador, activo=True).first()
    )
    if not autorizado:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'No existe un autorizado activo con ese legajo/DNI',
        })

    llave = (
        Llave.objects.select_related('oficina').filter(
            codigo_nfc__iexact=codigo_llave, activo=True
        ).first()
        if codigo_llave else None
    )
    if codigo_llave and llave and llave.oficina.edificio_id not in edificios_ids_de_puesto(puesto):
        return JsonResponse({
            'status': 'error',
            'mensaje': 'Esta llave pertenece a otro edificio y no puede gestionarse desde aquí.',
        }, status=403)

    if codigo_llave and not autorizado.puede_acceder_todas_las_oficinas:
        if llave and llave.estado == 'Disponible' and autorizado.oficina_id != llave.oficina_id:
            return JsonResponse({
                'status': 'error',
                'mensaje': 'Bloqueado: No puede retirar esta llave.',
            })

    return JsonResponse({
        'status': 'success',
        'id': autorizado.id,
        'nombre_completo': autorizado.nombre_completo,
        'tipo': autorizado.get_tipo_display(),
        'tipo_codigo': autorizado.tipo,
        'oficina': autorizado.oficina.nombre if autorizado.oficina else None,
        'acceso_todas_las_oficinas': autorizado.puede_acceder_todas_las_oficinas,
    })


@require_POST
def confirmar_retiro(request):
    """
    Paso 3 del escaneo NFC:
    Ejecuta de forma atómica el retiro o la devolución de la llave bloqueando la fila (select_for_update)
    para evitar condiciones de carrera. Si es devolución, cierra automáticamente cualquier reporte abierto.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)
    if request.user.es_admin:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'El personal administrativo solo puede consultar el tablero.',
        }, status=403)

    data, error_response = leer_json_request(request)
    if error_response is not None:
        return error_response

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

    if autorizado_id:
        autorizado = Autorizado.objects.filter(id=autorizado_id, activo=True).first()
    else:
        autorizado = (
            Autorizado.objects.filter(legajo=identificador, activo=True).first()
            or Autorizado.objects.filter(dni=identificador, activo=True).first()
        )
    if not autorizado:
        return JsonResponse({'status': 'error', 'mensaje': 'Autorizado no encontrado'})

    try:
        with transaction.atomic():
            llave = Llave.objects.select_for_update().select_related('oficina').get(
                codigo_nfc__iexact=codigo, activo=True, oficina__activo=True
            )
            if llave.oficina.edificio_id not in edificios_ids_de_puesto(puesto_operacion):
                return JsonResponse({'status': 'error', 'mensaje': 'Esta llave pertenece a otro edificio.'})

            if llave.estado == 'En Uso':
                movimiento = RegistroMovimiento.objects.select_for_update().filter(
                    llave=llave, fecha_devolucion__isnull=True
                ).last()
                if not movimiento:
                    return JsonResponse({'status': 'error', 'mensaje': 'No hay retiro previo activo'})

                fecha_devolucion = timezone.now()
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
                return JsonResponse({
                    'status': 'success',
                    'action': 'devolucion_confirmada',
                    'es_maestranza': (autorizado.tipo == 'MAESTRANZA'),
                    'autorizado_nombre': autorizado.nombre_completo,
                    'mensaje': 'Devolución confirmada',
                })

            if (
                not autorizado.puede_acceder_todas_las_oficinas
                and autorizado.oficina_id != llave.oficina_id
            ):
                return JsonResponse({
                    'status': 'error',
                    'mensaje': f'{autorizado.nombre_completo} pertenece a otra oficina y no puede retirar esta llave.',
                })

            RegistroMovimiento.objects.create(
                llave=llave,
                autorizado=autorizado,
                agente_entrega=request.user,
                puesto_entrega=puesto_operacion,
            )
            llave.estado = 'En Uso'
            llave.save(update_fields=['estado'])

            return JsonResponse({
                'status': 'success',
                'action': 'retiro_confirmado',
                'es_maestranza': (autorizado.tipo == 'MAESTRANZA'),
                'autorizado_id': autorizado.id,
                'autorizado_nombre': autorizado.nombre_completo,
                'mensaje': 'Retiro registrado',
            })
    except Llave.DoesNotExist:
        return JsonResponse({'status': 'error', 'mensaje': 'Llave no reconocida'})
    except Exception:
        return JsonResponse({
            'status': 'error',
            'mensaje': 'Ocurrió un error interno al procesar el movimiento.',
        }, status=500)


# ==========================================
# 8. HISTORIALES Y EXPORTACIONES (PDF / EXCEL / CSV)
# ==========================================

@login_required(login_url='login')
def historial(request):
    """Muestra el historial auditable de llaves filtrado por edificios del puesto y criterios de búsqueda."""
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not modulo_habilitado(request.user, puesto, 'modulo_llaves'):
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(request, 'El módulo de llaves no está habilitado para este puesto.')
        return redirect('dashboard')

    movimientos, filtros = filtrar_movimientos_llaves(request)
    if not (request.user.es_admin or (request.user.es_jefatura_operativa and puesto is None)):
        if puesto is None:
            return redirect('seleccionar_puesto')
        movimientos = movimientos.filter(
            llave__oficina__edificio_id__in=edificios_ids_de_puesto(puesto)
        )

    contexto = {
        'movimientos': movimientos[:200],
        **filtros,
        'bicicletero_habilitado': modulo_habilitado(request.user, puesto, 'modulo_bicicletero'),
        'control_automotor_habilitado': tiene_acceso_control_automotor(request.user, puesto),
        'llaves_habilitado': True,
    }
    return render(request, 'puesto/historial.html', contexto)


@login_required(login_url='login')
def historial_bicicletero(request):
    """Muestra el historial paginado de devoluciones del bicicletero."""
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    bicicletero_habilitado = modulo_habilitado(request.user, puesto, 'modulo_bicicletero')
    if not bicicletero_habilitado:
        if not request.user.es_admin and not request.user.es_jefatura_operativa and puesto is None:
            return redirect('seleccionar_puesto')
        messages.error(request, 'El historial del bicicletero no está habilitado para este puesto.')
        return redirect('dashboard')

    registros, valores_filtro = filtrar_registros_bicicletero(request)
    if puesto is not None:
        registros = registros.filter(Q(puesto_entrega=puesto) | Q(puesto_recibe=puesto))

    filtros_query = request.GET.copy()
    filtros_query.pop('page', None)
    return render(request, 'puesto/historial_bicicletero.html', {
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'control_automotor_habilitado': tiene_acceso_control_automotor(request.user, puesto),
        'bicicletero_habilitado': bicicletero_habilitado,
        'llaves_habilitado': modulo_habilitado(request.user, puesto, 'modulo_llaves'),
        'page_obj': Paginator(registros, 50).get_page(request.GET.get('page')),
        **valores_filtro,
        'filtros_query': filtros_query.urlencode(),
        'export_query': filtros_query.urlencode(),
    })


@login_required(login_url='login')
def historial_automotor(request):
    """Muestra el historial paginado de salidas y devoluciones de vehículos."""
    puesto = None if request.user.es_admin else puesto_de_sesion(request)
    if not tiene_acceso_control_automotor(request.user, puesto):
        messages.error(request, 'El historial automotor no está habilitado para este puesto.')
        return redirect('dashboard')

    registros, filtros = filtrar_registros_automotor(request)
    if puesto is not None:
        registros = registros.filter(Q(puesto_entrega=puesto) | Q(puesto_recibe=puesto))

    filtros_query = request.GET.copy()
    filtros_query.pop('page', None)
    return render(request, 'puesto/historial_automotor.html', {
        'puesto_actual': nombre_puesto_actual(request.user, puesto),
        'bicicletero_habilitado': modulo_habilitado(request.user, puesto, 'modulo_bicicletero'),
        'control_automotor_habilitado': True,
        'llaves_habilitado': modulo_habilitado(request.user, puesto, 'modulo_llaves'),
        'page_obj': Paginator(registros, 50).get_page(request.GET.get('page')),
        **filtros,
        'filtros_query': filtros_query.urlencode(),
        'export_query': filtros_query.urlencode(),
    })


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_pdf(request):
    """Exporta a PDF el historial de llaves respetando exactamente los filtros activos."""
    movimientos, _ = filtrar_movimientos_llaves(request)
    return generar_reporte_pdf(
        'puesto/reporte_pdf.html',
        {'movimientos': movimientos},
        'historial_llaves.pdf',
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_excel(request):
    """Exporta a Excel (.xlsx) el historial de llaves respetando los 8 filtros activos."""
    movimientos, _ = filtrar_movimientos_llaves(request)
    cabeceras = [
        'Fecha y hora de retiro', 'Código de llave', 'Oficina', 'Edificio',
        'Retiró (Maestranza indicada)', 'Legajo de quien retiró',
        'Agente que entregó', 'Fecha y hora de devolución', 'Devuelta por',
        'Legajo de quien devolvió', 'Agente que recibió',
    ]
    filas = [fila_historial_llaves(mov) for mov in movimientos]
    return generar_reporte_excel(
        'auditoria_llaves.xlsx',
        'Historial de Llaves',
        cabeceras,
        filas,
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_csv(request):
    """Exporta a CSV (UTF-8 con BOM para Excel) el historial de llaves con todos sus filtros."""
    movimientos, _ = filtrar_movimientos_llaves(request)
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="historial_llaves.csv"'
    response.write('\ufeff'.encode('utf8'))

    writer = csv.writer(response, delimiter=';')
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
def exportar_historial_bicicletero_pdf(request):
    """Exporta a PDF las devoluciones filtradas del bicicletero."""
    registros, _ = filtrar_registros_bicicletero(request)
    return generar_reporte_pdf(
        'puesto/reporte_pdf_bicicletero.html',
        {'registros': registros},
        'historial_bicicletero.pdf',
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_bicicletero_excel(request):
    """Exporta a Excel (.xlsx) las devoluciones filtradas del bicicletero."""
    registros, _ = filtrar_registros_bicicletero(request)
    filas = [
        [
            timezone.localtime(registro.fecha_entrega).strftime('%d/%m/%Y %H:%M'),
            registro.numero,
            f'{registro.nombre_entrega} {registro.apellido_entrega}',
            registro.dni_entrega,
            etiqueta_personal_sector(registro.es_personal_entrega, registro.sector_entrega),
            registro.agente_entrega.get_full_name() if registro.agente_entrega else '-',
            timezone.localtime(registro.fecha_devolucion).strftime('%d/%m/%Y %H:%M') if registro.fecha_devolucion else '-',
            f'{registro.nombre_devolucion} {registro.apellido_devolucion}'.strip() or '-',
            registro.dni_devolucion or '-',
            etiqueta_personal_sector(registro.es_personal_devolucion, registro.sector_devolucion),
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
    """Exporta a PDF los movimientos filtrados del control automotor."""
    registros, _ = filtrar_registros_automotor(request)
    return generar_reporte_pdf(
        'puesto/reporte_pdf_automotor.html',
        {'registros': registros},
        'historial_automotor.pdf',
    )


@user_passes_test(puede_descargar_historial, login_url='/')
def exportar_historial_automotor_excel(request):
    """Exporta a Excel (.xlsx) los movimientos filtrados del control automotor."""
    registros, _ = filtrar_registros_automotor(request)
    filas = [
        [
            timezone.localtime(registro.fecha_salida).strftime('%d/%m/%Y %H:%M'),
            registro.auto.nombre_visible,
            registro.auto.patente or 'Patente pendiente',
            registro.chofer_salida.nombre_completo,
            (
                registro.chofer_salida.autorizado.legajo
                if registro.chofer_salida.autorizado and registro.chofer_salida.autorizado.legajo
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


# ==========================================
# 9. PANEL DE CONFIGURACIÓN Y ABMs (ADMIN)
# ==========================================

@user_passes_test(es_administrador, login_url='/')
def configuracion_sistema(request):
    """
    Panel centralizado de administración de infraestructura:
    Procesa altas de edificios, oficinas, puestos, llaves, personal autorizado y flota automotor.
    """
    form_edificio = EdificioForm()
    form_oficina = OficinaForm()
    form_puesto = PuestoForm()
    form_llave = LlaveForm()
    form_autorizado = AutorizadoForm()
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
        elif 'crear_autorizado' in request.POST:
            form_autorizado = AutorizadoForm(request.POST)
            if form_autorizado.is_valid():
                form_autorizado.save()
                messages.success(request, 'Autorizado registrado correctamente.')
                return redirect('configuracion_sistema')
        elif 'crear_auto' in request.POST:
            form_auto = AutoAutomotorForm(request.POST)
            if form_auto.is_valid():
                with transaction.atomic():
                    ultimo_numero = Auto.objects.aggregate(maximo=Max('numero'))['maximo'] or 0
                    auto = form_auto.save(commit=False)
                    auto.numero = ultimo_numero + 1
                    auto.activo = True
                    auto.save()
                messages.success(request, f'{auto.nombre_visible} agregado correctamente.')
                return redirect('configuracion_sistema')
        elif 'eliminar_auto' in request.POST:
            auto = get_object_or_404(Auto, pk=request.POST.get('eliminar_auto'), activo=True)
            eliminado, mensaje = eliminar_auto_o_archivar(auto)
            if eliminado:
                messages.success(request, mensaje)
            else:
                messages.error(request, mensaje)
            return redirect('configuracion_sistema')
        elif 'restaurar_auto' in request.POST:
            auto = get_object_or_404(Auto, pk=request.POST.get('restaurar_auto'), activo=False)
            auto.activo = True
            auto.save(update_fields=['activo'])
            messages.success(request, f'{auto.nombre_visible} restaurado correctamente.')
            return redirect('configuracion_sistema')

    oficinas_con_personal = Oficina.objects.filter(activo=True).prefetch_related(
        Prefetch(
            'autorizados',
            queryset=Autorizado.objects.filter(activo=True).order_by('nombre_completo'),
            to_attr='personal_activo',
        ),
        Prefetch(
            'llave_set',
            queryset=Llave.objects.filter(activo=True).order_by('codigo_nfc'),
            to_attr='llaves_activas',
        ),
    ).order_by('piso', 'nombre')

    edificios = list(
        Edificio.objects.prefetch_related(
            Prefetch(
                'puestoseguridad_set',
                queryset=PuestoSeguridad.objects.order_by('nombre'),
                to_attr='puestos_principales',
            ),
            Prefetch(
                'puestos_adicionales',
                queryset=PuestoSeguridad.objects.select_related('edificio').order_by(
                    'edificio__nombre', 'nombre'
                ),
                to_attr='puestos_compartidos',
            ),
            Prefetch('oficina_set', queryset=oficinas_con_personal),
        ).order_by('nombre')
    )
    personal_sin_oficina = Autorizado.objects.filter(
        tipo='PERSONAL',
        oficina__isnull=True,
        activo=True,
    ).order_by('nombre_completo')

    for edificio in edificios:
        edificio.puestos_en_edificio = [
            {'puesto': puesto, 'compartido': False}
            for puesto in edificio.puestos_principales
        ]
        edificio.puestos_en_edificio.extend(
            {'puesto': puesto, 'compartido': True}
            for puesto in edificio.puestos_compartidos
            if puesto.edificio_id != edificio.pk
        )

        por_piso = {}
        for oficina in edificio.oficina_set.all():
            piso_limpio = (oficina.piso or '').strip()
            clave = piso_limpio.casefold() if piso_limpio else 'zzz_sin_piso'
            if clave not in por_piso:
                por_piso[clave] = {
                    'titulo': etiqueta_piso(piso_limpio),
                    'piso': piso_limpio,
                    'oficinas': [],
                }
            por_piso[clave]['oficinas'].append(oficina)

        edificio.grupos_piso = sorted(
            por_piso.values(),
            key=lambda grupo: clave_orden_piso(grupo['piso']),
        )

    contexto = {
        'form_edificio': form_edificio,
        'form_oficina': form_oficina,
        'form_puesto': form_puesto,
        'form_llave': form_llave,
        'form_autorizado': form_autorizado,
        'oficinas': Oficina.objects.filter(activo=True).select_related('edificio'),
        'llaves': Llave.objects.filter(activo=True).select_related('oficina'),
        'autorizados': Autorizado.objects.filter(activo=True).order_by('nombre_completo'),
        'conductores': Autorizado.objects.filter(
            activo=True, es_chofer=True
        ).select_related('oficina').order_by('nombre_completo'),
        'edificios': edificios,
        'personal_sin_oficina': personal_sin_oficina,
        'puestos': PuestoSeguridad.objects.select_related('edificio').all().order_by('nombre'),
        'maestranzas': Autorizado.objects.filter(tipo='MAESTRANZA', activo=True).order_by('nombre_completo'),
        'autos': Auto.objects.filter(activo=True).order_by('numero'),
        'autos_archivados': Auto.objects.filter(activo=False).order_by('numero'),
        'form_auto': form_auto,
    }
    return render(request, 'puesto/configuracion.html', contexto)


@user_passes_test(es_administrador, login_url='/')
def editar_autorizado(request, id):
    """Edita los datos de una persona autorizada y sincroniza su perfil de chofer."""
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
        'url_volver': 'configuracion_sistema',
    })


@user_passes_test(es_administrador, login_url='/')
def editar_oficina(request, id):
    """Edita el nombre, piso o edificio de una oficina."""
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
        'url_volver': 'configuracion_sistema',
    })


@user_passes_test(es_administrador, login_url='/')
def editar_edificio(request, id):
    """Edita el nombre de un edificio."""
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
        'url_volver': 'configuracion_sistema',
    })


@user_passes_test(es_administrador, login_url='/')
def eliminar_edificio(request, id):
    """Elimina un edificio (requiere petición POST)."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    edificio = get_object_or_404(Edificio, id=id)
    try:
        edificio.delete()
    except ProtectedError:
        messages.error(
            request,
            'No se puede eliminar un edificio que tiene registros protegidos asociados.',
        )
        return redirect('configuracion_sistema')
    messages.success(request, 'Edificio eliminado correctamente.')
    return redirect('configuracion_sistema')


@user_passes_test(es_administrador, login_url='/')
def editar_puesto(request, id):
    """Edita el nombre, edificio, edificios adicionales o módulos habilitados de un puesto de seguridad."""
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
        'url_volver': 'configuracion_sistema',
    })


@user_passes_test(es_administrador, login_url='/')
def editar_llave(request, id):
    """Edita el código NFC o la oficina asignada a una llave."""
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
        'url_volver': 'configuracion_sistema',
    })


@user_passes_test(es_administrador, login_url='/')
def editar_auto_configuracion(request, id):
    """Edita marca, modelo o patente de un vehículo activo desde Configuración."""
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
def archivar_oficina(request, oficina_id):
    """Marca una oficina como inactiva (solo por POST) conservando el historial de sus llaves."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    oficina = get_object_or_404(Oficina, id=oficina_id)
    oficina.activo = False
    oficina.save(update_fields=['activo'])
    messages.success(request, 'Oficina archivada correctamente.')
    return redirect('configuracion_sistema')


@user_passes_test(es_administrador, login_url='/')
def archivar_llave(request, llave_id):
    """Marca una llave como inactiva (solo por POST) para retirarla de circulación sin perder historial."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    llave = get_object_or_404(Llave, id=llave_id)
    llave.activo = False
    llave.save(update_fields=['activo'])
    messages.success(request, 'Llave archivada correctamente.')
    return redirect('configuracion_sistema')


@user_passes_test(es_administrador, login_url='/')
def eliminar_autorizado(request, id):
    """Elimina un autorizado sin movimientos o lo archiva automáticamente si ya posee historial."""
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
    """Elimina un puesto de seguridad (requiere petición POST)."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    get_object_or_404(PuestoSeguridad, id=id).delete()
    messages.success(request, 'Puesto eliminado correctamente.')
    return redirect('configuracion_sistema')


@user_passes_test(es_administrador, login_url='/')
def eliminar_llave(request, id):
    """
    Intenta dar de baja una llave (requiere POST):
    - Si está actualmente 'En Uso', impide eliminarla.
    - Si tiene reportes asociados, impide eliminarla (comportamiento esperado por auditoría).
    - Si tiene movimientos históricos pero no reportes, la archiva (activo=False) para no borrar historial.
    - Si nunca tuvo uso ni reportes, la elimina físicamente.
    """
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    llave = get_object_or_404(Llave, id=id)
    if ReporteLlave.objects.filter(llave=llave).exists():
        messages.error(request, 'No se puede eliminar una llave con reportes asociados.')
        return redirect('configuracion_sistema')
    if llave.estado == 'En Uso':
        messages.error(request, 'No se puede eliminar una llave que está actualmente en uso.')
        return redirect('configuracion_sistema')
    if RegistroMovimiento.objects.filter(llave=llave).exists():
        llave.activo = False
        llave.save(update_fields=['activo'])
        messages.success(request, 'La llave se archivó para conservar su historial de movimientos.')
        return redirect('configuracion_sistema')
    try:
        llave.delete()
    except ProtectedError:
        messages.error(request, 'No se puede eliminar una llave con registros asociados.')
        return redirect('configuracion_sistema')
    messages.success(request, 'Llave eliminada correctamente.')
    return redirect('configuracion_sistema')
