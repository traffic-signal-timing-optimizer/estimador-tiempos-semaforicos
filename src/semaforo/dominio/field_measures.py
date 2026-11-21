"""Medidas de campo de la geometría del caso (DEV22; D6 de F0 y DEC04).

Registra lo que se midió en campo frente a lo que modela la red, por ejemplo el largo de un tramo
de Javier Prado: la red de SUMO modela unos 471 m y el PO midió unos 800 m. **Solo se registra:**
cambiar la red es una versión nueva del caso y corresponde a DEV23. Cada medida dice su fuente y
si está confirmada; las que no, quedan «por confirmar» y así se muestran.
"""

from typing import Literal

from pydantic import Field

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Identifier, Version

__all__ = ["FieldMeasure", "FieldMeasures"]


class FieldMeasure(FrozenModel):
    """Una medida: qué es, cuánto mide en campo y en la red, de dónde sale y si está confirmada."""

    id: Identifier
    description: str = Field(min_length=1, max_length=400)
    observed_m: float = Field(gt=0)
    network_m: float | None = Field(default=None, gt=0)
    source: str = Field(min_length=1, max_length=400)
    measured_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: Literal["por_confirmar", "confirmada"]


class FieldMeasures(FrozenModel):
    """El archivo ``medidas_de_campo.json`` del caso (versión 1.0.0)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: Identifier
    case_version: Version
    measures: list[FieldMeasure] = Field(min_length=1)
