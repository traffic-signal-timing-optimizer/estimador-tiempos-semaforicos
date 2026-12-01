"""Casos de uso del grupo ``model`` (DEV17 F3; D7 de F0; pendiente P2 de DEV16).

El contrato de la CLI (documento 01) pide ``model train / select --dataset --split --config`` con
«paquete y registro de selección». Aquí:

- ``train``: entrena la mediana, XGBoost o el clasificador que elige un plan completo
  (``xgboost_plan``, ADR13) con un conjunto publicado y publica el entrenamiento. El conjunto ya
  fija su partición (``split_id`` verificado al leerlo), así que no hace falta pasarla.
  ``--config`` (opcional) es la lista de configuraciones; sin ella, las 12 de D14 para XGBoost y
  las 4 de A4 para el clasificador.
- ``select``: hace lo que hizo DEV16 F4 con un guion: propone, simula en validación, elige y
  publica la selección. ``--config`` dice dónde está cada insumo y las opciones de SUMO **del
  caso**, que no van en el código (``SelectionConfig``). Con la bitácora de una validación anterior
  no repite las simulaciones que ya están.
- ``package``, ``freeze`` y ``verify``: arman, congelan y abren el paquete del modelo (F2).

Cada entrenamiento y paquete guarda el entorno con Python y el sistema operativo (pendiente P3).
Nada de aquí es de un caso en particular.
"""

import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.app.doctor_probe import memory_bytes
from semaforo.aprendizaje.active_model import (
    ActivePointer,
    activate,
    active_bundle,
    read_active,
    rollback,
)
from semaforo.aprendizaje.boosting import (
    XGBoostConfig,
    publish_xgboost,
    read_xgboost,
    train_xgboost,
)
from semaforo.aprendizaje.bundle import (
    StoredBundle,
    build_bundle,
    freeze_bundle,
    publish_bundle,
    read_bundle,
)
from semaforo.aprendizaje.dataset import Dataset, read_dataset
from semaforo.aprendizaje.model_selection import (
    CandidateInfo,
    ModelSelection,
    SeedRecord,
    decide,
    plan_key,
    propose,
    publish_selection,
)
from semaforo.aprendizaje.plan_choice import (
    PlanChoiceConfig,
    publish_plan_choice,
    read_plan_choice,
    train_plan_choice,
)
from semaforo.aprendizaje.train import publish_training, read_training, train_median
from semaforo.aprendizaje.trainings import read_any_training, training_predictor
from semaforo.aprendizaje.validation_runs import (
    JOURNAL_VERSION,
    ValidationSetup,
    simulate_proposals,
)
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.caso.json_input import read_json
from semaforo.caso.network_map import build_network_map
from semaforo.dominio.adjust_order import parse_adjust_order
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import prepare
from semaforo.dominio.protocol import parse_protocol
from semaforo.referencias.evaluation import free_memory_gate
from semaforo.referencias.selection import (
    DEV16_DEVELOPMENT_POLICY,
    RULE_C_POLICY,
    STRICT_POLICY,
    IncidentPolicy,
)
from semaforo.simulacion.demand_inputs import read_routes, read_scenario, read_vehicle_types
from semaforo.simulacion.environment import PROJECT_ROOT, process_environment
from semaforo.simulacion.runner import find_sumo, sumo_version
from semaforo.trazabilidad.paths import check_relative_path

__all__ = [
    "MAX_WORKERS",
    "BundleResult",
    "SeedRecord",
    "SelectResult",
    "SelectionConfig",
    "TrainResult",
    "activate_model",
    "freeze_model",
    "package_model",
    "rollback_model",
    "select_model",
    "show_active",
    "train_model",
    "verify_model",
]

MAX_WORKERS = 4  # D9 de DEV16: a lo sumo 4 simulaciones a la vez
MAX_CONFIGS = 64  # configuraciones de XGBoost en un --config (DEV17 F5, S2)
MIB = 1024 * 1024
GIB = 1024**3
POLICIES: dict[str, IncidentPolicy] = {
    policy.rule_id: policy for policy in (STRICT_POLICY, RULE_C_POLICY, DEV16_DEVELOPMENT_POLICY)
}
Algorithm = Literal["median", "xgboost", "xgboost_plan"]
Candidate = Literal["median", "xgboost", "xgboost_plan"]


def _bad(message: str, field: str | None = None) -> DomainError:
    return DomainError(ErrorCode.INPUT_SCHEMA, message, field)


def _relative(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# --- train ---------------------------------------------------------------------------------------


class TrainResult(FrozenModel):
    """Resumen de un entrenamiento publicado."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    algorithm: Algorithm
    training_id: str
    model_id: str
    dataset_id: str
    folder: str
    train_rows: int
    train_mae_s: dict[str, float]
    configuration: dict[str, object]
    environment: dict[str, str]


def _grid[C: FrozenModel](config: Path | None, kind: type[C]) -> list[C] | None:
    if config is None:
        return None
    data = read_json(config, "configuraciones")
    if not isinstance(data, list) or not data or len(data) > MAX_CONFIGS:  # pyright: ignore[reportUnknownArgumentType]
        raise _bad(f"las configuraciones deben ser una lista de 1 a {MAX_CONFIGS}", "config")
    try:
        items: list[object] = list(data)  # pyright: ignore[reportUnknownArgumentType]
        return [kind.model_validate(item) for item in items]
    except ValidationError as error:
        raise _bad(f"una configuración no es válida ({error.error_count()} problemas)") from error


def train_model(
    workspace: Path,
    dataset_folder: Path,
    algorithm: Algorithm,
    config: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> TrainResult:
    """Entrena ``algorithm`` con el conjunto de ``dataset_folder`` y publica el entrenamiento.

    Raises:
        DomainError: INPUT_SCHEMA si el conjunto o las configuraciones no son válidos, o si
            ``--config`` se usa con la mediana; lo que lanzan la lectura verificada y la
            publicación (HASH_MISMATCH, PATH_NOT_ALLOWED, RUN_EXISTS).
    """
    dataset = read_dataset(dataset_folder).dataset
    env = dict(process_environment(PROJECT_ROOT) if environment is None else environment)
    if algorithm == "median":
        if config is not None:
            raise _bad("la mediana no tiene configuraciones", "config")
        published = publish_training(workspace, train_median(dataset, env))
        folder, record = published.folder, read_training(published.folder).record
    elif algorithm == "xgboost":
        grid = _grid(config, XGBoostConfig)
        boosted = publish_xgboost(workspace, train_xgboost(dataset, env, grid=grid))
        folder, record = boosted.folder, read_xgboost(boosted.folder).record
    else:
        plans = _grid(config, PlanChoiceConfig)
        chooser = publish_plan_choice(workspace, train_plan_choice(dataset, env, grid=plans))
        folder, record = chooser.folder, read_plan_choice(chooser.folder).record
    return TrainResult(
        algorithm=algorithm,
        training_id=record.training_id,
        model_id=record.model_id,
        dataset_id=record.dataset_id,
        folder=_relative(folder, workspace),
        train_rows=record.train_rows,
        train_mae_s=record.train_mae_s,
        configuration=record.configuration,
        environment=record.environment,
    )


# --- select --------------------------------------------------------------------------------------


class SelectionConfig(FrozenModel):
    """``--config`` de ``model select``: dónde está cada insumo y las opciones de SUMO del caso.

    Las rutas relativas se leen desde el espacio de trabajo; para leer también se admiten
    absolutas. La bitácora, que se escribe, debe ser relativa y quedar dentro (S3).
    """

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_dir: str
    adjust_order: str | None = None
    protocol: str
    scenarios: str
    routes: str
    vehicle_types: str
    current_program: str
    sumo_options: dict[str, float | bool]
    selection_rule: str
    candidates: dict[Candidate, str] = Field(min_length=1)
    journal: str


class SelectResult(FrozenModel):
    """Resumen de una selección: solo las propuestas, o la selección publicada."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["proposals", "published"]
    dataset_id: str
    proposals: int
    admissible: int
    simulations: int
    selection_id: str | None
    winner: str | None
    winner_model_id: str | None
    reason: str | None
    folder: str | None


def _path(workspace: Path, text: str) -> Path:
    path = Path(text)
    return path if path.is_absolute() else workspace / path


def _selection_config(path: Path) -> SelectionConfig:
    try:
        config = SelectionConfig.model_validate(read_json(path, "configuración de la selección"))
    except ValidationError as error:
        raise _bad(f"la configuración no es válida ({error.error_count()} problemas)") from error
    try:
        check_relative_path(config.journal)
    except ValueError as error:
        # La bitácora se escribe: queda dentro del espacio de trabajo (DEV17 F5, S3).
        raise _bad(
            f"la bitácora debe estar dentro del espacio de trabajo: {error}", "journal"
        ) from error
    if config.selection_rule not in POLICIES:
        raise _bad(f"regla de selección desconocida: {config.selection_rule}", "selection_rule")
    return config


class _Slot(FrozenModel):
    model_config = FrozenModel.model_config | {"extra": "ignore"}

    id: str
    duration_s: float


class _Program(FrozenModel):
    model_config = FrozenModel.model_config | {"extra": "ignore"}

    slots: list[_Slot] = Field(min_length=1)


def _current_plan(program: Path) -> dict[str, float]:
    """Los tramos del plan actual (``tramos.json`` de su programa publicado)."""
    data = read_json(program / "tramos.json", "tramos del plan actual")
    try:
        parsed = _Program.model_validate(data, strict=False)
    except ValidationError as error:
        raise _bad("tramos.json del plan actual no es válido", "current_program") from error
    return {slot.id: slot.duration_s for slot in parsed.slots}


def _candidates(
    workspace: Path, config: SelectionConfig, dataset: Dataset
) -> tuple[dict[str, Callable[[Sequence[float]], Sequence[float]]], list[CandidateInfo]]:
    predictors: dict[str, Callable[[Sequence[float]], Sequence[float]]] = {}
    infos: list[CandidateInfo] = []
    for name, folder in sorted(config.candidates.items()):
        stored = read_any_training(_path(workspace, folder))
        model_id, record = stored.model.model_id, stored.record
        if record.algorithm != name:
            raise DomainError(
                ErrorCode.MODEL_INCOMPATIBLE,
                f"«{name}» apunta a un entrenamiento de {record.algorithm}",
                name,
            )
        predictors[name] = training_predictor(stored)
        if record.dataset_id != dataset.dataset_id:
            raise DomainError(
                ErrorCode.MODEL_INCOMPATIBLE, f"«{name}» no se entrenó con este conjunto", name
            )
        infos.append(CandidateInfo(name=name, model_id=model_id, training_id=record.training_id))
    infos.append(CandidateInfo(name="current_plan", model_id=None, training_id=None))
    return predictors, infos


def _setup(
    workspace: Path, config: SelectionConfig, case: Case, dataset: Dataset
) -> ValidationSetup:
    scenarios = _path(workspace, config.scenarios)
    validation = [row.scenario_id for row in dataset.rows_of("validation")]
    case_dir = _path(workspace, config.case_dir)
    if case.network is None:
        raise _bad("el caso no tiene red", "case_dir")
    return ValidationSetup(
        case=case,
        case_dir=case_dir,
        network_map=build_network_map(case_dir / case.network.path, case),
        scenarios={sid: read_scenario(scenarios / f"{sid}.json", case) for sid in validation},
        routes=read_routes(_path(workspace, config.routes)),
        vehicle_types=read_vehicle_types(_path(workspace, config.vehicle_types)),
        protocol=parse_protocol(read_json(_path(workspace, config.protocol), "protocolo")),
        policy=POLICIES[config.selection_rule],
        programs_root=workspace / "derivados/programas",
        inputs_root=workspace / "derivados/entradas",
        runs_root=workspace / "ejecuciones",
        sumo_options=dict(config.sumo_options),
        sumo=find_sumo(),
    )


def select_model(  # noqa: PLR0913  (cada opción de la CLI queda a la vista)
    workspace: Path,
    dataset_folder: Path,
    config_path: Path,
    *,
    proposals_only: bool = False,
    workers: int = MAX_WORKERS,
    min_free_mb: int = 2000,
    min_disk_gb: float = 50.0,
    progress: Callable[[SeedRecord, int, int], None] | None = None,
) -> SelectResult:
    """Propone, simula en validación, elige y publica la selección (D17 a D21 de DEV16).

    Raises:
        DomainError: INPUT_SCHEMA si la configuración o un insumo no son válidos, faltan recursos
            o ``workers`` no va de 1 a 4; MODEL_INCOMPATIBLE si un candidato es de otro conjunto;
            lo que lanzan la simulación y la publicación.
    """
    if not 1 <= workers <= MAX_WORKERS:
        raise _bad(f"workers va de 1 a {MAX_WORKERS}", "workers")
    config = _selection_config(config_path)
    dataset = read_dataset(dataset_folder).dataset
    case_dir = _path(workspace, config.case_dir)
    case = read_case(case_dir / "case.json")
    order = (
        None
        if config.adjust_order is None
        else parse_adjust_order(read_json(_path(workspace, config.adjust_order), "orden"))
    )
    prepared = prepare(case, order)
    predictors, infos = _candidates(workspace, config, dataset)
    current = _current_plan(_path(workspace, config.current_program))
    proposals = propose(dataset, prepared, predictors, current)
    admissible = sum(1 for p in proposals if p.admissible)
    if proposals_only:
        return SelectResult(
            status="proposals",
            dataset_id=dataset.dataset_id,
            proposals=len(proposals),
            admissible=admissible,
            simulations=0,
            selection_id=None,
            winner=None,
            winner_model_id=None,
            reason=None,
            folder=None,
        )
    free_gb = shutil.disk_usage(workspace).free / GIB
    if free_gb < min_disk_gb:
        raise _bad(f"quedan {free_gb:.0f} GB de disco (mínimo {min_disk_gb:g})", "workspace")
    setup = _setup(workspace, config, case, dataset)
    identity: dict[str, object] = {
        "journal_version": JOURNAL_VERSION,
        "dataset_id": dataset.dataset_id,
        **{f"{info.name}_training_id": info.training_id for info in infos if info.training_id},
        "protocol_id": setup.protocol.protocol_id,
        "selection_rule": setup.policy.rule_id,
        "seeds": list(setup.protocol.seeds.finalists),
        "rules_version": prepared.rules_version,
        "sumo_version": sumo_version(setup.sumo or find_sumo()),
        "sumo_options": dict(sorted(config.sumo_options.items())),
        "plans": sorted(
            f"{p.scenario_id}:{plan_key(p.final_s)}" for p in proposals if p.final_s is not None
        ),
    }
    gate = free_memory_gate(min_free_mb * MIB, lambda: memory_bytes()[1])
    journal = workspace / config.journal
    journal.parent.mkdir(parents=True, exist_ok=True)
    records = simulate_proposals(
        setup,
        proposals,
        journal,
        identity,
        workers=workers,
        can_start=gate,
        progress=progress,
    )
    selection: ModelSelection = decide(
        dataset,
        proposals,
        records,
        infos,
        protocol_id=setup.protocol.protocol_id,
        selection_rule=setup.policy.rule_id,
        rules_version=prepared.rules_version,
        seeds=setup.protocol.seeds.finalists,
    )
    stored = publish_selection(workspace, selection)
    return SelectResult(
        status="published",
        dataset_id=dataset.dataset_id,
        proposals=len(proposals),
        admissible=admissible,
        simulations=len(records),
        selection_id=selection.selection_id,
        winner=selection.winner,
        winner_model_id=selection.winner_model_id,
        reason=selection.reason,
        folder=_relative(stored.folder, workspace),
    )


# --- package, freeze y verify ---------------------------------------------------------------------


class BundleResult(FrozenModel):
    """Resumen de un paquete publicado, congelado o abierto."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published", "valid"]
    bundle_id: str
    bundle_status: Literal["draft", "frozen"]
    algorithm: str
    model_id: str
    training_id: str
    dataset_id: str
    package_sha256: str
    learned_rows: int
    files: int
    folder: str


def _bundle_result(
    stored: StoredBundle, status: Literal["published", "valid"], workspace: Path
) -> BundleResult:
    manifest = stored.bundle.manifest
    return BundleResult(
        status=status,
        bundle_id=manifest.model_id,
        bundle_status=manifest.status,
        algorithm=manifest.algorithm,
        model_id=stored.model.model_id,
        training_id=manifest.training_run_id,
        dataset_id=manifest.dataset_id,
        package_sha256=stored.manifest.package_sha256,
        learned_rows=stored.bundle.domain.learned_rows,
        files=len(stored.manifest.files),
        folder=_relative(stored.folder, workspace),
    )


def _packager() -> dict[str, str]:
    return process_environment(PROJECT_ROOT)


def package_model(
    workspace: Path, dataset_folder: Path, training_folder: Path, case_path: Path
) -> BundleResult:
    """Arma y publica el paquete (``draft``) de un entrenamiento, y lo vuelve a abrir.

    Raises:
        DomainError: MODEL_INCOMPATIBLE si el entrenamiento, el conjunto y el caso no coinciden;
            lo que lanzan la lectura verificada y la publicación.
    """
    case, order = read_case(case_path), read_case_order(case_path)
    dataset = read_dataset(dataset_folder).dataset
    bundle = build_bundle(case, dataset, training_folder, order)
    published = publish_bundle(workspace, bundle, _packager())
    return _bundle_result(read_bundle(published.folder, case, order), "published", workspace)


def freeze_model(
    workspace: Path, bundle_folder: Path, dataset_folder: Path, protocol_path: Path, case_path: Path
) -> BundleResult:
    """Publica el paquete congelado de un borrador (D3 de F0; ADR07).

    Raises:
        DomainError: PROTOCOL_NOT_FROZEN si el protocolo no está congelado; MODEL_INCOMPATIBLE si
            el conjunto o el protocolo no son los del paquete; lo que lanzan la lectura y la
            publicación.
    """
    case, order = read_case(case_path), read_case_order(case_path)
    stored = read_bundle(bundle_folder, case, order)
    dataset = read_dataset(dataset_folder).dataset
    protocol = parse_protocol(read_json(protocol_path, "protocolo"))
    frozen = freeze_bundle(stored, dataset, protocol)
    published = publish_bundle(workspace, frozen, _packager())
    return _bundle_result(read_bundle(published.folder, case, order), "published", workspace)


def verify_model(workspace: Path, bundle_folder: Path, case_path: Path) -> BundleResult:
    """Abre un paquete contra el caso vigente con todas sus comprobaciones (F2).

    Raises:
        DomainError: lo que lanza ``read_bundle`` (HASH_MISMATCH, MODEL_INCOMPATIBLE…).
    """
    stored = read_bundle(bundle_folder, read_case(case_path), read_case_order(case_path))
    return _bundle_result(stored, "valid", workspace)


# --- modelo activo y vuelta atrás (DEV21 F3) ------------------------------------------------------


def activate_model(workspace: Path, bundle_folder: Path, case_path: Path) -> ActivePointer:
    """Activa el paquete después de verificarlo contra el caso vigente (D5 de DEV21 F0).

    Raises:
        DomainError: lo que lanza ``activate`` (ruta, huellas, compatibilidad); el puntero no
            cambia.
    """
    return activate(workspace, bundle_folder, read_case(case_path), read_case_order(case_path))


def rollback_model(workspace: Path, case_path: Path) -> ActivePointer:
    """Vuelve al modelo anterior, si sigue siendo compatible (QA31).

    Raises:
        DomainError: lo que lanza ``rollback``; el puntero no cambia.
    """
    return rollback(workspace, read_case(case_path), read_case_order(case_path))


def show_active(workspace: Path, case_path: Path) -> tuple[ActivePointer | None, str | None]:
    """El puntero del caso y, si su paquete ya no se puede abrir, por qué (sin lanzar)."""
    case = read_case(case_path)
    pointer = read_active(workspace, case)
    if pointer is None:
        return None, None
    try:
        active_bundle(workspace, case, read_case_order(case_path))
    except DomainError as error:
        return pointer, f"{error.code.value}: {error.message}"
    return pointer, None
