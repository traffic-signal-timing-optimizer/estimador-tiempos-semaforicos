"""Entrenar la mediana con el conjunto de desarrollo (DEV16 F2; D12, D13 y D16 de F0; ADR05; QA19).

La **mediana** es el predictor sencillo de la tesis: para cada tramo variable, el valor del medio
de las etiquetas de **entrenamiento** con referencia. Propone el mismo plan para cualquier demanda,
pero recibe las mismas entradas que cualquier otro candidato (misma interfaz), así que la
comparación de F4 es justa. No usa librerías nuevas ni azar.

Solo se ajusta con ``train``: las filas de validación quedan para la selección (F4) y la prueba ni
siquiera está en el conjunto (``dataset.py``).

``train_median`` devuelve dos cosas separadas:

- el **modelo** (``modelo.json``), que solo depende de los datos: entrenar dos veces da el mismo
  archivo, byte a byte (D16);
- el **registro** del entrenamiento (``entrenamiento.json``), con lo que cambia de una vez a otra:
  fecha, duración y equipo; y el error en entrenamiento (QA19, «registro completo»).

``publish_training`` los publica de una vez, sin sobrescribir, en
``<datos>/derivados/entrenamientos/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``.
"""

import json
import math
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.aprendizaje.dataset_format import Dataset, DatasetRow
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.fs import publish_files, read_at_most
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "MANIFEST_FILE",
    "MODEL_FILE",
    "TRAININGS",
    "TRAINING_FILE",
    "MedianModel",
    "OutputError",
    "PublishedTraining",
    "StoredTraining",
    "TrainedMedian",
    "TrainingManifest",
    "TrainingRecord",
    "fit_median",
    "mean_absolute_errors",
    "median_model_id",
    "publish_training",
    "read_training",
    "train_median",
]

TRAININGS = "derivados/entrenamientos"
MODEL_FILE = "modelo.json"
TRAINING_FILE = "entrenamiento.json"
MANIFEST_FILE = "manifiesto.json"
SHORT_HASH_CHARS = 8
ID_HASH_CHARS = 16
MAX_FILE_BYTES = 4 * 1024 * 1024
ALL = "all"
# ``xgboost_plan``: el clasificador que elige un plan completo (ADR13, ``plan_choice.py``).
Algorithm = Literal["median", "xgboost", "xgboost_plan"]


class MedianModel(FrozenModel):
    """La mediana de cada tramo variable, con el orden de entradas y salidas que la acompaña."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    algorithm: Literal["median"] = "median"
    model_id: str
    dataset_id: str
    case_id: str
    case_version: str
    split_id: str
    input_order: list[str]
    output_order: list[str]
    fixed_s: float = Field(ge=0)
    medians_s: list[float]
    fit_partitions: list[Literal["train"]]
    fit_scenarios: list[str]
    fit_rows_sha256: str

    def predict(self, features: Sequence[float]) -> list[float]:
        """La propuesta para una demanda: la mediana de cada tramo, en ``output_order``.

        Raises:
            OutputError: si la demanda no trae exactamente las entradas del modelo, o alguna no
                es un número finito (no se imputa nada).
        """
        if len(features) != len(self.input_order):
            raise OutputError(
                f"se esperaban {len(self.input_order)} entradas y llegaron {len(features)}",
                "features",
            )
        if not all(math.isfinite(value) for value in features):
            raise OutputError("hay entradas que no son números finitos", "features")
        return list(self.medians_s)

    def cycle_s(self, greens: Sequence[float]) -> float:
        """El ciclo de una propuesta: los tramos variables y los fijos del caso."""
        return math.fsum(greens) + self.fixed_s


class OutputError(DomainError):
    """Una entrada o una salida que el modelo no puede atender."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(ErrorCode.INPUT_SCHEMA, message, field)


class TrainingRecord(FrozenModel):
    """El registro de un entrenamiento (tabla ``aprendizaje.entrenamientos`` y sus métricas)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    training_id: str
    model_id: str
    dataset_id: str
    algorithm: Algorithm = "median"
    configuration: dict[str, object]
    seed: int | None
    fit_partitions: list[Literal["train"]]
    refit_policy: Literal["train_only"] = "train_only"
    library_version: str | None
    environment: dict[str, str]
    status: Literal["succeeded"] = "succeeded"
    started_at: datetime
    finished_at: datetime
    duration_s: float = Field(ge=0)
    train_rows: int = Field(ge=1)
    train_mae_s: dict[str, float]


class TrainingManifest(FrozenModel):
    """Manifiesto de un entrenamiento publicado."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    training_id: str
    model_id: str
    dataset_id: str
    case_id: str
    algorithm: Algorithm
    files: dict[str, str]


@dataclass(frozen=True)
class TrainedMedian:
    """Resultado de entrenar: el modelo y su registro."""

    model: MedianModel
    record: TrainingRecord


@dataclass(frozen=True)
class PublishedTraining:
    """El entrenamiento recién publicado."""

    folder: Path
    manifest: TrainingManifest
    trained: TrainedMedian


@dataclass(frozen=True)
class StoredTraining:
    """Un entrenamiento leído y verificado."""

    manifest: TrainingManifest
    model: MedianModel
    record: TrainingRecord


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


def _digest(fields: Mapping[str, object]) -> str:
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(text.encode("utf-8"))


def _fit_rows(dataset: Dataset) -> list[DatasetRow]:
    rows = dataset.rows_of("train")
    if not rows:
        raise OutputError("el conjunto no tiene filas de entrenamiento con referencia", "rows")
    width = len(dataset.output_order)
    if any(len(row.targets) != width for row in rows):
        raise OutputError("una fila no trae un valor por cada tramo variable", "targets")
    return rows


def fit_median(dataset: Dataset) -> MedianModel:
    """La mediana de cada tramo variable sobre las filas de **entrenamiento** de ``dataset``.

    Raises:
        OutputError: si no hay filas de entrenamiento o alguna no trae todas las salidas.
    """
    rows = _fit_rows(dataset)
    medians = [
        float(statistics.median(row.targets[index] for row in rows))
        for index in range(len(dataset.output_order))
    ]
    fit_rows_sha256 = _digest(
        {"rows": [[row.scenario_id, row.label_id, row.targets] for row in rows]}
    )
    fields: dict[str, object] = {
        "dataset_id": dataset.dataset_id,
        "case_id": dataset.case_id,
        "case_version": dataset.case_version,
        "split_id": dataset.split_id,
        "input_order": dataset.input_order,
        "output_order": dataset.output_order,
        "fixed_s": dataset.fixed_s,
        "medians_s": medians,
        "fit_partitions": ["train"],
        "fit_scenarios": [row.scenario_id for row in rows],
        "fit_rows_sha256": fit_rows_sha256,
    }
    model_id = f"model-median-{_digest(fields)[:ID_HASH_CHARS]}"
    return MedianModel.model_validate({"model_id": model_id, **fields})


def median_model_id(model: MedianModel) -> str:
    """El identificador que le corresponde a ``model``: la huella de su contenido."""
    content = model.model_dump(mode="json")
    del content["model_id"], content["schema_version"], content["algorithm"]
    return f"model-median-{_digest(content)[:ID_HASH_CHARS]}"


def mean_absolute_errors(model: MedianModel, rows: Sequence[DatasetRow]) -> dict[str, float]:
    """Error absoluto medio por tramo variable y de todos juntos (``all``), en segundos."""
    if not rows:
        raise OutputError("no hay filas para medir el error", "rows")
    errors: dict[str, float] = {}
    absolute: list[float] = []
    for index, slot in enumerate(model.output_order):
        values = [abs(model.predict(row.features)[index] - row.targets[index]) for row in rows]
        errors[slot] = math.fsum(values) / len(values)
        absolute.extend(values)
    errors[ALL] = math.fsum(absolute) / len(absolute)
    return errors


def train_median(
    dataset: Dataset,
    environment: Mapping[str, str],
    *,
    clock: Callable[[], datetime] = utc_now,
    timer: Callable[[], float] = time.perf_counter,
) -> TrainedMedian:
    """Entrena la mediana con ``dataset`` y arma su registro (ver el módulo)."""
    started, tick = clock(), timer()
    model = fit_median(dataset)
    train_rows = dataset.rows_of("train")
    errors = mean_absolute_errors(model, train_rows)
    duration = max(0.0, timer() - tick)
    finished = clock()
    stamp = _digest({"model": model.model_id, "at": started.isoformat()})
    record = TrainingRecord(
        training_id=f"training-{stamp[:ID_HASH_CHARS]}",
        model_id=model.model_id,
        dataset_id=dataset.dataset_id,
        configuration={},
        seed=None,
        fit_partitions=["train"],
        library_version=None,
        environment=dict(environment),
        started_at=started,
        finished_at=finished,
        duration_s=duration,
        train_rows=len(train_rows),
        train_mae_s=errors,
    )
    return TrainedMedian(model, record)


def publish_training(
    workspace: Path,
    trained: TrainedMedian,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> PublishedTraining:
    """Publica el modelo y su registro en una carpeta nueva y de solo lectura.

    Raises:
        DomainError: PATH_NOT_ALLOWED si el caso no sirve como nombre de carpeta; RUN_EXISTS si
            la carpeta ya existe.
    """
    model, record = trained.model, trained.record
    if SAFE_FOLDER.fullmatch(model.case_id) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            "el identificador del caso no sirve como nombre de carpeta",
            "case_id",
        )
    model_bytes, record_bytes = _json_bytes(model), _json_bytes(record)
    created = clock()
    manifest = TrainingManifest(
        created_at=created,
        training_id=record.training_id,
        model_id=model.model_id,
        dataset_id=model.dataset_id,
        case_id=model.case_id,
        algorithm=model.algorithm,
        files={MODEL_FILE: sha256_bytes(model_bytes), TRAINING_FILE: sha256_bytes(record_bytes)},
    )
    name = f"{created:%Y%m%dT%H%M%SZ}_{manifest.files[TRAINING_FILE][:SHORT_HASH_CHARS]}"
    folder = workspace / TRAININGS / model.case_id / name
    try:
        publish_files(
            folder,
            {
                MODEL_FILE: model_bytes,
                TRAINING_FILE: record_bytes,
                MANIFEST_FILE: _json_bytes(manifest),
            },
        )
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return PublishedTraining(folder, manifest, trained)


def _read(folder: Path, name: str) -> bytes:
    try:
        with (folder / name).open("rb") as stream:
            data = read_at_most(stream, MAX_FILE_BYTES + 1)
    except OSError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no se puede leer ({type(error).__name__})", name
        ) from error
    if len(data) > MAX_FILE_BYTES:
        raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "es demasiado grande", name)
    return data


def _parsed[M: FrozenModel](
    folder: Path, name: str, manifest: TrainingManifest, kind: type[M]
) -> M:
    data = _read(folder, name)
    if sha256_bytes(data) != manifest.files[name]:
        raise TrazabilidadError(ErrorCode.HASH_MISMATCH, "un archivo fue modificado", name)
    try:
        return kind.model_validate_json(data)
    except ValidationError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no es válido ({error.error_count()} problemas)", name
        ) from error


def read_training(folder: Path) -> StoredTraining:
    """El entrenamiento de ``folder``, después de verificar la carpeta, las huellas y el manifiesto.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si hay enlaces; INPUT_SCHEMA si falta algo, no es
            válido o no coincide con su manifiesto; HASH_MISMATCH si un archivo cambió.
    """
    manifest = read_verified(folder, MANIFEST_FILE, TrainingManifest, lambda m: m.files)
    if manifest.algorithm != "median" or set(manifest.files) != {MODEL_FILE, TRAINING_FILE}:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el manifiesto no lista el modelo y su registro", MANIFEST_FILE
        )
    model = _parsed(folder, MODEL_FILE, manifest, MedianModel)
    record = _parsed(folder, TRAINING_FILE, manifest, TrainingRecord)
    if median_model_id(model) != model.model_id:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH, "el modelo no corresponde a su identificador", MODEL_FILE
        )
    same = (
        model.model_id == manifest.model_id == record.model_id
        and record.training_id == manifest.training_id
        and model.dataset_id == manifest.dataset_id == record.dataset_id
    )
    if not same:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA,
            "el modelo, su registro y el manifiesto no coinciden",
            MANIFEST_FILE,
        )
    return StoredTraining(manifest, model, record)
