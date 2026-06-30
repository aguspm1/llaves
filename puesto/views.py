# ==========================================
# 1. IMPORTACIONES
# ==========================================

import json
from xhtml2pdf import pisa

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

from .models import Llave, Autorizado, RegistroMovimiento, PuestoSeguridad
from .forms import RegistroUsuarioForm, AutorizadoForm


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


# ==========================================
# 3. VISTAS DE ADMINISTRACIÓN
# ==========================================

@user_passes_test(es_administrador, login_url='/')
def registrar_usuario(request):
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('dashboard')
    else:
        form = RegistroUsuarioForm()
    return render(request, 'puesto/registrar_usuario.html', {'form': form})

@user_passes_test(es_administrador, login_url='/')
def gestion_autorizados(request):
    autorizados = Autorizado.objects.filter(activo=True).order_by('nombre_completo')
    if request.method == 'POST':
        form = AutorizadoForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('gestion_autorizados')
    else:
        form = AutorizadoForm()
    return render(request, 'puesto/gestion_autorizados.html', {'autorizados': autorizados, 'form': form})

@user_passes_test(es_administrador, login_url='/')
def archivar_autorizado(request, autorizado_id):
    autorizado = get_object_or_404(Autorizado, id=autorizado_id)
    autorizado.activo = False
    autorizado.save()
    return redirect('gestion_autorizados')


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
        'disponibles': llaves.filter(estado='Disponible'),
        'en_uso': llaves.filter(estado='En Uso'),
        'puesto_actual': nombre_puesto,
    }
    return render(request, 'puesto/dashboard.html', contexto)

@csrf_exempt
def procesar_nfc(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            codigo = data.get('codigo_nfc')
            llave = Llave.objects.get(codigo_nfc=codigo)
            
            if llave.estado == 'Disponible':
                return JsonResponse({'status': 'success', 'action': 'retiro_pendiente', 'sector': llave.oficina.nombre})
            else:
                llave.estado = 'Disponible'
                llave.save()
                movimiento = RegistroMovimiento.objects.filter(llave=llave, fecha_devolucion__isnull=True).last()
                if movimiento:
                    movimiento.fecha_devolucion = timezone.now()
                    movimiento.agente_recibe = request.user if not request.user.is_anonymous else None
                    movimiento.save()
                return JsonResponse({'status': 'success', 'action': 'devolucion_completada', 'sector': llave.oficina.nombre})
        except Llave.DoesNotExist:
            return JsonResponse({'status': 'error', 'mensaje': 'Llave no reconocida'})
    return JsonResponse({'status': 'error', 'mensaje': 'Método no permitido'}, status=405)

@csrf_exempt
def confirmar_retiro(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            codigo = data.get('codigo_nfc')
            identificador = data.get('identificador')
            llave = Llave.objects.get(codigo_nfc=codigo)
            
            autorizado = Autorizado.objects.filter(legajo=identificador, activo=True).first() or \
                         Autorizado.objects.filter(dni=identificador, activo=True).first()
            
            if not autorizado:
                return JsonResponse({'status': 'error', 'mensaje': 'Autorizado no encontrado'})

            RegistroMovimiento.objects.create(llave=llave, autorizado=autorizado, agente_entrega=request.user)
            llave.estado = 'En Uso'
            llave.save()

            # --- LA CLAVE ESTÁ AQUÍ ---
            # Devolvemos 'es_maestranza' para que el JS sepa si dejar abierto el modal
            return JsonResponse({
                'status': 'success', 
                'es_maestranza': (autorizado.tipo == 'MAESTRANZA'),
                'mensaje': 'Retiro registrado'
            })
        except Exception as e:
            return JsonResponse({'status': 'error', 'mensaje': str(e)})
    return JsonResponse({'status': 'error'}, status=405)


# ==========================================
# 5. VISTAS DE REPORTES (PDF)
# ==========================================

@login_required(login_url='login')
def filtros_reporte(request):
    return render(request, 'puesto/filtros_reporte.html')

@login_required(login_url='login')
def exportar_historial_pdf(request):
    movimientos = RegistroMovimiento.objects.all().order_by('-fecha_retiro')
    inicio, fin = request.GET.get('fecha_inicio'), request.GET.get('fecha_fin')
    if inicio: movimientos = movimientos.filter(fecha_retiro__date__gte=parse_date(inicio))
    if fin: movimientos = movimientos.filter(fecha_retiro__date__lte=parse_date(fin))
        
    template = get_template('puesto/reporte_pdf.html')
    html = template.render({'movimientos': movimientos})
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="historial_llaves.pdf"'
    
    pisa_status = pisa.CreatePDF(html, dest=response, link_callback=link_callback)
    return response if not pisa_status.err else HttpResponse('Error al generar PDF')