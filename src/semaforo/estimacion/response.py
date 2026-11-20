"""Respuesta de una consulta (contrato ``response`` v1.0.0, ``schemas/response.schema.json``).

Los modelos tienen la misma estructura que el contrato publicado: lo comprueba
``tests/unit/test_dev18_servicio.py``. El contrato no cambia en DEV18 (D1 de F0): los avisos van en
``errors`` con sus códigos propios.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from semaforo.dominio.protocol import SCHEMA_DIALECT

__all__ = ["Error", "Plan", "PlanResponse", "ResponseStatus"]

ResponseStatus = Literal[
    "accepted", "corrected", "rejected", "invalid_input", "out_of_domain", "failed"
]
_STRICT = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class Error(BaseModel):
    """Un error o un aviso de la respuesta: su código, el campo y la explicación."""

    model_config = _STRICT

    code: str
    field: str | None
    message: str
    artifact_id: str | None = None


class Plan(BaseModel):
    """El plan admisible: duración de cada tramo, ciclo y verde de cada grupo, en segundos."""

    model_config = _STRICT

    slot_durations_s: dict[str, float]
    cycle_s: float = Field(gt=0)
    greens_s: dict[str, float]


class PlanResponse(BaseModel):
    """La respuesta de una consulta (contrato ``response`` v1.0.0)."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        allow_inf_nan=False,
        title="Contrato response v1.0",
        json_schema_extra={"$schema": SCHEMA_DIALECT},
    )

    schema_version: Literal["1.0.0"] = "1.0.0"
    request_id: str
    case_id: str
    case_version: str
    model_id: str | None
    status: ResponseStatus
    original_variable_durations_s: dict[str, float] | None
    plan: Plan | None
    errors: list[Error]
    duration_ms: dict[str, float]
    rules_version: str
