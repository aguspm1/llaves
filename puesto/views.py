# ==========================================
# 1. IMPORTACIONES
# ==========================================

import json
import csv
from xhtml2pdf import pisa
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from django.conf import settings
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test, login_required
from django.views.decorators.csrf import csrf_exempt

from django.template.loader import get_template
from django.contrib.staticfiles import finders

from .models import Llave, Autorizado, RegistroMovimiento, PuestoSeguridad, Oficina, Edificio, Usuario
from .forms import RegistroUsuarioForm, AutorizadoForm, EdificioForm, OficinaForm, PuestoForm, LlaveForm


# ==========================================
# 2. FUNCIONES AUXILIARES
# ==========================================

def es_administrador(user):
    return user.is_authenticated and user.es_admin

def link_callback(uri, rel):
    if uri.startswith(settings.STATIC_URL):
        relative_path = uri.replace(settings.STATIC_URL, '')
        match = finders.find(relative_path)
        if match:
            return match
    return uri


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

@user_passes_test(es_administrador, login_url='/')
def registrar_usuario(request):
    # Traemos solo a los usuarios activos
    usuarios = Usuario.objects.filter(is_active=True).order_by('last_name')
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Usuario creado correctamente.')
            return redirect('registrar_usuario')
    else:
        form = RegistroUsuarioForm()
    return render(request, 'puesto/registrar_usuario.html', {'form': form, 'usuarios': usuarios})

@user_passes_test(es_administrador, login_url='/')
def editar_usuario(request, id):
    registro = get_object_or_404(Usuario, id=id)
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            messages.success(request, 'Usuario actualizado correctamente.')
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
        'url_volver': 'registrar_usuario'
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
    if request.method == 'POST':
        puesto_id = request.POST.get('puesto_id')
        if puesto_id:
            request.session['puesto_id'] = puesto_id
            return redirect('dashboard')
    puestos = PuestoSeguridad.objects.all()
    return render(request, 'puesto/seleccionar_puesto.html', {'puestos': puestos})

@login_required(login_url='login')
def dashboard_guardia(request):
    usuario = request.user
    if usuario.es_admin:
        llaves = Llave.objects.all()
        nombre_puesto = "Vista Global (Admin)"
    else:
        puesto_id = request.session.get('puesto_id')
        if not puesto_id:
            return redirect('seleccionar_puesto')
        puesto = get_object_or_404(PuestoSeguridad, id=puesto_id)
        llaves = Llave.objects.filter(oficina__edificio=puesto.edificio)
        nombre_puesto = f"{puesto.nombre} - {puesto.edificio.nombre}"

    contexto = {
        'disponibles': llaves.filter(estado='Disponible').order_by('oficina__nombre'),
        'en_uso': llaves.filter(estado='En Uso'),
        'puesto_actual': nombre_puesto,
    }
    return render(request, 'puesto/dashboard.html', contexto)

@csrf_exempt
def procesar_nfc(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'mensaje': 'Sesión no iniciada'}, status=403)
    if request.method == 'POST':
        data, error_response = leer_json_request(request)
        if error_response is not None: return error_response

        try:
            codigo = (data.get('codigo_nfc') or '').strip()
            if not codigo: return JsonResponse({'status': 'error', 'mensaje': 'Ingrese un código NFC válido'}, status=400)
            llave = Llave.objects.get(codigo_nfc=codigo)
            
            # NUEVO: Bloquear si la llave es de otro edificio y no es admin
            if not request.user.es_admin:
                puesto_id = request.session.get('puesto_id')
                puesto = PuestoSeguridad.objects.filter(id=puesto_id).first()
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

    if not identificador:
        return JsonResponse({'status': 'error', 'mensaje': 'Ingrese un legajo o DNI'})

    autorizado = Autorizado.objects.filter(legajo=identificador, activo=True).first() or \
                 Autorizado.objects.filter(dni=identificador, activo=True).first()

    if not autorizado:
        return JsonResponse({'status': 'error', 'mensaje': 'No existe un autorizado activo con ese legajo/DNI'})

    # NUEVO: Validar oficina directamente al buscar (Mejora la experiencia del guardia)
    if codigo_llave and autorizado.tipo != 'MAESTRANZA':
        llave = Llave.objects.filter(codigo_nfc=codigo_llave).first()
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
        data, error_response = leer_json_request(request)
        if error_response is not None: return error_response

        try:
            codigo = (data.get('codigo_nfc') or '').strip()
            autorizado_id = data.get('autorizado_id')
            identificador = data.get('identificador')
            llave = Llave.objects.get(codigo_nfc=codigo)

            # NUEVO: Bloqueo de edificio por seguridad
            if not request.user.es_admin:
                puesto_id = request.session.get('puesto_id')
                puesto = PuestoSeguridad.objects.filter(id=puesto_id).first()
                if puesto and llave.oficina.edificio_id != puesto.edificio_id:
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
                    movimiento.fecha_devolucion = timezone.now()
                    movimiento.agente_recibe = request.user
                    movimiento.autorizado_devolucion = autorizado 
                    movimiento.save()
                    llave.estado = 'Disponible'
                    llave.save()
                    return JsonResponse({'status': 'success', 'es_maestranza': (autorizado.tipo == 'MAESTRANZA'), 'autorizado_nombre': autorizado.nombre_completo, 'mensaje': 'Devolución confirmada'})
                return JsonResponse({'status': 'error', 'mensaje': 'No hay retiro previo activo'})

            # NUEVO: Bloqueo estricto por oficina (Soluciona el bug de retiro)
            if autorizado.tipo != 'MAESTRANZA':
                if autorizado.oficina_id != llave.oficina_id:
                    return JsonResponse({
                        'status': 'error',
                        'mensaje': f'{autorizado.nombre_completo} pertenece a otra oficina y no puede retirar esta llave.'
                    })

            RegistroMovimiento.objects.create(llave=llave, autorizado=autorizado, agente_entrega=request.user)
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
        'llave__oficina', 'autorizado', 'agente_entrega', 'agente_recibe', 'autorizado_devolucion'
    ).order_by('-fecha_retiro')

    if not request.user.es_admin:
        puesto_id = request.session.get('puesto_id')
        puesto = get_object_or_404(PuestoSeguridad, id=puesto_id)
        movimientos = movimientos.filter(llave__oficina__edificio=puesto.edificio)
        nombre_edificio = puesto.edificio.nombre
        nombre_puesto = puesto.nombre
    else:
        nombre_edificio = "Vista Global (Todos los Edificios)"
        nombre_puesto = "Administración Central"    
    # 1. Captura de filtros de Fecha
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: 
        movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: 
        movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))

    # 2. Captura de nuevos filtros por Texto
    oficina = request.GET.get('oficina', '').strip()
    retiro = request.GET.get('retiro', '').strip()
    devolucion = request.GET.get('devolucion', '').strip()
    entrega = request.GET.get('agente_entrega', '').strip()
    recibe = request.GET.get('agente_recibe', '').strip()

    # 3. Aplicación de filtros dinámicos parciales e insensibles a mayúsculas
    if oficina:
        movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)
    
    if retiro:
        movimientos = movimientos.filter(autorizado__nombre_completo__icontains=retiro)
        
    if devolucion:
        movimientos = movimientos.filter(autorizado_devolucion__nombre_completo__icontains=devolucion)
        
    if entrega:
        from django.db.models import Q
        # Filtra si coincide el nombre O el apellido del guardia que entregó
        movimientos = movimientos.filter(
            Q(agente_entrega__first_name__icontains=entrega) | 
            Q(agente_entrega__last_name__icontains=entrega)
        )
        
    if recibe:
        from django.db.models import Q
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
        'retiro': retiro,
        'devolucion': devolucion,
        'agente_entrega': entrega,
        'agente_recibe': recibe,
        'nombre_edificio': nombre_edificio,
        'nombre_puesto': nombre_puesto,
    }
    return render(request, 'puesto/historial.html', contexto)

@user_passes_test(es_administrador, login_url='/')
def exportar_historial_pdf(request):
    # 1. Base de la consulta optimizada
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina', 'autorizado', 'agente_entrega', 'agente_recibe', 'autorizado_devolucion'
    ).order_by('-fecha_retiro')

    # 2. Captura de filtros de Fecha
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
        
    # 3. Captura de filtros de Texto
    oficina = request.GET.get('oficina', '').strip()
    retiro = request.GET.get('retiro', '').strip()
    devolucion = request.GET.get('devolucion', '').strip()
    entrega = request.GET.get('agente_entrega', '').strip()
    recibe = request.GET.get('agente_recibe', '').strip()

    # 4. Aplicación de los mismos filtros acumulativos
    if oficina:
        movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)
    if retiro:
        movimientos = movimientos.filter(autorizado__nombre_completo__icontains=retiro)
    if devolucion:
        movimientos = movimientos.filter(autorizado_devolucion__nombre_completo__icontains=devolucion)
    if entrega:
        from django.db.models import Q
        movimientos = movimientos.filter(
            Q(agente_entrega__first_name__icontains=entrega) | Q(agente_entrega__last_name__icontains=entrega)
        )
    if recibe:
        from django.db.models import Q
        movimientos = movimientos.filter(
            Q(agente_recibe__first_name__icontains=recibe) | Q(agente_recibe__last_name__icontains=recibe)
        )

    # ==========================================
    # NUEVO: Encabezados estéticos para el PDF
    # ==========================================
    nombre_edificio = "Vista Global (Todos los Edificios)"
    nombre_puesto = "Administración Central"

    # 5. Renderizado y descarga del documento
    template = get_template('puesto/reporte_pdf.html')
    
    # NUEVO: Sumamos las variables al contexto del render
    html = template.render({
        'movimientos': movimientos,
        'nombre_edificio': nombre_edificio,
        'nombre_puesto': nombre_puesto
    })
    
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

    contexto = {
        'form_edificio': form_edificio,
        'form_oficina': form_oficina,
        'form_puesto': form_puesto,
        'form_llave': form_llave,
        'form_autorizado': form_autorizado,
        'oficinas': Oficina.objects.all().select_related('edificio'),
        'llaves': Llave.objects.all().select_related('oficina'),
        'autorizados': Autorizado.objects.filter(activo=True).order_by('nombre_completo'),
        'edificios': Edificio.objects.all().order_by('nombre'),
        'puestos': PuestoSeguridad.objects.select_related('edificio').all().order_by('nombre'),
        'maestranzas': Autorizado.objects.filter(tipo='MAESTRANZA', activo=True).order_by('nombre_completo'),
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
def eliminar_autorizado(request, id):
    get_object_or_404(Autorizado, id=id).delete()
    messages.success(request, 'Personal eliminado correctamente.')
    return redirect('configuracion_sistema')

@user_passes_test(es_administrador, login_url='/')
def eliminar_puesto(request, id):
    get_object_or_404(PuestoSeguridad, id=id).delete()
    messages.success(request, 'Puesto eliminado correctamente.')
    return redirect('configuracion_sistema')

@user_passes_test(es_administrador, login_url='/')
def eliminar_llave(request, id):
    get_object_or_404(Llave, id=id).delete()
    messages.success(request, 'Llave eliminada correctamente.')
    return redirect('configuracion_sistema')

@user_passes_test(es_administrador, login_url='/')
def exportar_historial_csv(request):
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina', 'autorizado', 'agente_entrega', 'agente_recibe', 'autorizado_devolucion'
    ).order_by('-fecha_retiro')

    # Replicar filtros
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
    
    oficina = request.GET.get('oficina', '').strip()
    if oficina: movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)
    # (Podés sumar el resto de los filtros de texto aquí si querés que Excel también los respete)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="historial_llaves.csv"'
    
    # Esto asegura que Excel lea las tildes y las "ñ" correctamente (Formato UTF-8 con BOM)
    response.write(u'\ufeff'.encode('utf8')) 
    
    writer = csv.writer(response, delimiter=';') # Separador por punto y coma
    writer.writerow(['Oficina', 'Retiró (Autorizado)', 'Legajo/DNI Retiro', 'Fecha Retiro', 'Agente Entrega', 'Devolvió (Autorizado)', 'Legajo/DNI Devolución', 'Fecha Devolución', 'Agente Recibe'])

    for mov in movimientos:
        f_ret = mov.fecha_retiro.strftime('%d/%m/%Y %H:%M') if mov.fecha_retiro else ''
        f_dev = mov.fecha_devolucion.strftime('%d/%m/%Y %H:%M') if mov.fecha_devolucion else 'EN USO'
        
        leg_ret = mov.autorizado.legajo or mov.autorizado.dni or '-'
        
        if mov.autorizado_devolucion:
            dev_nom = mov.autorizado_devolucion.nombre_completo
            dev_leg = mov.autorizado_devolucion.legajo or mov.autorizado_devolucion.dni or '-'
        else:
            dev_nom = 'EN USO'
            dev_leg = '-'
            
        ag_ent = f"{mov.agente_entrega.first_name} {mov.agente_entrega.last_name}" if mov.agente_entrega else '-'
        ag_rec = f"{mov.agente_recibe.first_name} {mov.agente_recibe.last_name}" if mov.agente_recibe else '-'

        writer.writerow([
            mov.llave.oficina.nombre,
            mov.autorizado.nombre_completo, leg_ret, f_ret, ag_ent,
            dev_nom, dev_leg, f_dev, ag_rec
        ])

    return response

@user_passes_test(es_administrador, login_url='/')
def exportar_historial_excel(request):
    # 1. Consulta base y filtros (Igual que antes)
    movimientos = RegistroMovimiento.objects.select_related(
        'llave__oficina', 'autorizado', 'agente_entrega', 'agente_recibe', 'autorizado_devolucion'
    ).order_by('-fecha_retiro')

    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
    
    oficina = request.GET.get('oficina', '').strip()
    if oficina: movimientos = movimientos.filter(llave__oficina__nombre__icontains=oficina)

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
        'Oficina', 'Retiró (Autorizado)', 'Legajo/DNI Retiro', 'Fecha Retiro', 'Agente Entrega', 
        'Devolvió (Autorizado)', 'Legajo/DNI Devol.', 'Fecha Devolución', 'Agente Recibe'
    ]
    ws.append(cabeceras)

    for celda in ws[1]:
        celda.font = fuente_cabecera
        celda.fill = fondo_cabecera
        celda.alignment = alineacion_centro

    # 5. Escribir los datos fila por fila
    for mov in movimientos:
        f_ret = mov.fecha_retiro.strftime('%d/%m/%Y %H:%M') if mov.fecha_retiro else ''
        f_dev = mov.fecha_devolucion.strftime('%d/%m/%Y %H:%M') if mov.fecha_devolucion else 'EN USO'
        leg_ret = mov.autorizado.legajo or mov.autorizado.dni or '-'
        
        if mov.autorizado_devolucion:
            dev_nom = mov.autorizado_devolucion.nombre_completo
            dev_leg = mov.autorizado_devolucion.legajo or mov.autorizado_devolucion.dni or '-'
        else:
            dev_nom = 'EN USO'
            dev_leg = '-'
            
        ag_ent = f"{mov.agente_entrega.first_name} {mov.agente_entrega.last_name}" if mov.agente_entrega else '-'
        ag_rec = f"{mov.agente_recibe.first_name} {mov.agente_recibe.last_name}" if mov.agente_recibe else '-'

        fila = [
            mov.llave.oficina.nombre, mov.autorizado.nombre_completo, leg_ret, 
            f_ret, ag_ent, dev_nom, dev_leg, f_dev, ag_rec
        ]
        ws.append(fila)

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