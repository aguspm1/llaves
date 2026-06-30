from django import forms
from .models import Usuario, Autorizado

class RegistroUsuarioForm(forms.ModelForm):
    ROL_CHOICES = [
        ('AGENTE', 'Agente de Seguridad'),
        ('ADMIN', 'Administrativo'),
    ]
    rol = forms.ChoiceField(choices=ROL_CHOICES, label='Rol', initial='AGENTE')

    class Meta:
        model = Usuario
        fields = ['dni', 'first_name', 'last_name', 'legajo', 'turno']

    field_order = ['rol', 'dni', 'first_name', 'last_name', 'legajo', 'turno']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean(self):
        cleaned_data = super().clean()
        rol = cleaned_data.get('rol')
        legajo = cleaned_data.get('legajo')
        # El legajo solo es obligatorio para Agentes de Seguridad
        if rol == 'AGENTE' and not legajo:
            self.add_error('legajo', 'El legajo es obligatorio para Agentes de Seguridad.')
        return cleaned_data

    def save(self, commit=True):
        # El DNI es la contraseña por defecto para los nuevos usuarios
        user = super().save(commit=False)
        user.set_password(user.dni)
        user.es_admin = (self.cleaned_data.get('rol') == 'ADMIN')
        user.is_staff = user.es_admin  # Permite también entrar al panel /admin/ de Django
        if commit:
            user.save()
        return user

class AutorizadoForm(forms.ModelForm):
    class Meta:
        model = Autorizado
        fields = ['nombre_completo', 'tipo', 'oficina', 'legajo', 'dni']
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['oficina'].help_text = 'Obligatorio para Personal de Oficina. Maestranza/Externo puede dejarse en blanco.'
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get('tipo')
        oficina = cleaned_data.get('oficina')
        if tipo == 'PERSONAL' and not oficina:
            self.add_error('oficina', 'El personal de oficina debe tener una oficina asignada.')
        return cleaned_data