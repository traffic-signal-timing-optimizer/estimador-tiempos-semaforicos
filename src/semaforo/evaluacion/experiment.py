"""El archivo de una comparación de alternativas (DEV20 F2; D1 a D3, D6 y D9 de F0; E1 de F1).

Un archivo JSON dice **qué** se compara: los escenarios con su familia y su etiqueta de búsqueda,
los paquetes del modelo, el plan vigente, los parámetros de Webster, las semillas, las tolerancias
y el intervalo. El protocolo dice **cómo se mide**; el archivo lo nombra con su identificador y su
huella, y el comando lo recibe aparte (``--protocol``) y comprueba que sea ese.

Las rutas son relativas al espacio de trabajo (la carpeta ``datos``) y no pueden salir de él.

``kind``: ``development`` (DEV20, sin congelar) o ``final`` (DEV26: exige el protocolo congelado).
``role`` de cada escenario: ``validation`` (de la partición de validación; nunca de la prueba) o
``demonstration`` (una demanda de demostración que no está en la partición, como ESC-SINT-001).
"""

import math
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, ValidationError, model_validator

from semaforo.aprendizaje.split_access import LeakageError, Purpose, check_ids
from semaforo.caso.json_input import read_json
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import ErrorCode
from semaforo.dominio.split import Split
from semaforo.evaluacion.compare import ALTERNATIVES, METRICS, Alternative, Metric
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.trazabilidad.paths import check_relative_path

__all__ = [
    "EXPERIMENT_ID_PATTERN",
    "Bootstrap",
    "ExperimentScenario",
    "ExperimentSpec",
    "check_roles",
    "read_experiment",
    "resolve",
]

EXPERIMENT_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$"
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
SHA256 = r"^[a-f0-9]{64}$"
MAX_SCENARIOS = 200
MAX_SEEDS = 100
MAX_EXPERIMENT_BYTES = 256 * 1024
ModelAlternative = Literal["model", "median", "xgboost"]
"""Las alternativas que salen de un paquete: el estimador, y la mediana y XGBoost como referencias
(E2 de DEV26: la mediana es una de las dos comparaciones principales; XGBoost, exploratorio)."""


class ExperimentScenario(FrozenModel):
    """Un escenario de la comparación: su archivo, su familia y su etiqueta de búsqueda."""

    scenario_id: str = Field(pattern=ID_PATTERN)
    family_id: str = Field(pattern=ID_PATTERN)
    """Con el mismo formato que el escenario: se muestra en la consola y en los mensajes, así que
    no admite caracteres de control ni invisibles (hallazgo S1 de DEV20 F5)."""
    role: Literal["validation", "demonstration"]
    scenario_file: str
    label_folder: str | None
    """Sin etiqueta, la búsqueda queda «no aplicable» con su motivo."""


class Bootstrap(FrozenModel):
    """El intervalo informativo (D6): remuestreo por familias, con semilla fija."""

    level: float = Field(gt=0, lt=1)
    replicates: int = Field(ge=1, le=100_000)
    seed: int = Field(ge=0)


class ExperimentSpec(FrozenModel):
    """El contenido del archivo de la comparación (ver el módulo)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str = Field(pattern=EXPERIMENT_ID_PATTERN)
    kind: Literal["development", "final"]
    description: str = Field(min_length=1, max_length=2000)
    case_file: str
    protocol_id: str = Field(pattern=ID_PATTERN)
    protocol_sha256: str = Field(pattern=SHA256)
    split_folder: str
    dataset_folder: str
    routes_file: str
    vehicle_types_file: str
    current_program: str
    webster_parameters_from: str
    """Carpeta de comparadores publicados (DEV15) de la que se toman los parámetros de Webster."""
    bundles: dict[ModelAlternative, str]
    trainings: dict[ModelAlternative, str]
    """El entrenamiento de cada paquete: su duración es parte del costo inicial (I14)."""
    selection_rule: str = Field(pattern=ID_PATTERN)
    sumo_options: dict[str, float | bool]
    scenarios: list[ExperimentScenario] = Field(min_length=1, max_length=MAX_SCENARIOS)
    seeds: list[int] = Field(min_length=1, max_length=MAX_SEEDS)
    tolerances: dict[Metric, float]
    bootstrap: Bootstrap
    pairs: list[tuple[Alternative, Alternative]] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if "model" not in self.bundles:
            raise ValueError("falta el paquete del modelo (bundles.model)")
        if set(self.trainings) != set(self.bundles):
            raise ValueError("cada paquete lleva su entrenamiento (trainings)")
        ids = [s.scenario_id for s in self.scenarios]
        if len(set(ids)) != len(ids):
            raise ValueError("un escenario aparece dos veces")
        if set(self.tolerances) != set(METRICS):
            raise ValueError(f"hace falta una tolerancia por métrica: {', '.join(METRICS)}")
        if any(not math.isfinite(v) or v < 0 for v in self.tolerances.values()):
            raise ValueError("las tolerancias son números finitos no negativos")
        known = set(ALTERNATIVES) - ({"median", "xgboost"} - set(self.bundles))
        for first, second in self.pairs:
            if first == second or not {first, second} <= known:
                raise ValueError(f"par no válido: {first} y {second}")
        if len(set(self.pairs)) != len(self.pairs):
            raise ValueError("un par aparece dos veces")
        for path in self.paths():
            check_relative_path(path)
        return self

    def paths(self) -> list[str]:
        """Todas las rutas del archivo (relativas al espacio de trabajo)."""
        fixed = [
            self.case_file,
            self.split_folder,
            self.dataset_folder,
            self.routes_file,
            self.vehicle_types_file,
            self.current_program,
            self.webster_parameters_from,
            *self.bundles.values(),
            *self.trainings.values(),
        ]
        for scenario in self.scenarios:
            fixed.append(scenario.scenario_file)
            if scenario.label_folder is not None:
                fixed.append(scenario.label_folder)
        return fixed


def check_roles(split: Split, spec: ExperimentSpec) -> None:
    """Cada escenario cumple su papel frente a la partición (QA18, D2 de F0).

    - En una comparación de desarrollo, los de ``validation`` deben ser de la partición de
      validación; en una final, de la prueba. Uno de otra partición, o que la partición no conoce,
      detiene todo.
    - Uno de ``demonstration`` no puede estar en la partición: si lo estuviera, sería un escenario
      de entrenamiento, validación o prueba con otro nombre.
    - La familia declarada es la de la partición.

    Raises:
        EvaluacionError: SPLIT_LEAKAGE si un escenario no cumple su papel; INPUT_SCHEMA si la
            familia no es la de la partición.
    """
    assignment = {a.scenario_id: a for a in split.assignments}
    demo = [
        s.scenario_id
        for s in spec.scenarios
        if s.role == "demonstration" and s.scenario_id in assignment
    ]
    if demo:
        raise EvaluacionError(
            ErrorCode.SPLIT_LEAKAGE,
            f"un escenario de demostración está en la partición: {', '.join(demo)}",
            "scenarios",
        )
    in_split = [s.scenario_id for s in spec.scenarios if s.role == "validation"]
    purpose: Purpose = "select" if spec.kind == "development" else "final_evaluation"
    try:
        check_ids(split, in_split, purpose)
    except LeakageError as error:
        raise EvaluacionError(ErrorCode.SPLIT_LEAKAGE, error.message, "scenarios") from error
    for entry in spec.scenarios:
        found = assignment.get(entry.scenario_id)
        if found is not None and found.group_id != entry.family_id:
            raise EvaluacionError(
                ErrorCode.INPUT_SCHEMA,
                f"{entry.scenario_id} es de la familia {found.group_id}, no {entry.family_id}",
                "scenarios",
            )


def resolve(workspace: Path, relative: str) -> Path:
    """``relative`` dentro de ``workspace``.

    Raises:
        EvaluacionError: PATH_NOT_ALLOWED si la ruta no es relativa o sale del espacio de trabajo.
    """
    try:
        return workspace / check_relative_path(relative)
    except ValueError as error:
        raise EvaluacionError(ErrorCode.PATH_NOT_ALLOWED, str(error), "experiment") from error


def read_experiment(path: Path) -> ExperimentSpec:
    """El archivo de la comparación, validado.

    Raises:
        CasoError: si no se puede leer como JSON (PATH_NOT_ALLOWED o INPUT_SCHEMA).
        EvaluacionError: INPUT_SCHEMA si no cumple el formato.
    """
    data = read_json(path, "experimento", MAX_EXPERIMENT_BYTES)
    try:
        return ExperimentSpec.model_validate(data, strict=False)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "experimento"
        raise EvaluacionError(
            ErrorCode.INPUT_SCHEMA,
            f"el archivo del experimento no es válido: {first['msg']}",
            where,
        ) from error
