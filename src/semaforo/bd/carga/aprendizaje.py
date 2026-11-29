"""Unidades del aprendizaje: conjunto, entrenamientos, selección (DEV16) y paquetes (DEV17).

- **Conjunto** (``datos/derivados/conjuntos/<caso>/<carpeta>``): ``aprendizaje.conjuntos`` y una
  fila de ``conjunto_etiquetas`` por etiqueta de entrenamiento o validación que entra (la base
  rechaza una de prueba). Espera a la partición y a las etiquetas.
- **Entrenamiento** (``datos/derivados/entrenamientos/<caso>/<carpeta>``): ``entrenamientos``, su
  entorno y el error en entrenamiento por tramo (``metricas_modelo``). Espera a su conjunto. Los
  regresores de XGBoost y la validación cruzada se registran como archivos con su huella: no dan
  filas (la base no guarda modelos, ADR08 precisión 3).
- **Selección** (``datos/derivados/selecciones/<caso>/<carpeta>``): los dos modelos comparados
  (``modelos``, en borrador hasta el paquete de DEV17), su error por escenario de validación antes y
  después de la corrección, sus métricas de validación (error, factibilidad, cobertura, rechazos y
  fallos, con numerador y denominador) y la decisión (``seleccion``). Espera a los entrenamientos.
- **Paquete** (``datos/derivados/paquetes/<caso>/<carpeta>``, DEV17 F4): una fila nueva de
  ``modelos`` con el identificador del paquete, su dominio y la huella del paquete. Espera a su
  entrenamiento.

Cada archivo que da filas se lee una vez, se comprueba con la huella de su manifiesto y las filas
salen de esos mismos bytes. Antes se lee la carpeta entera con su lector oficial.

**El clasificador de planes (ADR13) todavía no entra.** El esquema de la base solo admite la mediana
y XGBoost de regresión. Su entrenamiento, su paquete y una selección en la que compite se rechazan
con ese motivo (la unidad queda excluida y la carga sigue); se cargarán cuando cambie el esquema.
"""

import math
from collections.abc import Mapping, Sequence
from pathlib import Path

from semaforo.aprendizaje.boosting import CROSS_VALIDATION_FILE, read_xgboost
from semaforo.aprendizaje.bundle import (
    DOMAIN_FILE,
    MODEL_MANIFEST_FILE,
    BundleManifest,
    ModelManifest,
    read_bundle,
)
from semaforo.aprendizaje.dataset import DATASET_FILE, DATASETS, Dataset, read_dataset
from semaforo.aprendizaje.model_selection import (
    ALL,
    SELECTION_FILE,
    ModelSelection,
    Proposal,
    read_selection,
)
from semaforo.aprendizaje.train import (
    MODEL_FILE,
    TRAINING_FILE,
    TRAININGS,
    TrainingManifest,
    TrainingRecord,
    read_training,
)
from semaforo.bd.carga import identidad
from semaforo.bd.carga.corridas import entorno_row
from semaforo.bd.carga.fuentes import children
from semaforo.bd.carga.modelo import (
    DATA_ROOT,
    CargaError,
    FileRecord,
    Row,
    Unit,
    read_file,
    verified_record,
)
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode

__all__ = ["ALGORITHMS", "bundle_unit", "dataset_unit", "selection_unit", "training_unit"]

MANIFEST = "manifiesto.json"
# Los nombres de algoritmo de la base (esquema de DEV31).
ALGORITHMS = {"median": "median", "xgboost": "xgboost_per_output"}
CALCULATION = "dev16-f4"


def _admitted(algorithm: str, folder: str) -> None:
    """Exige un algoritmo que el esquema de la base admite (ver el módulo; ADR13)."""
    if algorithm not in ALGORITHMS and algorithm not in ALGORITHMS.values():
        raise CargaError(
            ErrorCode.INPUT_SCHEMA,
            f"el esquema de la base todavía no admite el algoritmo «{algorithm}» (ADR13): se "
            "cargará cuando cambie el esquema",
            folder,
        )


def _case(cases: Mapping[tuple[str, str], Case], case_id: str, version: str, folder: str) -> None:
    if (case_id, version) not in cases:
        raise CargaError(ErrorCode.INPUT_SCHEMA, f"falta el caso {case_id}", folder)


def _manifest(workspace: Path, folder: str) -> FileRecord:
    record, _ = read_file(workspace, DATA_ROOT, f"{folder}/{MANIFEST}", "manifest")
    return record


# --- conjunto -------------------------------------------------------------------------------------


def dataset_unit(workspace: Path, folder: str, cases: Mapping[tuple[str, str], Case]) -> Unit:
    """La unidad de un conjunto de desarrollo publicado."""
    stored = read_dataset(workspace / folder)
    manifest = _manifest(workspace, folder)
    record, data = read_file(
        workspace,
        DATA_ROOT,
        f"{folder}/{DATASET_FILE}",
        "dataset",
        expected=stored.manifest.files[DATASET_FILE],
        manifest=manifest.artifact_id,
    )
    dataset = Dataset.model_validate_json(data)
    _case(cases, dataset.case_id, dataset.case_version, folder)
    unit = Unit(key=f"conjunto_aprendizaje:{folder}", kind="dataset")
    unit.add_file(manifest)
    unit.add_file(record)
    unit.need(
        "experimento.particiones",
        {"particion_id": dataset.split_id},
        f"falta la partición {dataset.split_id}",
    )
    for row in dataset.rows:
        unit.need(
            "simulacion.etiquetas",
            {"etiqueta_id": row.label_id},
            f"falta la etiqueta {row.label_id} de {row.scenario_id}",
        )
    unit.add(
        "aprendizaje.conjuntos",
        {
            "conjunto_id": dataset.dataset_id,
            "particion_id": dataset.split_id,
            "caso_id": dataset.case_id,
            "caso_version": dataset.case_version,
            "orden_entradas": dataset.input_order,
            "orden_salidas": dataset.output_order,
            "etiquetas_entrenamiento": len(dataset.rows_of("train")),
            "etiquetas_validacion": len(dataset.rows_of("validation")),
            "etiquetas_excluidas": len(dataset.excluded),
            "motivos_exclusion": [item.model_dump(mode="json") for item in dataset.excluded],
            "huella_conjunto": record.sha256,
            "creado_en": stored.manifest.created_at,
        },
        record,
    )
    for row in dataset.rows:
        unit.add(
            "aprendizaje.conjunto_etiquetas",
            {
                "conjunto_id": dataset.dataset_id,
                "etiqueta_id": row.label_id,
                "asignacion": row.assignment,
            },
            record,
        )
    return unit


# --- entrenamiento --------------------------------------------------------------------------------


NOT_RECORDED = "no registrado en el entrenamiento"


def _with_required(environment: Mapping[str, str]) -> dict[str, str]:
    """El entorno de un entrenamiento con las dos columnas que la base exige.

    El registro de DEV16 F2 y F3 guarda el commit, el equipo y la memoria, pero no la versión de
    Python ni el sistema operativo. No se inventan: quedan como «no registrado».
    """
    return {"python": NOT_RECORDED, "os": NOT_RECORDED, **environment}


def _training_manifest(workspace: Path, folder: str) -> tuple[FileRecord, TrainingManifest]:
    record, data = read_file(workspace, DATA_ROOT, f"{folder}/{MANIFEST}", "manifest")
    return record, TrainingManifest.model_validate_json(data)


def training_unit(workspace: Path, folder: str, cases: Mapping[tuple[str, str], Case]) -> Unit:
    """La unidad de un entrenamiento publicado (mediana o XGBoost)."""
    manifest_record, manifest = _training_manifest(workspace, folder)
    _admitted(manifest.algorithm, folder)
    if manifest.algorithm == "median":
        stored = read_training(workspace / folder)
        model, split_id = stored.model, stored.model.split_id
        case_id, version = model.case_id, model.case_version
    else:
        boosted = read_xgboost(workspace / folder)
        model, split_id = boosted.model, boosted.model.split_id
        case_id, version = model.case_id, model.case_version
    _case(cases, case_id, version, folder)
    unit = Unit(key=f"entrenamiento:{folder}", kind="training")
    unit.add_file(manifest_record)
    record_file, data = read_file(
        workspace,
        DATA_ROOT,
        f"{folder}/{TRAINING_FILE}",
        "training",
        expected=manifest.files[TRAINING_FILE],
        manifest=manifest_record.artifact_id,
    )
    record = TrainingRecord.model_validate_json(data)
    unit.add_file(record_file)
    others = sorted(name for name in manifest.files if name != TRAINING_FILE)
    for name in others:
        kind = (
            "model"
            if name == MODEL_FILE
            else "cross_validation"
            if name == CROSS_VALIDATION_FILE
            else "booster"
        )
        unit.add_file(
            verified_record(
                workspace,
                DATA_ROOT,
                f"{folder}/{name}",
                kind,
                manifest.files[name],
                manifest_record.artifact_id,
            )
        )
    unit.need(
        "aprendizaje.conjuntos",
        {"conjunto_id": record.dataset_id},
        f"falta el conjunto {record.dataset_id}",
    )
    environment = entorno_row(_with_required(record.environment))
    unit.add("control.entornos", environment, record_file)
    unit.add(
        "aprendizaje.entrenamientos",
        {
            "entrenamiento_id": record.training_id,
            "conjunto_id": record.dataset_id,
            "algoritmo": ALGORITHMS[record.algorithm],
            "configuracion": record.configuration,
            "semilla": record.seed,
            "particiones_entrenamiento": list(record.fit_partitions),
            "politica_reajuste": record.refit_policy,
            "version_libreria": record.library_version,
            "entorno_id": environment["entorno_id"],
            "estado": record.status,
            "inicio": record.started_at,
            "fin": record.finished_at,
            "duracion_s": record.duration_s,
        },
        record_file,
    )
    for scope, value in record.train_mae_s.items():
        unit.add(
            "aprendizaje.metricas_modelo",
            _metric(record.training_id, split_id, "train", "mae", scope, value, "s"),
            record_file,
        )
    return unit


def _metric(  # noqa: PLR0913, PLR0917  (cada columna de la métrica)
    training_id: str,
    split_id: str,
    assignment: str,
    metric: str,
    scope: str,
    value: float | None,
    unit: str,
    numerator: int | None = None,
    denominator: int | None = None,
) -> Row:
    return {
        "entrenamiento_id": training_id,
        "particion_id": split_id,
        "asignacion": assignment,
        "metrica": metric,
        "alcance": scope,
        "valor": value,
        "unidad": unit,
        "numerador": numerator,
        "denominador": denominator,
        "version_calculo": CALCULATION,
    }


# --- selección ------------------------------------------------------------------------------------


def _training_folders(workspace: Path, case_id: str) -> dict[str, str]:
    """La carpeta de cada entrenamiento publicado del caso, por su identificador."""
    found: dict[str, str] = {}
    for folder in children(workspace / TRAININGS / case_id):
        relative = folder.relative_to(workspace).as_posix()
        try:
            _, manifest = _training_manifest(workspace, relative)
        except (DomainError, ValueError):
            continue
        found[manifest.training_id] = relative
    return found


def _model_row(workspace: Path, folder: str, selection: ModelSelection) -> tuple[Row, str, str]:
    """La fila de ``aprendizaje.modelos`` de un entrenamiento, su modelo y su algoritmo."""
    _, manifest = _training_manifest(workspace, folder)
    _admitted(manifest.algorithm, folder)
    if manifest.algorithm == "median":
        stored = read_training(workspace / folder)
        model_id, inputs, outputs = (
            stored.model.model_id,
            stored.model.input_order,
            stored.model.output_order,
        )
        record, libraries = stored.record, {}
        split_id, dataset_id = stored.model.split_id, stored.model.dataset_id
    else:
        boosted = read_xgboost(workspace / folder)
        model_id, inputs, outputs = (
            boosted.model.model_id,
            boosted.model.input_order,
            boosted.model.output_order,
        )
        record, libraries = boosted.record, {"xgboost": boosted.model.library_version}
        split_id, dataset_id = boosted.model.split_id, boosted.model.dataset_id
    if dataset_id != selection.dataset_id or split_id != selection.split_id:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA, "el modelo no es del conjunto de la selección", folder
        )
    row: Row = {
        "modelo_id": model_id,
        "estado_manifiesto": "draft",
        "caso_id": selection.case_id,
        "caso_version": selection.case_version,
        "algoritmo": ALGORITHMS[manifest.algorithm],
        "orden_entradas": inputs,
        "orden_tramos_variables": outputs,
        "version_reglas": selection.rules_version,
        "particion_id": split_id,
        "conjunto_id": dataset_id,
        "entrenamiento_id": record.training_id,
        "particiones_entrenamiento": list(record.fit_partitions),
        "archivos": {f"{folder}/{name}": sha for name, sha in sorted(manifest.files.items())},
        "entorno": {**record.environment, **libraries},
        "dominio": None,
        "huella_paquete": None,
    }
    return row, model_id, manifest.algorithm


def _scenario_errors(
    model_id: str, proposal: Proposal, scenario: str, outputs: Sequence[str], fixed_s: float
) -> list[Row]:
    rows: list[Row] = []
    original = proposal.original_s or {}
    final = proposal.final_s or {}
    for output in [*outputs, "cycle"]:
        if output == "cycle":
            reference = math.fsum(proposal.label_s.values()) + fixed_s
            predicted = proposal.cycle_original_s
            corrected = proposal.cycle_final_s
        else:
            reference = proposal.label_s[output]
            predicted = original.get(output)
            corrected = final.get(output) if proposal.admissible else None
        rows.append(
            {
                "modelo_id": model_id,
                "escenario_id": scenario,
                "salida": output,
                "etiqueta_id": proposal.label_id,
                "predicho_original_s": predicted,
                "predicho_final_s": corrected,
                "referencia_s": reference,
                "error_original_s": None if predicted is None else predicted - reference,
                "error_final_s": None if corrected is None else corrected - reference,
                "estado_prediccion": proposal.status,
            }
        )
    return rows


def _validation_metrics(training_id: str, selection: ModelSelection, name: str) -> list[Row]:
    summary = next(c for c in selection.candidates if c.name == name)
    counts = summary.status_counts
    evaluated = counts["accepted"] + counts["corrected"] + counts["rejected"]
    admissible = counts["accepted"] + counts["corrected"]
    split = selection.split_id
    rows = [
        _metric(training_id, split, "validation", "mae", scope, value, "s")
        for scope, value in summary.mae_final_s.items()
    ]
    rows += [
        _metric(
            training_id,
            split,
            "validation",
            "feasibility_original",
            ALL,
            None if evaluated == 0 else counts["accepted"] / evaluated,
            "fracción",
            counts["accepted"],
            evaluated,
        ),
        _metric(
            training_id,
            split,
            "validation",
            "feasibility_final",
            ALL,
            summary.feasibility_after,
            "fracción",
            admissible,
            evaluated,
        ),
        _metric(
            training_id,
            split,
            "validation",
            "coverage",
            ALL,
            summary.coverage,
            "fracción",
            admissible,
            summary.scenarios,
        ),
        _metric(
            training_id,
            split,
            "validation",
            "rejections",
            ALL,
            float(counts["rejected"]),
            "casos",
            counts["rejected"],
            summary.scenarios,
        ),
        _metric(
            training_id,
            split,
            "validation",
            "inference_failures",
            ALL,
            float(counts["failed"] + counts["invalid_input"]),
            "casos",
            counts["failed"] + counts["invalid_input"],
            summary.scenarios,
        ),
    ]
    return rows


def selection_unit(workspace: Path, folder: str, cases: Mapping[tuple[str, str], Case]) -> Unit:
    """La unidad de una selección publicada."""
    stored = read_selection(workspace / folder)
    manifest = _manifest(workspace, folder)
    record, data = read_file(
        workspace,
        DATA_ROOT,
        f"{folder}/{SELECTION_FILE}",
        "selection",
        expected=stored.manifest.files[SELECTION_FILE],
        manifest=manifest.artifact_id,
    )
    selection = ModelSelection.model_validate_json(data)
    _case(cases, selection.case_id, selection.case_version, folder)
    if selection.winner_model_id is None:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA, "la selección no eligió ningún modelo: no se carga", folder
        )
    competing = [c.name for c in selection.candidates if c.competes]
    for name in competing:
        _admitted(name, folder)
    unit = Unit(key=f"seleccion:{folder}", kind="selection")
    unit.add_file(manifest)
    unit.add_file(record)
    folders = _training_folders(workspace, selection.case_id)
    unit.need(
        "experimento.protocolos",
        {"protocolo_id": selection.protocol_id},
        f"falta el protocolo {selection.protocol_id}",
    )
    outputs, fixed_s = _dataset_shape(workspace, selection)
    known = identidad.current(workspace)
    for name in competing:
        summary = next(c for c in selection.candidates if c.name == name)
        training_id = summary.training_id
        if training_id is None or training_id not in folders:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA, f"falta el entrenamiento de {name}: {training_id}", folder
            )
        unit.need(
            "aprendizaje.entrenamientos",
            {"entrenamiento_id": training_id},
            f"falta el entrenamiento {training_id}",
        )
        row, model_id, _ = _model_row(workspace, folders[training_id], selection)
        if model_id != summary.model_id:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA, f"el modelo de {name} no es el de la selección", folder
            )
        unit.add("aprendizaje.modelos", row, record)
        for proposal in selection.proposals:
            if proposal.candidate == name:
                found = known.in_split(selection.split_id, proposal.scenario_id)
                key = proposal.scenario_id if found is None else found.key
                for error in _scenario_errors(model_id, proposal, key, outputs, fixed_s):
                    unit.add("aprendizaje.errores_por_escenario", error, record)
        for metric in _validation_metrics(training_id, selection, name):
            unit.add("aprendizaje.metricas_modelo", metric, record)
    unit.add(
        "aprendizaje.seleccion",
        {
            "seleccion_id": selection.selection_id,
            "particion_id": selection.split_id,
            "protocolo_id": selection.protocol_id,
            "huella_seleccion": record.sha256,
            "criterios": {
                "orden": selection.criteria,
                "margen_demora_s": selection.delay_margin_s,
                "margen_precision_s": selection.precision_margin_s,
                "regla_semillas": selection.selection_rule,
                "semillas": selection.seeds,
                "resultados": [r.model_dump(mode="json") for r in selection.results],
                "intervalos": [i.model_dump(mode="json") for i in selection.intervals],
            },
            "candidatos": [c.model_dump(mode="json") for c in selection.candidates],
            "modelo_ganador_id": selection.winner_model_id,
            "motivo": selection.reason,
            "decidido_en": stored.manifest.created_at,
        },
        record,
    )
    return unit


def _dataset_shape(workspace: Path, selection: ModelSelection) -> tuple[list[str], float]:
    """El orden de salidas y los segundos fijos del conjunto de la selección (para el ciclo)."""
    for folder in children(workspace / DATASETS / selection.case_id):
        try:
            stored = read_dataset(folder)
        except DomainError:
            continue
        if stored.dataset.dataset_id == selection.dataset_id:
            return stored.dataset.output_order, stored.dataset.fixed_s
    raise CargaError(
        ErrorCode.INPUT_SCHEMA, f"falta el conjunto {selection.dataset_id}", selection.dataset_id
    )


# --- paquete (DEV17) ------------------------------------------------------------------------------


def _file_kind(name: str) -> str:
    if name == MODEL_MANIFEST_FILE:
        return "model_manifest"
    if name == DOMAIN_FILE:
        return "domain"
    return "model" if name == MODEL_FILE else "booster"


def bundle_unit(
    workspace: Path,
    folder: str,
    cases: Mapping[tuple[str, str], Case],
    orders: Mapping[tuple[str, str], AdjustOrder | None] | None = None,
) -> Unit:
    """La unidad de un paquete del modelo publicado (DEV17 F4; D4 de F0).

    Da una fila **nueva** de ``aprendizaje.modelos``, con el identificador del paquete, su dominio y
    la huella del paquete completo. Las filas de DEV16 (los modelos en borrador de la selección) no
    se tocan. Espera a su entrenamiento.

    El paquete se abre con el orden de ajuste del caso (``orders``). La base es el registro de lo
    publicado, así que un paquete armado con las reglas del caso **sin** ese orden (los de DEV17 F4,
    hallazgo I3) también se registra, con la versión de reglas que declara. Usarlo para consultar lo
    impide ``read_bundle`` con el orden del caso.
    """
    manifest, data = read_file(workspace, DATA_ROOT, f"{folder}/{MANIFEST}", "manifest")
    listed = BundleManifest.model_validate_json(data)
    contract_record, contract_data = read_file(
        workspace,
        DATA_ROOT,
        f"{folder}/{MODEL_MANIFEST_FILE}",
        "model_manifest",
        expected=listed.files[MODEL_MANIFEST_FILE],
        manifest=manifest.artifact_id,
    )
    contract = ModelManifest.model_validate_json(contract_data)
    _admitted(contract.algorithm, folder)
    _case(cases, contract.case_id, contract.case_version, folder)
    key = (contract.case_id, contract.case_version)
    order = None if orders is None else orders.get(key)
    try:
        stored = read_bundle(workspace / folder, cases[key], order)
    except DomainError as error:
        if order is None or error.code != ErrorCode.MODEL_INCOMPATIBLE:
            raise
        stored = read_bundle(workspace / folder, cases[key])
    if stored.bundle.manifest != contract or stored.manifest != listed:
        raise CargaError(ErrorCode.HASH_MISMATCH, "el paquete cambió mientras se leía", folder)
    unit = Unit(key=f"paquete:{folder}", kind="bundle")
    unit.add_file(manifest)
    unit.add_file(contract_record)
    for name in [DOMAIN_FILE, *sorted(stored.bundle.model_files)]:
        unit.add_file(
            verified_record(
                workspace,
                DATA_ROOT,
                f"{folder}/{name}",
                _file_kind(name),
                listed.files[name],
                manifest.artifact_id,
            )
        )
    unit.need(
        "aprendizaje.entrenamientos",
        {"entrenamiento_id": contract.training_run_id},
        f"falta el entrenamiento {contract.training_run_id}",
    )
    unit.add(
        "aprendizaje.modelos",
        {
            "modelo_id": contract.model_id,
            "estado_manifiesto": contract.status,
            "caso_id": contract.case_id,
            "caso_version": contract.case_version,
            "algoritmo": contract.algorithm,
            "orden_entradas": contract.feature_order,
            "orden_tramos_variables": contract.variable_slot_order,
            "version_reglas": contract.rules_version,
            "particion_id": contract.split_id,
            "conjunto_id": contract.dataset_id,
            "entrenamiento_id": contract.training_run_id,
            "particiones_entrenamiento": list(contract.training_partitions),
            "archivos": {f"{folder}/{name}": sha for name, sha in sorted(listed.files.items())},
            "entorno": contract.environment,
            "dominio": stored.bundle.domain.model_dump(mode="json"),
            "huella_paquete": listed.package_sha256,
        },
        contract_record,
    )
    return unit
