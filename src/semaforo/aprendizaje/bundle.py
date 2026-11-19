"""Paquete del modelo: manifiesto del contrato y dominio de demanda (DEV17 F1; HU09, HU10, QA20).

Un paquete junta en una carpeta lo que hace falta para proponer tiempos sin SUMO. Esta parte define
los dos archivos propios del paquete. Armarlo, publicarlo y abrirlo es F2.

- ``model_manifest.json``: el contrato ``model_manifest`` v1.0.0 (``schemas/``), sin cambios.
- ``dominio.json``: qué demandas conoce el modelo (D1 de F0):

  - los **límites del caso** por movimiento, copiados de ``case.json``. Una demanda fuera de ellos
    se rechaza (``OUT_OF_DOMAIN``);
  - lo **aprendido**: el mínimo y el máximo de cada entrada en las filas de **entrenamiento**
    (nunca validación ni prueba, QA15). Fuera de eso la demanda **no se rechaza**: recibe su
    propuesta con un aviso que nombra las entradas, porque ahí el modelo extrapola.

Una demanda que no es válida (falta o sobra un movimiento, una composición que no suma 1) se
rechaza con ``INPUT_SCHEMA``, igual que al armar el conjunto (``features.demand_inputs``). Un
dominio de otro caso u otro orden de entradas da ``MODEL_INCOMPATIBLE``.

No depende de SUMO: la consulta (DEV18) lo usa sin el adaptador de simulación.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import Field, model_validator

from semaforo.aprendizaje.dataset import Dataset
from semaforo.aprendizaje.features import demand_inputs, input_order, output_order
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.case_rules import EPSILON
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import DemandRow

__all__ = [
    "BundleArtifact",
    "DemandCheck",
    "InputRange",
    "ModelDomain",
    "ModelManifest",
    "MovementLimit",
    "OutsideInput",
    "build_domain",
    "check_compatible",
    "check_demand",
]

ManifestAlgorithm = Literal["median", "xgboost_per_output"]


# --- contrato model_manifest v1.0.0 --------------------------------------------------------------


class BundleArtifact(FrozenModel):
    """Un archivo del paquete con su huella (``Artifact`` del contrato)."""

    artifact_id: str
    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ModelManifest(FrozenModel):
    """El contrato ``model_manifest`` v1.0.0, tal como está en ``schemas/``."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    model_id: str
    status: Literal["draft", "frozen"]
    case_id: str
    case_version: str
    algorithm: ManifestAlgorithm
    feature_order: list[str] = Field(min_length=1)
    variable_slot_order: list[str] = Field(min_length=1)
    rules_version: str
    split_id: str
    dataset_id: str
    training_run_id: str
    training_partitions: list[Literal["train", "validation"]] = Field(min_length=1)
    artifacts: list[BundleArtifact]
    environment: dict[str, str]

    @model_validator(mode="after")
    def _ready(self) -> Self:
        if self.status == "frozen" and not self.artifacts:
            raise ValueError("un modelo congelado necesita sus archivos")
        if len(set(self.feature_order)) != len(self.feature_order):
            raise ValueError("hay entradas repetidas en feature_order")
        if len(set(self.variable_slot_order)) != len(self.variable_slot_order):
            raise ValueError("hay tramos repetidos en variable_slot_order")
        if len({a.path for a in self.artifacts}) != len(self.artifacts):
            raise ValueError("hay archivos repetidos en artifacts")
        return self


# --- dominio --------------------------------------------------------------------------------------


class MovementLimit(FrozenModel):
    """Los límites de flujo de un movimiento, copiados del caso."""

    movement_id: str
    min_vph: float = Field(ge=0)
    max_vph: float = Field(ge=0)


class InputRange(FrozenModel):
    """El menor y el mayor valor de una entrada en las filas de entrenamiento."""

    name: str
    min: float
    max: float


class ModelDomain(FrozenModel):
    """``dominio.json``: los límites del caso y lo que el modelo vio al aprender."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: str
    case_version: str
    dataset_id: str
    learned_from: Literal["train"] = "train"
    learned_rows: int = Field(ge=1)
    case_limits: list[MovementLimit] = Field(min_length=1)
    learned: list[InputRange] = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if len({limit.movement_id for limit in self.case_limits}) != len(self.case_limits):
            raise ValueError("hay movimientos repetidos en case_limits")
        if len({item.name for item in self.learned}) != len(self.learned):
            raise ValueError("hay entradas repetidas en learned")
        for limit in self.case_limits:
            if limit.min_vph > limit.max_vph:
                raise ValueError(f"«{limit.movement_id}»: el mínimo supera al máximo")
        for item in self.learned:
            if item.min > item.max:
                raise ValueError(f"«{item.name}»: el mínimo supera al máximo")
        return self


def _incompatible(message: str, field: str | None = None) -> DomainError:
    return DomainError(ErrorCode.MODEL_INCOMPATIBLE, message, field)


def _case_limits(case: Case) -> list[MovementLimit]:
    return [
        MovementLimit(
            movement_id=movement.id,
            min_vph=movement.flow_domain_vph.min,
            max_vph=movement.flow_domain_vph.max,
        )
        for movement in case.movements
    ]


def build_domain(case: Case, dataset: Dataset) -> ModelDomain:
    """El dominio de un modelo entrenado con ``dataset``: solo sus filas de entrenamiento.

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE`` si el conjunto es de otro caso o tiene otro orden de
            entradas o de salidas; ``INPUT_SCHEMA`` si no tiene filas de entrenamiento.
    """
    if (dataset.case_id, dataset.case_version) != (case.case_id, case.case_version):
        raise _incompatible(
            f"el conjunto es del caso {dataset.case_id} {dataset.case_version}, "
            f"no de {case.case_id} {case.case_version}",
            "case",
        )
    names = input_order(case)
    if dataset.input_order != names:
        raise _incompatible("el conjunto no tiene el orden de entradas del caso", "input_order")
    if dataset.output_order != output_order(case):
        raise _incompatible("el conjunto no tiene el orden de salidas del caso", "output_order")
    train = [row.features for row in dataset.rows if row.assignment == "train"]
    if not train:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el conjunto no tiene filas de entrenamiento")
    learned = [
        InputRange(name=name, min=min(row[i] for row in train), max=max(row[i] for row in train))
        for i, name in enumerate(names)
    ]
    return ModelDomain(
        case_id=case.case_id,
        case_version=case.case_version,
        dataset_id=dataset.dataset_id,
        learned_rows=len(train),
        case_limits=_case_limits(case),
        learned=learned,
    )


def check_compatible(domain: ModelDomain, case: Case) -> None:
    """Exige que el dominio sea de este caso: versión, límites y orden de entradas.

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE``, con lo primero que no coincide.
    """
    if (domain.case_id, domain.case_version) != (case.case_id, case.case_version):
        raise _incompatible(
            f"el modelo es del caso {domain.case_id} {domain.case_version}, "
            f"no de {case.case_id} {case.case_version}",
            "case",
        )
    if domain.case_limits != _case_limits(case):
        raise _incompatible("los límites de flujo del modelo no son los del caso", "case_limits")
    if [item.name for item in domain.learned] != input_order(case):
        raise _incompatible("el modelo no tiene el orden de entradas del caso", "learned")


@dataclass(frozen=True)
class OutsideInput:
    """Una entrada fuera de lo que el modelo vio al aprender."""

    name: str
    value: float
    min: float
    max: float


@dataclass(frozen=True)
class DemandCheck:
    """Una demanda aceptada: sus entradas y las que quedan fuera de lo aprendido."""

    inputs: list[float]
    outside: list[OutsideInput]

    @property
    def learned(self) -> bool:
        """Verdadero si todas las entradas están dentro de lo que el modelo vio al aprender."""
        return not self.outside

    def warning(self) -> str | None:
        """El aviso para la respuesta, o ``None`` si no hace falta."""
        if not self.outside:
            return None
        names = ", ".join(item.name for item in self.outside)
        return (
            "la demanda está fuera de lo que el modelo vio al aprender en "
            f"{len(self.outside)} entrada(s): {names}. La propuesta es menos confiable"
        )


def check_demand(case: Case, domain: ModelDomain, demand: Sequence[DemandRow]) -> DemandCheck:
    """Comprueba una demanda contra el caso y el dominio del modelo (D1 de F0).

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE`` si el dominio es de otro caso; ``INPUT_SCHEMA`` si la
            demanda no es válida (``features.FeatureError``); ``OUT_OF_DOMAIN`` si un flujo queda
            fuera de los límites del caso.
    """
    check_compatible(domain, case)
    inputs = demand_inputs(case, demand)
    flows = {row.movement_id: row.flow_vph for row in demand}
    for limit in domain.case_limits:
        flow = flows[limit.movement_id]
        if flow < limit.min_vph - EPSILON or flow > limit.max_vph + EPSILON:
            raise DomainError(
                ErrorCode.OUT_OF_DOMAIN,
                f"el flujo {flow} veh/h de «{limit.movement_id}» queda fuera de los límites del "
                f"caso: de {limit.min_vph} a {limit.max_vph} veh/h",
                f"demand.{limit.movement_id}.flow_vph",
            )
    outside = [
        OutsideInput(name=item.name, value=value, min=item.min, max=item.max)
        for item, value in zip(domain.learned, inputs, strict=True)
        if value < item.min - EPSILON or value > item.max + EPSILON
    ]
    return DemandCheck(inputs=inputs, outside=outside)
