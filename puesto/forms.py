from django import forms
from .models import Edificio, Oficina, PuestoSeguridad, Llave, Usuario, Autorizado

class RegistroUsuarioForm(forms.ModelForm):
    ROL_CHOICES = [
        ('AGENTE', 'Agente de Seguridad'),
        ('ADMIN', 'Administrativo'),
    ]
    rol = forms.ChoiceField(choices=ROL_CHOICES, label='Rol del Usuario', initial='AGENTE')

    class Meta:
        model = Usuario
        fields = ['rol', 'dni', 'first_name', 'last_name', 'legajo', 'turno']
        # Traducimos los campos nativos de Django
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
        # Los hacemos no requeridos en el HTML para poder ocultarlos con JS
        self.fields['turno'].required = False
        self.fields['legajo'].required = False

    def clean(self):
        cleaned_data = super().clean()
        rol = cleaned_data.get('rol')
        legajo = cleaned_data.get('legajo')
        turno = cleaned_data.get('turno')
        
        if rol == 'AGENTE':
            if not turno:
                self.add_error('turno', 'El turno es obligatorio para Agentes de Seguridad.')
            if not legajo:
                self.add_error('legajo', 'El legajo es obligatorio para Agentes de Seguridad.')
        else:
            cleaned_data['legajo'] = None
            cleaned_data['turno'] = None
            
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        
        # Solo seteamos la contraseña si es un usuario NUEVO (no tiene ID todavía)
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
            'nombre_completo': 'Nombre y Apellido',
            'tipo': 'Tipo de Vínculo',
            'oficina': 'Oficina (Solo para Personal)',
            'legajo': 'Número de Legajo',
            'dni': 'Número de DNI',
        }
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})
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
            if not oficina:
                self.add_error('oficina', 'Seleccione la oficina a la que pertenece el personal de oficina.')
            if not legajo:
                self.add_error('legajo', 'El legajo es obligatorio para personal de oficina.')
        elif tipo == 'MAESTRANZA':
            if not legajo:
                self.add_error('legajo', 'El legajo es obligatorio para maestranza.')
            cleaned_data['oficina'] = None
        elif tipo == 'EXTERNO':
            if not dni:
                self.add_error('dni', 'El DNI es obligatorio para contratados externos.')
            cleaned_data['legajo'] = None
            cleaned_data['oficina'] = None
            cleaned_data['dni'] = dni

        if tipo != 'EXTERNO':
            cleaned_data['dni'] = None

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