"""Formato del conjunto de entrenamiento y validación: sus campos, publicarlo y leerlo (DEV16 F2).

Lo que necesita quien **usa** un conjunto ya armado (el entrenamiento, el paquete del modelo y la
consulta). Armarlo desde las etiquetas es de ``semaforo.aprendizaje.dataset``, que sí lee las
referencias. Este módulo no depende de la simulación, de la búsqueda ni de la evaluación (I2 de
DEV17; DEV18 F1).

``publish_dataset`` lo publica de una vez, sin sobrescribir, en
``<datos>/derivados/conjuntos/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/`` (``conjunto.json`` y
``manifiesto.json``); ``read_dataset`` lo vuelve a leer verificando las huellas.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.fs import publish_files, read_at_most
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "DATASETS",
    "DATASET_FILE",
    "MANIFEST_FILE",
    "Assignment",
    "Dataset",
    "DatasetManifest",
    "DatasetRow",
    "ExcludedLabel",
    "PublishedDataset",
    "StoredDataset",
    "dataset_content_id",
    "publish_dataset",
    "read_dataset",
]

DATASETS = "derivados/conjuntos"
DATASET_FILE = "conjunto.json"
MANIFEST_FILE = "manifiesto.json"
SHORT_HASH_CHARS = 8
ID_HASH_CHARS = 16
MAX_DATASET_BYTES = 16 * 1024 * 1024
Assignment = Literal["train", "validation"]


class DatasetRow(FrozenModel):
    """Un escenario con referencia: sus entradas y sus salidas, en el orden del conjunto."""

    scenario_id: str
    group_id: str
    label_id: str
    assignment: Assignment
    features: list[float]
    targets: list[float]


class ExcludedLabel(FrozenModel):
    """Un escenario de desarrollo que no entra al ajuste, con su motivo."""

    scenario_id: str
    group_id: str
    label_id: str
    assignment: Assignment
    status: Literal["no_reference"]
    reason: str


class Dataset(FrozenModel):
    """El conjunto: qué etiquetas, de qué partición y en qué orden de entradas y salidas."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    dataset_id: str
    case_id: str
    case_version: str
    split_id: str
    scenario_set_content_id: str
    protocol_id: str
    input_order: list[str]
    vector_inputs: int = Field(ge=1)
    summary_inputs: int = Field(ge=0)
    output_order: list[str]
    fixed_s: float = Field(ge=0)
    rows: list[DatasetRow]
    excluded: list[ExcludedLabel]

    def rows_of(self, assignment: Assignment) -> list[DatasetRow]:
        """Las filas de ``assignment``, en el orden de la partición."""
        return [row for row in self.rows if row.assignment == assignment]


class DatasetManifest(FrozenModel):
    """Manifiesto de un conjunto publicado."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    dataset_id: str
    case_id: str
    case_version: str
    split_id: str
    protocol_id: str
    counts: dict[str, int]
    files: dict[str, str]


@dataclass(frozen=True)
class PublishedDataset:
    """El conjunto recién publicado: su carpeta y su manifiesto."""

    folder: Path
    manifest: DatasetManifest
    dataset: Dataset


@dataclass(frozen=True)
class StoredDataset:
    """Un conjunto leído y verificado."""

    manifest: DatasetManifest
    dataset: Dataset


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


def dataset_content_id(fields: Mapping[str, object]) -> str:
    """El identificador del conjunto: la huella de su contenido sin ``dataset_id`` ni versión."""
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"dataset-{sha256_bytes(text.encode('utf-8'))[:ID_HASH_CHARS]}"


def publish_dataset(
    workspace: Path,
    dataset: Dataset,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> PublishedDataset:
    """Publica ``dataset`` en una carpeta nueva y de solo lectura (ver el módulo).

    Raises:
        DomainError: PATH_NOT_ALLOWED si el caso no sirve como nombre de carpeta; RUN_EXISTS si
            la carpeta ya existe.
    """
    if SAFE_FOLDER.fullmatch(dataset.case_id) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            "el identificador del caso no sirve como nombre de carpeta",
            "case_id",
        )
    data = _json_bytes(dataset)
    digest = sha256_bytes(data)
    created = clock()
    manifest = DatasetManifest(
        created_at=created,
        dataset_id=dataset.dataset_id,
        case_id=dataset.case_id,
        case_version=dataset.case_version,
        split_id=dataset.split_id,
        protocol_id=dataset.protocol_id,
        counts={
            "train": len(dataset.rows_of("train")),
            "validation": len(dataset.rows_of("validation")),
            "excluded": len(dataset.excluded),
        },
        files={DATASET_FILE: digest},
    )
    name = f"{created:%Y%m%dT%H%M%SZ}_{digest[:SHORT_HASH_CHARS]}"
    folder = workspace / DATASETS / dataset.case_id / name
    try:
        publish_files(folder, {DATASET_FILE: data, MANIFEST_FILE: _json_bytes(manifest)})
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return PublishedDataset(folder, manifest, dataset)


def read_dataset(folder: Path) -> StoredDataset:
    """El conjunto de ``folder``, después de verificar la carpeta, las huellas y el manifiesto.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si hay enlaces; INPUT_SCHEMA si falta algo, no es
            válido o no coincide con su manifiesto; HASH_MISMATCH si un archivo cambió.
    """
    manifest = read_verified(folder, MANIFEST_FILE, DatasetManifest, lambda m: m.files)
    if set(manifest.files) != {DATASET_FILE}:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el manifiesto no lista el conjunto", MANIFEST_FILE
        )
    try:
        with (folder / DATASET_FILE).open("rb") as stream:
            data = read_at_most(stream, MAX_DATASET_BYTES + 1)
    except OSError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no se puede leer ({type(error).__name__})", DATASET_FILE
        ) from error
    if len(data) > MAX_DATASET_BYTES:
        raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "es demasiado grande", DATASET_FILE)
    if sha256_bytes(data) != manifest.files[DATASET_FILE]:
        raise TrazabilidadError(ErrorCode.HASH_MISMATCH, "un archivo fue modificado", DATASET_FILE)
    try:
        dataset = Dataset.model_validate_json(data)
    except ValidationError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA,
            f"el conjunto no es válido ({error.error_count()} problemas)",
            DATASET_FILE,
        ) from error
    content = dataset.model_dump(mode="json")
    del content["dataset_id"], content["schema_version"]
    if dataset_content_id(content) != dataset.dataset_id:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH,
            "el contenido del conjunto no corresponde a su identificador",
            DATASET_FILE,
        )
    same = (
        dataset.dataset_id == manifest.dataset_id
        and dataset.case_id == manifest.case_id
        and dataset.split_id == manifest.split_id
        and dataset.protocol_id == manifest.protocol_id
    )
    if not same:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el conjunto no coincide con su manifiesto", DATASET_FILE
        )
    return StoredDataset(manifest, dataset)
