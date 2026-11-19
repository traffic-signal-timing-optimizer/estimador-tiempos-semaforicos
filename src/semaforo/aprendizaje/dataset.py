"""Conjunto de entrenamiento y validación, sin la prueba (DEV16 F2; D11, D12 y D22 de F0; HU09).

``build_dataset`` arma el conjunto desde la **vista de desarrollo** de la partición (DEV12,
``development_view``): una fila por escenario de entrenamiento o de validación con referencia, con
sus entradas (``features``) y sus salidas (la duración de cada tramo variable de su etiqueta).

**La prueba no se lee** (ADR07, QA15). De cada etiqueta publicada se lee primero solo su
manifiesto, para saber de qué escenario es; el contenido (``label.json``) se abre y se verifica
únicamente si el escenario es de entrenamiento o de validación. Cambiar una etiqueta de la prueba
no cambia el conjunto ni su huella.

Un escenario de desarrollo sin referencia (``no_reference``) no se descarta en silencio: queda en
``excluded`` con su motivo. Un escenario de desarrollo sin etiqueta del protocolo, o con dos, es
un error.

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

from semaforo.aprendizaje.features import (
    demand_inputs,
    input_order,
    output_order,
    summary_order,
    vector_order,
)
from semaforo.aprendizaje.split_access import development_view
from semaforo.aprendizaje.split_store import StoredSplit, validate_split
from semaforo.datos.scenario_set import SAFE_FOLDER, ScenarioSet
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import Scenario
from semaforo.referencias.label import LabelManifest, StoredLabel, read_label
from semaforo.trazabilidad.fs import (
    INCOMPLETE_DIR,
    TEMP_PREFIX,
    is_plain_folder,
    publish_files,
    read_at_most,
)
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "DATASETS",
    "DATASET_FILE",
    "MANIFEST_FILE",
    "Dataset",
    "DatasetManifest",
    "DatasetRow",
    "ExcludedLabel",
    "PublishedDataset",
    "StoredDataset",
    "build_dataset",
    "publish_dataset",
    "read_dataset",
]

DATASETS = "derivados/conjuntos"
DATASET_FILE = "conjunto.json"
MANIFEST_FILE = "manifiesto.json"
LABEL_MANIFEST = "manifiesto.json"
SHORT_HASH_CHARS = 8
ID_HASH_CHARS = 16
MAX_DATASET_BYTES = 16 * 1024 * 1024
MAX_LABEL_MANIFEST_BYTES = 64 * 1024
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


def _bad(message: str, field: str | None = None) -> DomainError:
    return DomainError(ErrorCode.INPUT_SCHEMA, message, field)


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


# --- etiquetas, sin leer la prueba ------------------------------------------------------------


def _label_folders(labels_root: Path) -> list[Path]:
    if not is_plain_folder(labels_root):
        return []
    return [
        child
        for child in sorted(labels_root.iterdir())
        if is_plain_folder(child)
        and not child.name.startswith((".", TEMP_PREFIX))
        and child.name != INCOMPLETE_DIR
    ]


def _manifest_only(folder: Path) -> LabelManifest | None:
    """El manifiesto de una etiqueta, sin abrir ni verificar sus demás archivos.

    Solo dice de qué escenario y protocolo es. Si no se puede leer, la carpeta no cuenta: si
    fuera de desarrollo, faltará su etiqueta y el armado lo dirá.
    """
    path = folder / LABEL_MANIFEST
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with path.open("rb") as stream:
            data = read_at_most(stream, MAX_LABEL_MANIFEST_BYTES + 1)
        if len(data) > MAX_LABEL_MANIFEST_BYTES:
            return None
        return LabelManifest.model_validate_json(data)
    except (OSError, ValidationError):
        return None


def _development_labels(
    labels_root: Path, case: Case, protocol_id: str, wanted: set[str]
) -> dict[str, StoredLabel]:
    """La etiqueta del protocolo de cada escenario de ``wanted`` (y de ningún otro)."""
    found: dict[str, list[Path]] = {}
    for folder in _label_folders(labels_root):
        manifest = _manifest_only(folder)
        if (
            manifest is None
            or manifest.scenario_id not in wanted
            or manifest.protocol_id != protocol_id
            or manifest.case_id != case.case_id
        ):
            continue
        found.setdefault(manifest.scenario_id, []).append(folder)
    repeated = sorted(scenario for scenario, folders in found.items() if len(folders) > 1)
    if repeated:
        raise _bad(f"hay más de una etiqueta del protocolo para: {', '.join(repeated)}", "labels")
    missing = sorted(wanted - set(found))
    if missing:
        raise _bad(f"falta la etiqueta del protocolo para: {', '.join(missing)}", "labels")
    labels: dict[str, StoredLabel] = {}
    for scenario_id, (folder,) in found.items():
        stored = read_label(folder)
        if stored.label.case_version != case.case_version:
            raise _bad(
                f"la etiqueta de «{scenario_id}» es de la versión «{stored.label.case_version}» "
                f"del caso y el conjunto es de la «{case.case_version}»",
                "labels",
            )
        labels[scenario_id] = stored
    return labels


# --- armar ------------------------------------------------------------------------------------


def _targets(stored: StoredLabel, outputs: list[str]) -> list[float]:
    plan = stored.label.plan
    if plan is None:  # pragma: no cover - lo impide el contrato de la etiqueta
        raise _bad("una etiqueta con referencia sin plan", "labels")
    absent = [slot for slot in outputs if slot not in plan.slot_durations_s]
    if absent:
        raise _bad(
            f"la etiqueta «{stored.label.label_id}» no tiene los tramos {', '.join(absent)}",
            "labels",
        )
    return [float(plan.slot_durations_s[slot]) for slot in outputs]


def _content_id(fields: Mapping[str, object]) -> str:
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"dataset-{sha256_bytes(text.encode('utf-8'))[:ID_HASH_CHARS]}"


def build_dataset(
    case: Case,
    scenario_set: ScenarioSet,
    stored_split: StoredSplit,
    labels_root: Path,
    protocol_id: str,
) -> Dataset:
    """El conjunto de entrenamiento y validación de ``stored_split`` (ver el módulo).

    ``labels_root`` es la carpeta de etiquetas del caso (``<datos>/derivados/referencias/<caso>``).

    Raises:
        SplitInvalidError: si la partición no es la del conjunto de escenarios.
        DomainError: INPUT_SCHEMA si el caso no es el del conjunto, falta o sobra una etiqueta de
            desarrollo, o una demanda no sirve como entrada (no se imputa nada).
    """
    validate_split(stored_split, scenario_set)
    set_manifest = scenario_set.manifest
    if (set_manifest.case_id, set_manifest.case_version) != (case.case_id, case.case_version):
        raise _bad("el conjunto de escenarios es de otro caso o de otra versión", "case")
    view = development_view(stored_split.split)
    assignment_of: dict[str, Assignment] = {
        **dict.fromkeys(view.train_ids, "train"),
        **dict.fromkeys(view.validation_ids, "validation"),
    }
    scenarios: dict[str, Scenario] = {
        scenario.scenario_id: scenario
        for scenario in scenario_set.scenarios
        if scenario.scenario_id in assignment_of
    }
    labels = _development_labels(labels_root, case, protocol_id, set(assignment_of))
    outputs = output_order(case)
    rows: list[DatasetRow] = []
    excluded: list[ExcludedLabel] = []
    for scenario_id in (*view.train_ids, *view.validation_ids):
        scenario = scenarios[scenario_id]
        stored = labels[scenario_id]
        assignment = assignment_of[scenario_id]
        if stored.label.status == "no_reference":
            excluded.append(
                ExcludedLabel(
                    scenario_id=scenario_id,
                    group_id=scenario.group_id,
                    label_id=stored.label.label_id,
                    assignment=assignment,
                    status="no_reference",
                    reason=stored.label.reason or "sin motivo",
                )
            )
            continue
        rows.append(
            DatasetRow(
                scenario_id=scenario_id,
                group_id=scenario.group_id,
                label_id=stored.label.label_id,
                assignment=assignment,
                features=demand_inputs(case, scenario.request.demand),
                targets=_targets(stored, outputs),
            )
        )
    fields: dict[str, object] = {
        "case_id": case.case_id,
        "case_version": case.case_version,
        "split_id": stored_split.split.split_id,
        "scenario_set_content_id": set_manifest.content_id,
        "protocol_id": protocol_id,
        "input_order": input_order(case),
        "vector_inputs": len(vector_order(case)),
        "summary_inputs": len(summary_order(case)),
        "output_order": outputs,
        "fixed_s": sum(slot.min_s for slot in case.slots if slot.kind == "fixed"),
        "rows": [row.model_dump(mode="json") for row in rows],
        "excluded": [item.model_dump(mode="json") for item in excluded],
    }
    return Dataset.model_validate({"dataset_id": _content_id(fields), **fields})


# --- publicar y leer --------------------------------------------------------------------------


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
    if _content_id(content) != dataset.dataset_id:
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
