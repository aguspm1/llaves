from django import forms
from django.db.models import Q

from .models import (
    Auto,
    ActaHallazgo,
    Autorizado,
    Chofer,
    Edificio,
    Llave,
    Oficina,
    PuestoSeguridad,
    Usuario,
)


class RegistroUsuarioForm(forms.ModelForm):
    ROL_CHOICES = [
        ('AGENTE', 'Agente de Seguridad '),
        ('AGENTE_CONTRATADO', 'Agente de Seguridad (Contratado)'),
        ('ADMIN', 'División Administrativa'),
    ]
    rol = forms.ChoiceField(
        choices=ROL_CHOICES, label='Rol del personal', initial='AGENTE'
    )

    class Meta:
        model = Usuario
        fields = [
            'rol',
            'nivel_jerarquico',
            'departamento',
            'division',
            'dni',
            'first_name',
            'last_name',
            'legajo',
            'turno',
        ]
        labels = {
            'nivel_jerarquico': 'Cargo jerárquico',
            'departamento': 'Departamento',
            'division': 'División / equipo a cargo',
            'dni': 'Número de DNI',
            'first_name': 'Nombre',
            'last_name': 'Apellido',
            'legajo': 'Número de Legajo',
            'turno': 'Turno de Guardia',
        }
        error_messages = {
            'dni': {'unique': 'Ya existe un usuario con este DNI.'},
            'legajo': {'unique': 'Ya existe un usuario con este número de legajo.'},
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
        nivel_jerarquico = cleaned_data.get('nivel_jerarquico')
        departamento = cleaned_data.get('departamento')
        division = cleaned_data.get('division')

        if rol in ['AGENTE', 'AGENTE_CONTRATADO']:
            requiere_turno = nivel_jerarquico in ['JEFE_DIVISION', 'AGENTE']
            if requiere_turno and not turno:
                self.add_error(
                    'turno', 'El turno es obligatorio para Agentes de Seguridad.'
                )
            elif not requiere_turno:
                cleaned_data['turno'] = None

            # Si es de planta, exigimos el legajo
            if rol == 'AGENTE' and not legajo:
                self.add_error(
                    'legajo', 'El legajo es obligatorio para agentes de planta.'
                )

            # Si es contratado, blanqueamos el legajo para que no se guarde basura
            if rol == 'AGENTE_CONTRATADO':
                cleaned_data['legajo'] = None

            if nivel_jerarquico == 'SUBDIRECTOR':
                cleaned_data['departamento'] = ''
                cleaned_data['division'] = ''
            elif nivel_jerarquico == 'JEFE_DEPARTAMENTO':
                if not departamento:
                    self.add_error(
                        'departamento', 'Seleccione el departamento a cargo.'
                    )
                cleaned_data['division'] = ''
            elif nivel_jerarquico in ['JEFE_DIVISION', 'AGENTE']:
                if not division:
                    self.add_error(
                        'division',
                        'Seleccione la división o equipo al que pertenece.',
                    )
                cleaned_data['departamento'] = Usuario.DIVISION_DEPARTAMENTO.get(
                    division, ''
                )
        else:
            cleaned_data['legajo'] = None
            cleaned_data['turno'] = None
            cleaned_data['nivel_jerarquico'] = 'AGENTE'
            cleaned_data['departamento'] = ''
            cleaned_data['division'] = ''

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(user.dni)
        user.es_admin = self.cleaned_data.get('rol') == 'ADMIN'
        user.is_staff = user.es_admin
        if commit:
            user.save()
        return user


class AutorizadoForm(forms.ModelForm):
    class Meta:
        model = Autorizado
        fields = [
            'nombre_completo',
            'tipo',
            'oficina',
            'legajo',
            'dni',
            'es_chofer',
            'destino_libre',
        ]
        labels = {
            'nombre_completo': 'Nombre y Apellido',
            'tipo': 'Tipo de Vínculo',
            'oficina': 'Oficina',
            'legajo': 'Número de Legajo',
            'dni': 'Número de DNI',
            'es_chofer': 'También está habilitado como chofer',
            'destino_libre': 'Puede viajar con destino libre',
        }
        help_texts = {
            'oficina': (
                'Opcional para personal de oficina. Si no se asigna una oficina, '
                'no tendrá restricción por oficina; sigue aplicando la cobertura '
                'del puesto de guardia.'
            ),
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
            if not legajo:
                self.add_error(
                    'legajo', 'El legajo es obligatorio para el personal.'
                )
            cleaned_data['dni'] = None
        elif tipo == 'MAESTRANZA':
            if not legajo:
                self.add_error(
                    'legajo', 'El legajo es obligatorio para maestranza.'
                )
            cleaned_data['oficina'] = None
            cleaned_data['dni'] = None
        elif tipo == 'EXTERNO':
            if not oficina and not cleaned_data.get('es_chofer'):
                self.add_error(
                    'oficina', 'Seleccione la oficina para el contratado.'
                )
            if not dni:
                self.add_error(
                    'dni', 'El DNI es obligatorio para contratados externos.'
                )
            cleaned_data['legajo'] = None

        if not cleaned_data.get('es_chofer'):
            cleaned_data['destino_libre'] = False

        return cleaned_data

    def save(self, commit=True):
        autorizado = super().save(commit=False)
        autorizado.acceso_todas_las_oficinas = (
            autorizado.tipo == 'PERSONAL' and autorizado.oficina is None
        )
        if commit:
            autorizado.save()
            self.save_m2m()
        if not commit:
            return autorizado

        if autorizado.es_chofer:
            Chofer.objects.update_or_create(
                autorizado=autorizado,
                defaults={
                    'nombre_completo': autorizado.nombre_completo,
                    'destino_libre': autorizado.destino_libre,
                    'activo': autorizado.activo,
                },
            )
        else:
            Chofer.objects.filter(autorizado=autorizado).update(
                activo=autorizado.activo
            )
        return autorizado


class DatosUsuarioBicicleteroForm(forms.Form):
    nombre = forms.CharField(max_length=100, label='Nombre')
    apellido = forms.CharField(max_length=100, label='Apellido')
    dni = forms.CharField(max_length=20, label='DNI')
    es_personal = forms.TypedChoiceField(
        label='¿Es personal de la biblioteca?',
        choices=[(True, 'Sí'), (False, 'No')],
        coerce=lambda value: value == 'True',
    )
    sector = forms.CharField(max_length=150, label='Sector', required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get('es_personal')
            and not cleaned_data.get('sector', '').strip()
        ):
            self.add_error(
                'sector', 'Indique el sector para personal de la biblioteca.'
            )
        return cleaned_data


class EntregaBicicleteroForm(DatosUsuarioBicicleteroForm):
    numero = forms.TypedChoiceField(
        label='Número',
        coerce=int,
    )

    def __init__(self, *args, numeros_disponibles=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['numero'].choices = [
            (numero, str(numero)) for numero in (numeros_disponibles or [])
        ]
        self.order_fields(
            ['numero', 'nombre', 'apellido', 'dni', 'es_personal', 'sector']
        )


class AutoAutomotorForm(forms.ModelForm):
    class Meta:
        model = Auto
        fields = ['marca', 'modelo', 'patente']
        labels = {
            'marca': 'Marca',
            'modelo': 'Modelo',
            'patente': 'Patente',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})
            field.required = True


class SalidaAutomotorForm(forms.Form):
    chofer = forms.ModelChoiceField(
        queryset=Chofer.objects.none(),
        label='Chofer',
        empty_label='Seleccione un chofer',
    )
    destino = forms.CharField(
        max_length=250, label='Destino', required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['chofer'].queryset = (
            Chofer.objects.filter(activo=True)
            .filter(
                Q(autorizado__isnull=True)
                | Q(autorizado__es_chofer=True, autorizado__activo=True)
            )
            .select_related('autorizado')
            .order_by('nombre_completo')
        )
        self.fields['chofer'].widget.attrs.update({
            'class': 'input-formulario',
            'id': 'id_chofer_salida',
        })
        self.fields['destino'].widget.attrs.update(
            {'class': 'input-formulario'}
        )

    def clean(self):
        cleaned_data = super().clean()
        chofer = cleaned_data.get('chofer')
        destino = (cleaned_data.get('destino') or '').strip()
        destino_libre = (
            chofer.autorizado.destino_libre
            if chofer and chofer.autorizado_id
            else chofer.destino_libre
            if chofer
            else False
        )
        if chofer and destino_libre:
            cleaned_data['destino'] = ''
        elif chofer and not destino:
            self.add_error(
                'destino', 'El destino es obligatorio para este chofer.'
            )
        else:
            cleaned_data['destino'] = destino
        return cleaned_data


class DevolucionAutomotorForm(forms.Form):
    chofer = forms.ModelChoiceField(
        queryset=Chofer.objects.none(),
        label='Chofer que devuelve',
        empty_label='Seleccione un chofer',
    )
    llave_devuelta = forms.TypedChoiceField(
        label='¿Se entregó la llave del auto?',
        choices=[('', 'Seleccione'), ('True', 'Sí'), ('False', 'No')],
        coerce=lambda value: value == 'True',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['chofer'].queryset = Chofer.objects.filter(
            activo=True
        ).order_by('nombre_completo')
        self.fields['chofer'].widget.attrs.update({
            'class': 'input-formulario',
            'id': 'id_chofer_devolucion',
        })
        self.fields['llave_devuelta'].widget.attrs.update({
            'class': 'input-formulario',
        })


class EdificioForm(forms.ModelForm):
    class Meta:
        model = Edificio
        fields = ['nombre']
        labels = {'nombre': 'Nombre del Edificio'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nombre'].widget.attrs.update(
            {'class': 'input-formulario'}
        )


class OficinaForm(forms.ModelForm):
    class Meta:
        model = Oficina
        fields = ['nombre', 'piso', 'edificio']
        labels = {
            'nombre': 'Nombre de la Oficina',
            'piso': 'Piso',
            'edificio': 'Edificio',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})


class PuestoForm(forms.ModelForm):
    class Meta:
        model = PuestoSeguridad
        fields = [
            'nombre',
            'edificio',
            'edificios_adicionales',
            'modulo_llaves',
            'modulo_bicicletero',
            'modulo_automotor',
        ]
        labels = {
            'nombre': 'Nombre del Puesto',
            'edificio': 'Edificio principal',
            'edificios_adicionales': 'Otros edificios que atiende este puesto',
            'modulo_llaves': 'Tablero de Llaves',
            'modulo_bicicletero': 'Bicicletero',
            'modulo_automotor': 'Control Automotor',
        }
        help_texts = {
            'edificios_adicionales': (
                'Opcional. Seleccioná otros edificios cuyas oficinas operan'
                ' desde este puesto.'
            ),
            'modulo_llaves': (
                'Habilita la consulta y entrega/devolución de llaves.'
            ),
            'modulo_bicicletero': (
                'Habilita las operaciones del bicicletero.'
            ),
            'modulo_automotor': (
                'Habilita las operaciones del control automotor.'
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})


class LlaveForm(forms.ModelForm):
    class Meta:
        model = Llave
        fields = ['codigo_nfc', 'oficina', 'tiene_copia']
        labels = {
            'codigo_nfc': 'Código de la llave',
            'oficina': 'Oficina a la que pertenece',
            'tiene_copia': 'Tiene copia en tablero (4.º piso)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})


class ActaHallazgoForm(forms.ModelForm):
    class Meta:
        model = ActaHallazgo
        fields = ['fecha_hallazgo', 'descripcion', 'lugar']
        labels = {
            'fecha_hallazgo': 'Fecha y hora en que se encontró',
            'descripcion': 'Descripción del objeto',
            'lugar': 'Lugar donde se encontró',
        }
        widgets = {
            'fecha_hallazgo': forms.DateTimeInput(
                attrs={'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
            'descripcion': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha_hallazgo'].input_formats = ['%Y-%m-%dT%H:%M']
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})


class EntregaObjetoHallazgoForm(forms.Form):
    receptor_nombre = forms.CharField(
        max_length=150, label='Nombre y apellido de quien retira'
    )
    receptor_dni = forms.CharField(max_length=20, label='DNI de quien retira')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean_receptor_nombre(self):
        return self.cleaned_data['receptor_nombre'].strip()

    def clean_receptor_dni(self):
        return self.cleaned_data['receptor_dni'].strip()