"""Nombres del caso para las personas: el archivo ``nombres.json`` junto a ``case.json``.

``case.json`` describe el cruce con los identificadores de la red (``279893869#6``,
``jp_este_oeste``). Eso basta para simular, pero no para que alguien que solo conoce el cruce
entienda un informe. ``nombres.json`` dice, en palabras, cómo se llama el cruce, cada entrada y
cada grupo de verde, cómo se dice cada clase de vehículo y en qué hora local se muestran las
fechas. Es **opcional** y solo se usa para presentar: no cambia ningún cálculo ni la huella del
caso. Lo que no tenga nombre se muestra con su identificador.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.caso.json_input import read_json
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case, Identifier, Version
from semaforo.dominio.errors import DomainError, ErrorCode

__all__ = ["NAMES_FILE", "CaseNames", "LocalTime", "read_case_names"]

NAMES_FILE = "nombres.json"


class LocalTime(FrozenModel):
    """La hora local del cruce, como desfase fijo respecto de UTC."""

    label: str = Field(min_length=1, max_length=60)
    utc_offset_h: float = Field(ge=-14, le=14)


class CaseNames(FrozenModel):
    """Los nombres de un caso (ver el módulo)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: Identifier
    case_version: Version
    intersection: str = Field(min_length=1, max_length=200)
    local_time: LocalTime | None = None
    approaches: dict[str, str] = Field(default_factory=dict)
    green_groups: dict[str, str] = Field(default_factory=dict)
    vehicle_classes: dict[str, str] = Field(default_factory=dict)


def read_case_names(case_path: Path, case: Case) -> CaseNames | None:
    """Los nombres que están junto a ``case_path``, o ``None`` si el caso no los tiene.

    Raises:
        CasoError: si el archivo existe pero no se puede leer como JSON.
        DomainError: INPUT_SCHEMA si no cumple el formato o es de otro caso o versión.
    """
    path = case_path.parent / NAMES_FILE
    if not path.exists():
        return None
    try:
        names = CaseNames.model_validate(read_json(path, "nombres"), strict=False)
    except ValidationError as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "los nombres del caso no cumplen su formato", NAMES_FILE
        ) from error
    if (names.case_id, names.case_version) != (case.case_id, case.case_version):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "los nombres son de otro caso o versión", NAMES_FILE
        )
    return names
