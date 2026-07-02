from django import forms
from .models import Edificio, Oficina, PuestoSeguridad, Llave, Usuario, Autorizado

class RegistroUsuarioForm(forms.ModelForm):
    ROL_CHOICES = [
        ('AGENTE', 'Agente de Seguridad '),
        ('AGENTE_CONTRATADO', 'Agente de Seguridad (Contratado)'),
        ('ADMIN', 'División Administrativa'),
    ]
    rol = forms.ChoiceField(choices=ROL_CHOICES, label='Rol del Usuario', initial='AGENTE')

    class Meta:
        model = Usuario
        fields = ['rol', 'dni', 'first_name', 'last_name', 'legajo', 'turno']
        labels = {
            'dni': 'Número de DNI',
            'first_name': 'Nombre',
            'last_name': 'Apellido',
            'legajo': 'Número de Legajo',
            'turno': 'Turno de Guardia',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})
            
        self.fields['dni'].widget.attrs.update({'maxlength': '8'})
        self.fields['legajo'].widget.attrs.update({'maxlength': '6'})
        
        self.fields['turno'].required = False
        self.fields['legajo'].required = False

    def clean(self):
        cleaned_data = super().clean()
        rol = cleaned_data.get('rol')
        legajo = cleaned_data.get('legajo')
        turno = cleaned_data.get('turno')
        
        if rol in ['AGENTE', 'AGENTE_CONTRATADO']:
            if not turno:
                self.add_error('turno', 'El turno es obligatorio para Agentes de Seguridad.')
            
            # Si es de planta, exigimos el legajo
            if rol == 'AGENTE' and not legajo:
                self.add_error('legajo', 'El legajo es obligatorio para agentes de planta.')
            
            # Si es contratado, blanqueamos el legajo para que no se guarde basura
            if rol == 'AGENTE_CONTRATADO':
                cleaned_data['legajo'] = None
        else:
            cleaned_data['legajo'] = None
            cleaned_data['turno'] = None
            
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        if not user.pk:
            user.set_password(user.dni)
        user.es_admin = (self.cleaned_data.get('rol') == 'ADMIN')
        user.is_staff = user.es_admin
        if commit:
            user.save()
        return user

class AutorizadoForm(forms.ModelForm):
    class Meta:
        model = Autorizado
        fields = ['nombre_completo', 'tipo', 'oficina', 'legajo', 'dni']
        labels = {
            'nombre_completo': 'Nombre y Apellido', 'tipo': 'Tipo de Vínculo',
            'oficina': 'Oficina', 'legajo': 'Número de Legajo', 'dni': 'Número de DNI',
        }
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})
            
        # Limitamos los caracteres
        self.fields['dni'].widget.attrs.update({'maxlength': '8'})
        self.fields['legajo'].widget.attrs.update({'maxlength': '6'})
        
        self.fields['oficina'].required = False
        self.fields['legajo'].required = False
        self.fields['dni'].required = False

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get('tipo')
        oficina = cleaned_data.get('oficina')
        legajo = cleaned_data.get('legajo')
        dni = cleaned_data.get('dni')

        if tipo == 'PERSONAL':
            if not oficina: self.add_error('oficina', 'Seleccione la oficina a la que pertenece.')
            if not legajo: self.add_error('legajo', 'El legajo es obligatorio para el personal.')
            cleaned_data['dni'] = None
        elif tipo == 'MAESTRANZA':
            if not legajo: self.add_error('legajo', 'El legajo es obligatorio para maestranza.')
            cleaned_data['oficina'] = None
            cleaned_data['dni'] = None
        elif tipo == 'EXTERNO':
            if not oficina: self.add_error('oficina', 'Seleccione la oficina para el contratado.')
            if not dni: self.add_error('dni', 'El DNI es obligatorio para contratados externos.')
            cleaned_data['legajo'] = None

        return cleaned_data
    

class EdificioForm(forms.ModelForm):
    class Meta:
        model = Edificio
        fields = ['nombre']
        labels = {'nombre': 'Nombre del Edificio'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nombre'].widget.attrs.update({'class': 'input-formulario'})

class OficinaForm(forms.ModelForm):
    class Meta:
        model = Oficina
        fields = ['nombre', 'edificio']
        labels = {'nombre': 'Nombre de la Oficina', 'edificio': 'Edificio'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

class PuestoForm(forms.ModelForm):
    class Meta:
        model = PuestoSeguridad
        fields = ['nombre', 'edificio']
        labels = {'nombre': 'Nombre del Puesto', 'edificio': 'Edificio'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

class LlaveForm(forms.ModelForm):
    class Meta:
        model = Llave
        fields = ['codigo_nfc', 'oficina']
        labels = {'codigo_nfc': 'Código NFC (Escanee la tarjeta)', 'oficina': 'Oficina a la que pertenece'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})