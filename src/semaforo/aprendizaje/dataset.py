"""Armar el conjunto de entrenamiento y validación, sin la prueba (DEV16 F2; D11, D12, D22; HU09).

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

El formato del conjunto, publicarlo y leerlo están en ``semaforo.aprendizaje.dataset_format``
(DEV18 F1): quien solo usa un conjunto armado no carga las referencias. Aquí se vuelven a ofrecer
los mismos nombres.
"""

from pathlib import Path

from pydantic import ValidationError

from semaforo.aprendizaje.dataset_format import (
    DATASET_FILE,
    DATASETS,
    MANIFEST_FILE,
    Assignment,
    Dataset,
    DatasetManifest,
    DatasetRow,
    ExcludedLabel,
    PublishedDataset,
    StoredDataset,
    dataset_content_id,
    publish_dataset,
    read_dataset,
)
from semaforo.aprendizaje.features import (
    demand_inputs,
    input_order,
    output_order,
    summary_order,
    vector_order,
)
from semaforo.aprendizaje.split_access import development_view
from semaforo.aprendizaje.split_store import StoredSplit, validate_split
from semaforo.datos.scenario_set import ScenarioSet
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import Scenario
from semaforo.referencias.label import LabelManifest, StoredLabel, read_label
from semaforo.trazabilidad.fs import INCOMPLETE_DIR, TEMP_PREFIX, is_plain_folder, read_at_most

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

LABEL_MANIFEST = "manifiesto.json"
MAX_LABEL_MANIFEST_BYTES = 64 * 1024


def _bad(message: str, field: str | None = None) -> DomainError:
    return DomainError(ErrorCode.INPUT_SCHEMA, message, field)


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
    return Dataset.model_validate({"dataset_id": dataset_content_id(fields), **fields})
