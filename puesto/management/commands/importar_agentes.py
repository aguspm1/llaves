import re
from django.core.management.base import BaseCommand
from django.db import transaction
import pandas as pd

from puesto.models import Usuario  # <-- Reemplaza "tu_app" por el nombre de tu app


def limpiar_texto(val):
    if pd.isna(val):
        return ""
    return re.sub(r"\s+", " ", str(val).strip())


def limpiar_dni(val):
    if pd.isna(val):
        return None
    digits = re.sub(r"\D", "", str(int(val)) if isinstance(val, float) and val.is_integer() else str(val))
    # Ignoramos por ahora los DNIs incompletos (< 8 dígitos)
    return digits if len(digits) >= 8 else None


def limpiar_legajo(val):
    if pd.isna(val):
        return None
    s = str(int(val)) if isinstance(val, float) and val.is_integer() else str(val).strip()
    if not s or not re.fullmatch(r"\d+", s):
        return None
    return s


def limpiar_email(val):
    s = limpiar_texto(val).lower()
    if not s or "@" not in s or "no tengo" in s:
        return ""
    return s


class Command(BaseCommand):
    help = "Importa o actualiza agentes desde el Excel de respuestas"

    def add_arguments(self, parser):
        parser.add_argument("excel_path", type=str)
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simula la importación sin guardar cambios en la BD",
        )

    def handle(self, *args, **options):
        excel_path = options["excel_path"]
        dry_run = options["dry_run"]

        df_base = pd.read_excel(excel_path, sheet_name="Respuestas de formulario 1")
        df_contacto = pd.read_excel(excel_path, sheet_name="Hoja 5")

        df_base.columns = [c.strip() for c in df_base.columns]
        df_contacto.columns = [c.strip() for c in df_contacto.columns]

        df_base = df_base.dropna(how="all")
        df_contacto = df_contacto.dropna(how="all")

        # Diccionario de contacto indexado por legajo limpio
        contacto_por_legajo = {}
        for _, row in df_contacto.iterrows():
            leg = limpiar_legajo(row.get("LEGAJO"))
            if leg:
                contacto_por_legajo[leg] = {
                    "email": limpiar_email(row.get("CORREO ELECTRONICO")),
                }

        creados = 0
        actualizados = 0
        omitidos_dni = 0

        with transaction.atomic():
            for _, row in df_base.iterrows():
                dni = limpiar_dni(row.get("DNI"))
                if not dni:
                    omitidos_dni += 1
                    continue

                first_name = limpiar_texto(row.get("NOMBRE"))
                last_name = limpiar_texto(row.get("APELLIDO"))
                legajo = limpiar_legajo(row.get("LEGAJO"))
                email = contacto_por_legajo.get(legajo, {}).get("email", "")

                usuario = Usuario.objects.filter(dni=dni).first()
                if usuario is None:
                    creados += 1
                    if not dry_run:
                        # Evita colisión si el legajo ya existe en otro usuario
                        legajo_seguro = (
                            legajo
                            if legajo and not Usuario.objects.filter(legajo=legajo).exists()
                            else None
                        )
                        Usuario.objects.create_user(
                            dni=dni,
                            first_name=first_name,
                            last_name=last_name,
                            password=dni,
                            legajo=legajo_seguro,
                            email=email,
                            nivel_jerarquico="AGENTE",
                            departamento="SEGURIDAD",
                            es_admin=False,
                        )
                else:
                    actualizados += 1
                    if not dry_run:
                        if first_name:
                            usuario.first_name = first_name
                        if last_name:
                            usuario.last_name = last_name
                        if email and not usuario.email:
                            usuario.email = email
                        if (
                            legajo
                            and not usuario.legajo
                            and not Usuario.objects.filter(legajo=legajo).exclude(pk=usuario.pk).exists()
                        ):
                            usuario.legajo = legajo
                        usuario.save()

            if dry_run:
                transaction.set_rollback(True)

        modo = "DRY-RUN" if dry_run else "APLICADO"
        self.stdout.write(
            self.style.SUCCESS(
                f"[{modo}] Creados: {creados} | Actualizados: {actualizados} | Omitidos por DNI (<8 dígitos/vacío): {omitidos_dni}"
            )
        )