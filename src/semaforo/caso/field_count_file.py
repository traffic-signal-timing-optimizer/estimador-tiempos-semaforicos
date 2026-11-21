"""Lectura del conteo de campo de un caso (``conteo_de_campo.json``; DEV22 F1).

El archivo se trata como no confiable, igual que el orden de ajuste: límite de tamaño, sin seguir
enlaces, UTF-8 con o sin BOM, sin claves repetidas ni ``NaN``. Su estructura se valida con
``semaforo.dominio.field_count``; que sirva para el caso lo comprueba ``count_pairs``.
"""

from pathlib import Path

from semaforo.caso.json_input import read_json
from semaforo.dominio.field_count import FieldCount, parse_field_count

__all__ = ["FIELD_COUNT_FILE", "MAX_FIELD_COUNT_BYTES", "read_case_field_count", "read_field_count"]

FIELD_COUNT_FILE = "conteo_de_campo.json"
MAX_FIELD_COUNT_BYTES = 64 * 1024


def read_field_count(path: Path) -> FieldCount:
    """Lee y valida la estructura del archivo del conteo de campo.

    Raises:
        CasoError: PATH_NOT_ALLOWED si es un enlace o una unión; INPUT_SCHEMA si no existe, no es
            un archivo, supera ``MAX_FIELD_COUNT_BYTES``, no está en UTF-8 o no es JSON válido.
        FieldCountInvalidError: si no cumple la estructura (COUNT-S01 a S03).
    """
    return parse_field_count(read_json(path, "conteo de campo", MAX_FIELD_COUNT_BYTES))


def read_case_field_count(case_path: Path) -> FieldCount | None:
    """El conteo de campo de la carpeta del caso (junto a ``case_path``), o None si no tiene.

    Raises:
        CasoError: como ``read_field_count``, si el archivo existe pero no se puede leer.
        FieldCountInvalidError: si no cumple la estructura.
    """
    path = case_path.parent / FIELD_COUNT_FILE
    if not path.exists() and not path.is_symlink():
        return None
    return read_field_count(path)
