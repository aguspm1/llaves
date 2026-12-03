import re
from pathlib import Path
import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from puesto.models import Edificio, Oficina, Llave
from puesto.pisos import piso_por_codigo_ec


EDIFICIOS_MAP = {
    'EC': 'Espacio Cultural Alsina 1835',
    'EP': 'Edificio Palmera - Alsina 1831',
    'DSC': 'Dirección Servicios Complementarios',
    'DPT': 'Dirección Procesos Técnicos',
}


def limpiar_espacios(valor):
    if valor is None:
        return ''
    return re.sub(r'\s+', ' ', str(valor)).strip()


def normalizar_codigo(valor, en_subsuelo=False):
    c = re.sub(r'\s+', '', limpiar_espacios(valor)).upper()
    c = c.replace('.', '').replace(',', '')
    if not en_subsuelo:
        c = c.replace('-', '')
    return c


class Command(BaseCommand):
    help = 'Importa edificios, oficinas y llaves desde Libro1_modificado_2.xlsx'

    def add_arguments(self, parser):
        parser.add_argument('archivo', type=str, help='Ruta al archivo .xlsx')
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Simula la carga sin guardar cambios en la base de datos.',
        )

    def handle(self, *args, **options):
        ruta = Path(options['archivo'])
        if not ruta.exists():
            raise CommandError(f'No se encontró el archivo: {ruta}')

        wb = openpyxl.load_workbook(ruta, data_only=True)
        ws = wb['Hoja1'] if 'Hoja1' in wb.sheetnames else wb.active

        edificio_actual = EDIFICIOS_MAP['EC']
        en_subsuelo = False
        filas = []

        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            c0 = limpiar_espacios(row[0] if len(row) > 0 else '')
            c1 = limpiar_espacios(row[1] if len(row) > 1 else '')

            if not c0 and not c1:
                continue

            prefijo = c0.split(':', 1)[0].strip().upper()
            if ':' in c0 and prefijo in EDIFICIOS_MAP:
                edificio_actual = EDIFICIOS_MAP[prefijo]
                en_subsuelo = False
                continue

            if not c1 and not re.match(r'^(EC|EP|DSC|DPT)(?=\d|-|$)', c0, re.IGNORECASE):
                en_subsuelo = c0.upper() in ('1° SUBSUELO', '2° SUBSUELO')
                continue

            codigo = normalizar_codigo(c0, en_subsuelo=en_subsuelo)
            nombre_oficina = c1 if c1 else 'sin nombre'
            if len(nombre_oficina) > 100:
                raise CommandError(
                    f'Fila {idx} ({codigo}): el nombre supera los 100 caracteres ({len(nombre_oficina)}).'
                )

            filas.append((
                idx,
                edificio_actual,
                codigo,
                nombre_oficina,
                piso_por_codigo_ec(codigo),
            ))

        ed_nuevos = of_nuevas = ll_nuevas = ll_actualizadas = 0

        with transaction.atomic():
            for idx, nombre_ed, codigo, nombre_of, piso in filas:
                edificio, ed_c = Edificio.objects.get_or_create(nombre=nombre_ed)
                if ed_c:
                    ed_nuevos += 1

                oficina, of_c = Oficina.objects.get_or_create(
                    nombre=nombre_of,
                    edificio=edificio,
                    piso=piso,
                )
                if of_c:
                    of_nuevas += 1

                llave, ll_c = Llave.objects.get_or_create(
                    codigo_nfc=codigo,
                    defaults={'oficina': oficina, 'estado': 'Disponible'},
                )
                if ll_c:
                    ll_nuevas += 1
                elif llave.oficina_id != oficina.id:
                    llave.oficina = oficina
                    llave.save(update_fields=['oficina'])
                    ll_actualizadas += 1

            if options['dry_run']:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING('Simulación (--dry-run): no se guardaron cambios.'))

        self.stdout.write(
            self.style.SUCCESS(
                f'Procesadas {len(filas)} llaves | '
                f'Edificios nuevos: {ed_nuevos} | '
                f'Oficinas nuevas: {of_nuevas} | '
                f'Llaves nuevas: {ll_nuevas} | '
                f'Llaves reasignadas: {ll_actualizadas}'
            )
        )