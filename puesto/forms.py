import json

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
    RegistroFaja,
    RegistroVisita,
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
            'dni',
            'first_name',
            'last_name',
            'legajo',
            'turno',
        ]
        labels = {
            'nivel_jerarquico': 'Cargo jerárquico',
            'departamento': 'Área / equipo al que pertenece',
            'dni': 'Número de DNI',
            'first_name': 'Nombre',
            'last_name': 'Apellido',
            'legajo': 'Número de Legajo',
            'turno': 'Turno de guardia',
        }
        error_messages = {
            'dni': {'unique': 'Ya existe un usuario con este DNI.'},
            'legajo': {'unique': 'Ya existe un usuario con este número de legajo.'},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        nivel_jerarquico = (
            self.data.get(self.add_prefix('nivel_jerarquico'))
            or self.initial.get('nivel_jerarquico')
            or self.instance.nivel_jerarquico
        )
        self.fields['departamento'].label = (
            'Departamento a cargo'
            if nivel_jerarquico == 'JEFE_DEPARTAMENTO'
            else 'Área / equipo al que pertenece'
        )
        self.fields['turno'].widget.attrs['data-turnos-por-departamento'] = json.dumps(
            Usuario.DEPARTAMENTO_TURNOS
        )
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

        if rol in ['AGENTE', 'AGENTE_CONTRATADO']:
            requiere_turno = nivel_jerarquico in ['JEFE_DIVISION', 'AGENTE']
            if requiere_turno and not turno:
                self.add_error(
                    'turno', 'El turno es obligatorio para Agentes de Seguridad.'
                )
            elif (
                requiere_turno
                and departamento
                and turno not in Usuario.DEPARTAMENTO_TURNOS.get(
                    departamento, ()
                )
            ):
                self.add_error(
                    'turno', 'Seleccione un turno correspondiente al área elegida.'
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
            elif nivel_jerarquico == 'JEFE_DEPARTAMENTO':
                if not departamento:
                    self.add_error(
                        'departamento', 'Seleccione el departamento a cargo.'
                    )
            elif nivel_jerarquico in ['JEFE_DIVISION', 'AGENTE']:
                if not departamento:
                    self.add_error(
                        'departamento',
                        'Seleccione el área o equipo al que pertenece.',
                    )
        else:
            cleaned_data['legajo'] = None
            cleaned_data['turno'] = None
            cleaned_data['nivel_jerarquico'] = 'AGENTE'
            cleaned_data['departamento'] = ''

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
    es_maestranza = forms.BooleanField(
        required=False,
        label='Es personal de Maestranza',
    )

    class Meta:
        model = Autorizado
        fields = [
            'nombre_completo',
            'tipo',
            'oficina',
            'legajo',
            'dni',
            'es_maestranza',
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
            'es_maestranza': (
                'Permite el acceso a llaves de todas las oficinas. Puede identificarse con legajo o DNI.'
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo'].choices = [
            (valor, etiqueta)
            for valor, etiqueta in self.fields['tipo'].choices
            if valor != 'MAESTRANZA'
        ]
        if self.instance.pk:
            self.fields['es_maestranza'].initial = self.instance.es_maestranza
            if self.instance.es_maestranza:
                self.initial['tipo'] = 'PERSONAL'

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

        if cleaned_data.get('es_maestranza'):
            tipo = 'MAESTRANZA'
            cleaned_data['tipo'] = tipo

        if tipo == 'PERSONAL':
            if not legajo:
                self.add_error(
                    'legajo', 'El legajo es obligatorio para el personal.'
                )
            cleaned_data['dni'] = None
        elif tipo == 'MAESTRANZA':
            if not legajo and not dni:
                self.add_error(
                    'legajo', 'Ingrese el legajo o el DNI de la persona de Maestranza.'
                )
            cleaned_data['oficina'] = None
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


class RegistroVisitaForm(forms.Form):
    nombre = forms.CharField(max_length=100, label='Nombre')
    apellido = forms.CharField(max_length=100, label='Apellido')
    dni = forms.CharField(max_length=20, label='DNI')
    destino = forms.CharField(max_length=250, label='A dónde concurre')
    legajo_autoriza = forms.CharField(
        max_length=50,
        label='Legajo de quien autoriza',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean(self):
        cleaned_data = super().clean()
        legajo = (cleaned_data.get('legajo_autoriza') or '').strip()
        persona = Usuario.objects.filter(
            legajo__iexact=legajo,
            is_active=True,
        ).first()
        if not persona:
            self.add_error(
                'legajo_autoriza',
                'No se encontró personal activo con ese legajo.',
            )
        else:
            cleaned_data['autoriza_nombre'] = (
                persona.get_full_name().strip() or persona.dni
            )
            cleaned_data['autoriza_legajo'] = persona.legajo
        return cleaned_data


class ColocarFajaForm(forms.ModelForm):
    legajo_solicitante = forms.CharField(
        max_length=50,
        label='Legajo de quien solicita',
    )
    faja_anterior = forms.ChoiceField(
        label='¿Se está retirando una faja que ya figura colocada?',
        choices=[('', 'Seleccioná una opción')],
        error_messages={
            'required': (
                'Indique si la nueva faja reemplaza una que ya figura colocada.'
            ),
        },
        help_text=(
            'Elegí la faja anterior si la nueva la reemplaza, aunque el nombre '
            'del lugar sea diferente. Si no estás retirando otra faja, indicalo.'
        ),
    )
    motivo_retiro = forms.CharField(
        max_length=500,
        label='Motivo del retiro de la faja anterior',
        required=False,
    )
    legajo_solicitante_retiro = forms.CharField(
        max_length=50,
        label='Legajo de quien solicitó retirar la faja anterior',
        required=False,
    )

    class Meta:
        model = RegistroFaja
        fields = ['numero', 'lugar', 'motivo_colocacion']
        labels = {
            'numero': 'Número de faja',
            'lugar': 'Lugar donde se coloca',
            'motivo_colocacion': 'Motivo de la clausura',
        }

    SIN_REEMPLAZO = 'ninguna'

    def __init__(self, *args, fajas_activas=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fajas_activas = (
            fajas_activas
            if fajas_activas is not None
            else RegistroFaja.objects.none()
        )
        opciones = [
            ('', 'Seleccioná una opción'),
            (self.SIN_REEMPLAZO, 'No estoy retirando otra faja'),
        ]
        opciones.extend(
            (
                str(faja.pk),
                (
                    f'N.º {faja.numero} — {faja.lugar} '
                    f'(colocada el {faja.fecha_colocacion:%d/%m/%Y})'
                ),
            )
            for faja in self.fajas_activas
        )
        self.fields['faja_anterior'].choices = opciones
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean_numero(self):
        return self.cleaned_data['numero'].strip()

    def clean_legajo_solicitante(self):
        legajo = self.cleaned_data['legajo_solicitante'].strip()
        persona = Usuario.objects.filter(
            legajo__iexact=legajo,
            is_active=True,
        ).first()
        if not persona:
            raise forms.ValidationError(
                'No se encontró personal activo con ese legajo.'
            )
        self.cleaned_data['solicitante'] = persona
        return persona.legajo

    def clean_legajo_solicitante_retiro(self):
        return self.cleaned_data['legajo_solicitante_retiro'].strip()

    def clean(self):
        cleaned_data = super().clean()
        opcion = cleaned_data.get('faja_anterior')
        faja_anterior = None

        if opcion and opcion != self.SIN_REEMPLAZO:
            faja_anterior = self.fajas_activas.filter(
                pk=opcion,
                estado=RegistroFaja.ESTADO_COLOCADA,
            ).first()
            if faja_anterior is None:
                self.add_error(
                    'faja_anterior',
                    'La faja seleccionada ya no figura colocada.',
                )
            if not (cleaned_data.get('motivo_retiro') or '').strip():
                self.add_error(
                    'motivo_retiro',
                    'Indique el motivo del retiro de la faja anterior.',
                )
            legajo = cleaned_data.get('legajo_solicitante_retiro', '')
            solicitante_retiro = Usuario.objects.filter(
                legajo__iexact=legajo,
                is_active=True,
            ).first()
            if not solicitante_retiro:
                self.add_error(
                    'legajo_solicitante_retiro',
                    'No se encontró personal activo con ese legajo.',
                )
            else:
                cleaned_data['solicitante_retiro'] = solicitante_retiro

        cleaned_data['faja_anterior_obj'] = faja_anterior
        return cleaned_data

    def save(self, commit=True):
        faja = super().save(commit=False)
        solicitante = self.cleaned_data['solicitante']
        faja.solicita_colocacion_nombre = (
            solicitante.get_full_name().strip() or solicitante.dni
        )
        faja.solicita_colocacion_legajo = solicitante.legajo
        if commit:
            faja.save()
        return faja


class AbrirFajaForm(forms.Form):
    motivo_apertura = forms.CharField(
        label='Motivo de la apertura',
        widget=forms.Textarea(attrs={'rows': 3}),
        required=False,
    )
    legajo_solicitante = forms.CharField(
        max_length=50,
        label='Legajo de quien solicita la apertura',
        required=False,
    )
    violada = forms.BooleanField(
        label='La faja estaba violada',
        required=False,
    )
    numero_reemplazo = forms.CharField(
        max_length=50,
        label='Número de la nueva faja',
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'input-formulario'})

    def clean_legajo_solicitante(self):
        legajo = self.cleaned_data['legajo_solicitante'].strip()
        if not legajo:
            return ''
        persona = Usuario.objects.filter(
            legajo__iexact=legajo,
            is_active=True,
        ).first()
        if not persona:
            raise forms.ValidationError(
                'No se encontró personal activo con ese legajo.'
            )
        self.cleaned_data['solicitante'] = persona
        return persona.legajo

    def clean_numero_reemplazo(self):
        return self.cleaned_data.get('numero_reemplazo', '').strip()

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get('violada'):
            cleaned_data['numero_reemplazo'] = ''
            if not (cleaned_data.get('motivo_apertura') or '').strip():
                self.add_error(
                    'motivo_apertura',
                    'Indique el motivo de la apertura.',
                )
            if not cleaned_data.get('legajo_solicitante'):
                self.add_error(
                    'legajo_solicitante',
                    'Indique el legajo de quien solicita la apertura.',
                )
        else:
            numero = cleaned_data.get('numero_reemplazo', '')
            if not numero:
                self.add_error(
                    'numero_reemplazo',
                    'Indique el número de la faja de reemplazo.',
                )
            elif RegistroFaja.objects.filter(numero__iexact=numero).exists():
                self.add_error(
                    'numero_reemplazo',
                    'Ese número de faja ya está registrado.',
                )
        return cleaned_data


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
            'modulo_actas',
            'modulo_visitas',
            'modulo_fajas',
        ]
        labels = {
            'nombre': 'Nombre del Puesto',
            'edificio': 'Edificio principal',
            'edificios_adicionales': 'Otros edificios que atiende este puesto',
            'modulo_llaves': 'Tablero de Llaves',
            'modulo_bicicletero': 'Bicicletero',
            'modulo_automotor': 'Control Automotor',
            'modulo_actas': 'Actas de hallazgo',
            'modulo_visitas': 'Control de visitas',
            'modulo_fajas': 'Planilla de fajas',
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
            'modulo_actas': (
                'Habilita el registro y seguimiento de actas de hallazgo.'
            ),
            'modulo_visitas': (
                'Habilita el registro de entradas y salidas de visitas.'
            ),
            'modulo_fajas': (
                'Habilita el registro y seguimiento de fajas de seguridad.'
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