from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import Usuario, Autorizado

class RegistroUsuarioForm(forms.ModelForm):
    class Meta:
        model = Usuario
        # Asegurate de incluir 'turno' aquí
        fields = ['dni', 'first_name', 'last_name', 'turno'] 
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

class AutorizadoForm(forms.ModelForm):
    class Meta:
        model = Autorizado
        fields = ['nombre_completo', 'oficina', 'tipo', 'legajo', 'dni']
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})