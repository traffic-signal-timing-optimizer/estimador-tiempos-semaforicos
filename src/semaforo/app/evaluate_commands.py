"""El comando ``evaluate run`` (DEV20 F2; HU12 y HU13; D1 a D9 de F0).

``run_experiment`` lee el archivo de la comparación (``evaluacion.experiment``) y el protocolo, y:

1. **Comprueba antes de simular nada:**
   - que el protocolo es el que nombra el archivo (identificador y huella) y, si la comparación es
     ``final``, que está congelado (``PROTOCOL_NOT_FROZEN``);
   - las semillas, que no son de búsqueda, finalistas ni prueba final (``SPLIT_LEAKAGE``, QA18);
   - los escenarios: en una comparación de desarrollo, los de la partición deben ser de
     **validación**; uno de la prueba detiene todo (``SPLIT_LEAKAGE``) **antes de leer ninguna
     etiqueta**. Uno de demostración no puede estar en la partición.
2. **Arma el plan de cada alternativa** (D1):
   - el modelo y XGBoost, con la consulta de DEV18 (``plan estimate``), que publica cada consulta
     en ``derivados/consultas/``. Si la consulta de ese ``request_id`` ya estaba publicada (una
     corrida anterior de la misma comparación), se reutiliza, después de comprobar que es del
     mismo paquete;
   - el plan vigente y Webster, con los comparadores de DEV15 (Webster que no aplica queda con
     su motivo);
   - la búsqueda, con la etiqueta publicada del escenario (DEV14 y DEV16).
3. **Simula** cada plan distinto con cada semilla (``evaluacion.compare_runs``), con bitácora
   reanudable en ``evidencia/comparaciones/<experimento>/bitacora.jsonl``.
4. **Compara** (``evaluacion.compare``): filas, misma demanda (D4), diferencias pareadas y resumen
   por familias con intervalo (D6), en demora, cola y detenciones, en total y por acceso.
5. **Error de los verdes (I13)** del modelo y de XGBoost frente a la etiqueta, antes y después de
   la corrección, y **costos (I14)**: inicial, por consulta y de evaluación, por separado.
6. **Publica** en ``derivados/comparaciones/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``:
   - ``comparacion.json``: todo lo que no depende del equipo ni del momento. Su huella es la del
     resultado: **el mismo archivo da la misma huella** (D9);
   - ``corridas.json``: de qué corridas, entradas, programas y consultas salió cada cifra;
   - ``costos.json``: los costos medidos en este equipo (no entran en la huella);
   - ``manifiesto.json``: identidad, huellas de los tres archivos y el equipo.

Ganar no es un criterio: si el modelo no mejora al plan vigente, se publica igual (F0, sección 5).
"""

import json
import math
import shutil
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from pydantic import Field

from semaforo.app.doctor_probe import memory_bytes
from semaforo.app.plan_commands import EstimateResult, estimate_request
from semaforo.aprendizaje.boosting import read_xgboost
from semaforo.aprendizaje.bundle import read_bundle
from semaforo.aprendizaje.dataset_format import Dataset, read_dataset
from semaforo.aprendizaje.model_selection import plan_key
from semaforo.aprendizaje.split_store import read_split
from semaforo.aprendizaje.train import read_training
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.caso.json_input import read_json
from semaforo.caso.network_map import build_network_map
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import ErrorCode
from semaforo.dominio.feasibility import PreparedCase, prepare
from semaforo.dominio.protocol import Protocol, parse_protocol
from semaforo.dominio.scenario import Scenario, evidence_origin
from semaforo.estimacion.service import estimate
from semaforo.estimacion.store import QUERIES, StoredQuery, is_published_folder, read_query
from semaforo.evaluacion.compare import (
    METRICS,
    TOTAL,
    AlternativePlan,
    ComparisonRow,
    Difference,
    PairedSummary,
    SeedRun,
    check_same_demand,
    check_seeds,
    comparison_rows,
    paired_differences,
    summarize,
)
from semaforo.evaluacion.compare_runs import PlannedRun, RunRecord, RunSetup, simulate_plans
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.experiment import (
    ExperimentScenario,
    ExperimentSpec,
    ModelAlternative,
    check_roles,
    read_experiment,
    resolve,
)
from semaforo.evaluacion.plan_error import PlanErrorSummary, PlanPair, plan_mae
from semaforo.referencias.baselines import WebsterParameters
from semaforo.referencias.comparators import compute_comparators, read_comparators
from semaforo.referencias.evaluation import free_memory_gate
from semaforo.referencias.label import LABELS, StoredLabel, read_label
from semaforo.referencias.selection import (
    DEV16_DEVELOPMENT_POLICY,
    RULE_C_POLICY,
    STRICT_POLICY,
    IncidentPolicy,
)
from semaforo.simulacion.demand_inputs import read_routes, read_scenario, read_vehicle_types
from semaforo.simulacion.environment import PROJECT_ROOT, process_environment
from semaforo.simulacion.prepare import canonical_json_sha256
from semaforo.simulacion.runner import find_sumo, sumo_version
from semaforo.trazabilidad.fs import is_plain_folder, publish_files
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "COMPARISONS",
    "CONTENT_FILE",
    "COSTS_FILE",
    "JOURNALS",
    "MANIFEST_FILE",
    "TRACE_FILE",
    "ComparisonContent",
    "ComparisonManifest",
    "CostReport",
    "ExperimentResult",
    "PreparedExperiment",
    "StageCost",
    "StoredComparison",
    "TraceFile",
    "canonical_bytes",
    "free_resources",
    "memory_gate",
    "prepare_experiment",
    "read_comparison",
    "run_experiment",
]

COMPARISONS = "derivados/comparaciones"
JOURNALS = "evidencia/comparaciones"
CONTENT_FILE = "comparacion.json"
TRACE_FILE = "corridas.json"
COSTS_FILE = "costos.json"
MANIFEST_FILE = "manifiesto.json"
SHORT_HASH = 8
JOURNAL_FILE = "bitacora.jsonl"
POLICIES: tuple[IncidentPolicy, ...] = (STRICT_POLICY, RULE_C_POLICY, DEV16_DEVELOPMENT_POLICY)
MEDIAN_NOTE = (
    "El estimador es la mediana: en DEV16 ganó la mediana, así que las alternativas «estimador» "
    "y «predictor sencillo (mediana)» dan el mismo plan y se informan en una sola fila (D1)."
)
DEVELOPMENT_NOTE = (
    "Comparación de desarrollo: los escenarios de validación ya sirvieron para elegir el modelo "
    "(DEV16). No es la prueba final (DEV26) y no decide la tesis."
)


def _error(code: ErrorCode, message: str, field: str | None = None) -> EvaluacionError:
    return EvaluacionError(code, message, field)


# --- los modelos de lo publicado ------------------------------------------------------------------


class ComparisonContent(FrozenModel):
    """``comparacion.json``: el resultado, sin nada que dependa del equipo ni del momento."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str
    kind: Literal["development", "final"]
    description: str
    experiment_sha256: str
    protocol_id: str
    protocol_sha256: str
    case_id: str
    case_version: str
    evidence_origin: Literal["synthetic", "field"]
    selection_rule: str
    seeds: list[int]
    tolerances: dict[str, float]
    level: float
    replicates: int
    bootstrap_seed: int
    scenarios: list[ExperimentScenario]
    notes: list[str]
    plans: list[AlternativePlan]
    rows: list[ComparisonRow]
    runs: list[SeedRun]
    differences: list[Difference]
    """Solo las del total; el desglose por acceso va en ``summaries``."""
    summaries: list[PairedSummary]
    plan_error: dict[str, dict[str, PlanErrorSummary]]
    """Por alternativa (modelo, XGBoost): ``before`` y ``after`` de la corrección (I13)."""


class RunTrace(FrozenModel):
    scenario_id: str
    plan_key: str
    seed: int
    run_id: str | None
    run_status: str
    inputs_dir: str | None


class TraceFile(FrozenModel):
    """``corridas.json``: de qué corridas, programas y consultas salió cada cifra."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    journal: str
    runs: list[RunTrace]
    queries: dict[str, str]


class QueryCost(FrozenModel):
    alternative: ModelAlternative
    scenario_id: str
    request_id: str
    reused: bool
    wall_s: float | None
    service_ms: float | None


class StageCost(FrozenModel):
    """El costo de una alternativa en una etapa. ``estimated`` dice si el tiempo es estimado."""

    alternative: str
    simulations: int = Field(ge=0)
    wall_s: float | None
    estimated: bool
    note: str


class CostReport(FrozenModel):
    """``costos.json``: costo inicial, por consulta y de evaluación, por separado (I14, QA28)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    machine: dict[str, str]
    initial: list[StageCost]
    queries: list[QueryCost]
    query_cold_s: dict[str, float | None]
    query_warm_median_s: dict[str, float | None]
    evaluation: list[StageCost]
    mean_simulation_s: float | None


class ComparisonManifest(FrozenModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    case_id: str
    case_version: str
    experiment_id: str
    kind: Literal["development", "final"]
    content_id: str
    protocol_id: str
    evidence_origin: Literal["synthetic", "field"]
    sumo_version: str
    environment: dict[str, str]
    files: dict[str, str]


@dataclass(frozen=True)
class StoredComparison:
    folder: Path
    manifest: ComparisonManifest
    content: ComparisonContent
    trace: TraceFile
    costs: CostReport


# --- preparar: comprobar y armar los planes -------------------------------------------------------


@dataclass(frozen=True)
class PreparedExperiment:
    """La comparación comprobada, con el plan de cada alternativa, lista para simular."""

    spec: ExperimentSpec
    spec_sha256: str
    protocol: Protocol
    protocol_sha256: str
    case: Case
    case_path: Path
    prepared: PreparedCase
    scenarios: dict[str, Scenario]
    plans: list[AlternativePlan]
    query_costs: list[QueryCost]
    queries: dict[str, str]
    labels: dict[str, StoredLabel]
    policy: IncidentPolicy
    notes: list[str]
    plan_error: dict[str, dict[str, PlanErrorSummary]]
    initial: list[StageCost]
    query_cold_s: dict[str, float]
    query_warm_s: dict[str, float]


WARM_REPEATS = 3


def _query_timing(
    workspace: Path,
    spec: ExperimentSpec,
    order: AdjustOrder | None,
    prepared: PreparedCase,
    scenarios: Mapping[str, Scenario],
) -> tuple[dict[str, float], dict[str, float]]:
    """Costo por consulta (I14, D8), medido en esta corrida sin publicar nada.

    - **En frío:** abrir y verificar el paquete y responder la primera consulta.
    - **En caliente:** la mediana de responder cada escenario ``WARM_REPEATS`` veces con el
      paquete ya abierto.

    Se mide siempre, aunque las consultas publicadas se reutilicen de una corrida anterior.
    """
    requests = [
        {**scenarios[e.scenario_id].request.model_dump(mode="json"), "request_id": "costo"}
        for e in spec.scenarios
    ]
    cold: dict[str, float] = {}
    warm: dict[str, float] = {}
    for alternative, bundle in sorted(spec.bundles.items()):
        started = time.perf_counter()
        stored = read_bundle(resolve(workspace, bundle), prepared.case, order)
        estimate(requests[0], stored, prepared)
        cold[alternative] = time.perf_counter() - started
        times: list[float] = []
        for _ in range(WARM_REPEATS):
            for request in requests:
                started = time.perf_counter()
                estimate(request, stored, prepared)
                times.append(time.perf_counter() - started)
        warm[alternative] = statistics.median(times)
    return cold, warm


def _policy(rule_id: str) -> IncidentPolicy:
    for policy in POLICIES:
        if policy.rule_id == rule_id:
            return policy
    raise _error(ErrorCode.INPUT_SCHEMA, f"regla de selección desconocida: {rule_id}", "rule")


def _protocol(spec: ExperimentSpec, protocol_path: Path) -> tuple[Protocol, str]:
    data = read_json(protocol_path, "protocolo")
    protocol = parse_protocol(data)
    digest = canonical_json_sha256(data)
    if protocol.protocol_id != spec.protocol_id or digest != spec.protocol_sha256:
        raise _error(
            ErrorCode.HASH_MISMATCH,
            "el protocolo no es el que nombra el archivo del experimento (identificador o huella)",
            "protocol",
        )
    if spec.kind == "final" and protocol.status != "frozen":
        raise _error(
            ErrorCode.PROTOCOL_NOT_FROZEN,
            "una comparación final exige el protocolo congelado",
            "protocol",
        )
    return protocol, digest


def _check_split(workspace: Path, spec: ExperimentSpec, dataset: Dataset) -> None:
    """La partición es la del conjunto y los escenarios cumplen su papel (``check_roles``).

    Se comprueba antes de leer ninguna etiqueta.
    """
    stored = read_split(resolve(workspace, spec.split_folder))
    if stored.split.split_id != dataset.split_id:
        raise _error(ErrorCode.HASH_MISMATCH, "el conjunto es de otra partición", "split")
    check_roles(stored.split, spec)


def _label(
    workspace: Path, entry: ExperimentScenario, case: Case, dataset: Dataset
) -> StoredLabel | None:
    if entry.label_folder is None:
        return None
    stored = read_label(resolve(workspace, entry.label_folder))
    label = stored.label
    if label.scenario_id != entry.scenario_id or label.case_version != case.case_version:
        raise _error(
            ErrorCode.HASH_MISMATCH,
            f"la etiqueta de {entry.scenario_id} es de otro escenario o versión del caso",
            "label_folder",
        )
    row = next((r for r in dataset.rows if r.scenario_id == entry.scenario_id), None)
    if row is not None and row.label_id != label.label_id:
        raise _error(
            ErrorCode.HASH_MISMATCH,
            f"la etiqueta de {entry.scenario_id} no es la del conjunto de entrenamiento",
            "label_folder",
        )
    return stored


def _published_queries(workspace: Path, case_id: str, prefix: str) -> dict[str, StoredQuery]:
    """Las consultas ya publicadas de esta comparación (``request_id`` con ``prefix``)."""
    root = workspace / QUERIES / case_id
    found: dict[str, StoredQuery] = {}
    if not is_plain_folder(root):
        return found
    for folder in sorted(root.iterdir()):
        if not is_published_folder(folder):
            continue
        stored = read_query(folder)
        if stored.manifest.request_id.startswith(prefix):
            found[stored.manifest.request_id] = stored
    return found


def _relative(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


@dataclass(frozen=True)
class _Answer:
    status: str
    errors: list[str]
    original: dict[str, float] | None
    final: dict[str, float] | None
    folder: str


def _answer_of(stored: StoredQuery | EstimateResult, workspace: Path) -> _Answer:
    response = stored.response
    folder = stored.folder
    return _Answer(
        status=response.status,
        errors=[f"{e.code}: {e.message}" for e in response.errors],
        original=None
        if response.original_variable_durations_s is None
        else dict(response.original_variable_durations_s),
        final=None if response.plan is None else dict(response.plan.slot_durations_s),
        folder="" if folder is None else _relative(folder, workspace),
    )


def _full_plan(case: Case, variable: Mapping[str, float] | None) -> dict[str, float] | None:
    """El plan completo con los verdes propuestos antes de corregir y los tramos fijos del caso."""
    if variable is None:
        return None
    plan: dict[str, float] = {}
    for slot in case.slots:
        if slot.kind == "variable":
            if slot.id not in variable:
                return None
            plan[slot.id] = float(variable[slot.id])
        else:
            plan[slot.id] = slot.min_s
    return plan


def _query_plans(
    workspace: Path,
    spec: ExperimentSpec,
    case_path: Path,
    scenarios: Mapping[str, Scenario],
    clock: Callable[[], datetime],
) -> tuple[dict[tuple[str, str], _Answer], list[QueryCost]]:
    """La consulta de DEV18 de cada escenario con cada paquete (modelo y XGBoost)."""
    prefix = f"{spec.experiment_id}-"
    published = _published_queries(workspace, scenarios[next(iter(scenarios))].case_id, prefix)
    answers: dict[tuple[str, str], _Answer] = {}
    costs: list[QueryCost] = []
    for alternative, bundle in sorted(spec.bundles.items()):
        bundle_folder = _relative(resolve(workspace, bundle), workspace)
        for entry in spec.scenarios:
            request_id = f"{spec.experiment_id}-{entry.scenario_id}-{alternative}"
            existing = published.get(request_id)
            if existing is not None:
                if existing.manifest.bundle_folder != bundle_folder:
                    raise _error(
                        ErrorCode.RUN_EXISTS,
                        f"la consulta {request_id} ya existe con otro paquete; use otro "
                        "identificador de experimento",
                        "experiment_id",
                    )
                answers[(entry.scenario_id, alternative)] = _answer_of(existing, workspace)
                costs.append(
                    QueryCost(
                        alternative=alternative,
                        scenario_id=entry.scenario_id,
                        request_id=request_id,
                        reused=True,
                        wall_s=None,
                        service_ms=math.fsum(existing.response.duration_ms.values()),
                    )
                )
                continue
            request = scenarios[entry.scenario_id].request.model_dump(mode="json")
            started = time.perf_counter()
            result = estimate_request(
                workspace,
                {**request, "request_id": request_id},
                case_path,
                bundle_folder,
                clock=clock,
            )
            wall = time.perf_counter() - started
            answers[(entry.scenario_id, alternative)] = _answer_of(result, workspace)
            costs.append(
                QueryCost(
                    alternative=alternative,
                    scenario_id=entry.scenario_id,
                    request_id=request_id,
                    reused=False,
                    wall_s=wall,
                    service_ms=math.fsum(result.response.duration_ms.values()),
                )
            )
    return answers, costs


def _plan(
    entry: ExperimentScenario,
    alternative: Literal["model", "xgboost", "current_plan", "webster", "search"],
    plan_s: Mapping[str, float] | None,
    reason: str | None,
    source_id: str,
) -> AlternativePlan:
    if plan_s is None:
        return AlternativePlan(
            scenario_id=entry.scenario_id,
            family_id=entry.family_id,
            alternative=alternative,
            applicable=False,
            reason=reason or "sin plan",
            source_id=source_id,
        )
    plan = {k: float(v) for k, v in plan_s.items()}
    return AlternativePlan(
        scenario_id=entry.scenario_id,
        family_id=entry.family_id,
        alternative=alternative,
        applicable=True,
        plan_key=plan_key(plan),
        plan_s=plan,
        source_id=source_id,
    )


def _training_cost(
    workspace: Path,
    spec: ExperimentSpec,
    alternative: ModelAlternative,
    case: Case,
    order: AdjustOrder | None,
) -> tuple[float, str]:
    """Duración del entrenamiento del paquete, comprobando que el paquete salió de él."""
    folder = resolve(workspace, spec.trainings[alternative])
    record = read_training(folder).record if alternative == "model" else read_xgboost(folder).record
    bundle = read_bundle(resolve(workspace, spec.bundles[alternative]), case, order)
    if bundle.bundle.manifest.training_run_id != record.training_id:
        raise _error(
            ErrorCode.HASH_MISMATCH,
            f"el paquete de {alternative} no salió del entrenamiento {record.training_id}",
            "trainings",
        )
    return record.duration_s, record.training_id


def _train_label_simulations(workspace: Path, case: Case, dataset: Dataset) -> int:
    """Simulaciones de la búsqueda de las etiquetas de entrenamiento.

    Como en DEV16, de cada carpeta se lee solo el manifiesto para saber de qué etiqueta es; el
    contenido se lee solo para las de entrenamiento. Las de la prueba no están en el conjunto.
    """
    wanted = {row.label_id for row in dataset.rows if row.assignment == "train"}
    root = workspace / LABELS / case.case_id
    total = 0
    found: set[str] = set()
    for folder in sorted(root.iterdir()) if is_plain_folder(root) else []:
        manifest = read_json(folder / "manifiesto.json", "manifiesto de la etiqueta")
        label_id = (
            cast("dict[str, object]", manifest).get("label_id")
            if isinstance(manifest, dict)
            else None
        )
        if isinstance(label_id, str) and label_id in wanted and label_id not in found:
            found.add(label_id)
            total += read_label(folder).label.simulation_count
    if found != wanted:
        raise _error(
            ErrorCode.INPUT_SCHEMA,
            f"faltan {len(wanted - found)} etiquetas de entrenamiento publicadas",
            "dataset",
        )
    return total


def _plan_errors(
    case: Case,
    spec: ExperimentSpec,
    answers: Mapping[tuple[str, str], _Answer],
    labels: Mapping[str, StoredLabel],
) -> dict[str, dict[str, PlanErrorSummary]]:
    """I13: MAE del ciclo y de cada verde frente a la etiqueta, antes y después de corregir."""
    found: dict[str, dict[str, PlanErrorSummary]] = {}
    for alternative in sorted(spec.bundles):
        before: list[PlanPair] = []
        after: list[PlanPair] = []
        for entry in spec.scenarios:
            stored = labels.get(entry.scenario_id)
            plan = None if stored is None else stored.label.plan
            reference = None if plan is None else dict(plan.slot_durations_s)
            answer = answers[(entry.scenario_id, alternative)]
            before.append(PlanPair(entry.scenario_id, _full_plan(case, answer.original), reference))
            after.append(PlanPair(entry.scenario_id, answer.final, reference))
        found[alternative] = {"before": plan_mae(case, before), "after": plan_mae(case, after)}
    return found


def prepare_experiment(
    workspace: Path,
    experiment_path: Path,
    protocol_path: Path,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> PreparedExperiment:
    """Pasos 1 y 2 del módulo: comprobar todo y armar el plan de cada alternativa.

    Publica las consultas del modelo y de XGBoost (DEV18) que todavía no estén publicadas.

    Raises:
        EvaluacionError: SPLIT_LEAKAGE (semillas o escenarios), HASH_MISMATCH (protocolo,
            etiqueta, paquete o conjunto que no son los nombrados), PROTOCOL_NOT_FROZEN,
            INPUT_SCHEMA o PATH_NOT_ALLOWED.
        DomainError: lo que lanzan las lecturas verificadas y la consulta.
    """
    spec = read_experiment(experiment_path)
    spec_sha256 = canonical_json_sha256(spec.model_dump(mode="json"))
    protocol, protocol_sha256 = _protocol(spec, protocol_path)
    check_seeds(protocol, spec.seeds)
    policy = _policy(spec.selection_rule)
    case_path = resolve(workspace, spec.case_file)
    case = read_case(case_path)
    order = read_case_order(case_path)
    prepared = prepare(case, order)
    dataset = read_dataset(resolve(workspace, spec.dataset_folder)).dataset
    if (dataset.case_id, dataset.case_version) != (case.case_id, case.case_version):
        raise _error(ErrorCode.HASH_MISMATCH, "el conjunto es de otro caso o versión", "dataset")
    _check_split(workspace, spec, dataset)
    scenarios: dict[str, Scenario] = {}
    for entry in spec.scenarios:
        scenario = read_scenario(resolve(workspace, entry.scenario_file), case)
        if scenario.scenario_id != entry.scenario_id:
            raise _error(
                ErrorCode.INPUT_SCHEMA,
                f"el archivo de {entry.scenario_id} es del escenario {scenario.scenario_id}",
                "scenario_file",
            )
        scenarios[entry.scenario_id] = scenario
    labels = {
        entry.scenario_id: stored
        for entry in spec.scenarios
        if (stored := _label(workspace, entry, case, dataset)) is not None
    }
    answers, query_costs = _query_plans(workspace, spec, case_path, scenarios, clock)
    parameters: WebsterParameters = read_comparators(
        resolve(workspace, spec.webster_parameters_from)
    ).parameters
    program = resolve(workspace, spec.current_program)
    plans: list[AlternativePlan] = []
    for entry in spec.scenarios:
        for alternative in sorted(spec.bundles):
            answer = answers[(entry.scenario_id, alternative)]
            reason = f"la consulta terminó {answer.status}" + (
                f": {'; '.join(answer.errors)}" if answer.errors else ""
            )
            source = f"{spec.experiment_id}-{entry.scenario_id}-{alternative}"
            plans.append(_plan(entry, alternative, answer.final, reason, source))
        comparators = compute_comparators(
            prepared, scenarios[entry.scenario_id], parameters, program
        )
        plans.append(
            _plan(
                entry,
                "current_plan",
                comparators.current.durations_s,
                None,
                f"programa {comparators.current.program_folder}",
            )
        )
        webster = comparators.webster
        plans.append(
            _plan(
                entry,
                "webster",
                webster.durations_s if webster.status == "applicable" else None,
                "; ".join(p.message for p in webster.problems) or "Webster no aplica",
                f"{webster.parameter_set}{' (provisional)' if webster.provisional else ''}",
            )
        )
        stored = labels.get(entry.scenario_id)
        label = None if stored is None else stored.label
        plans.append(
            _plan(
                entry,
                "search",
                None if label is None or label.plan is None else label.plan.slot_durations_s,
                "el escenario no tiene etiqueta de búsqueda"
                if label is None
                else (label.reason or "la búsqueda no encontró referencia"),
                "sin etiqueta" if label is None else label.label_id,
            )
        )
    notes = [DEVELOPMENT_NOTE] if spec.kind == "development" else []
    model_bundle = read_bundle(resolve(workspace, spec.bundles["model"]), case, order)
    if model_bundle.bundle.manifest.algorithm == "median":
        notes.append(MEDIAN_NOTE)
    if parameters.provisional:
        notes.append(
            f"Los parámetros de Webster ({parameters.parameter_set}) siguen provisionales: "
            "falta la revisión del especialista (DEC08)."
        )
    cold, warm = _query_timing(workspace, spec, order, prepared, scenarios)
    initial: list[StageCost] = []
    train_simulations = _train_label_simulations(workspace, case, dataset)
    for alternative in sorted(spec.bundles):
        duration, training_id = _training_cost(workspace, spec, alternative, case, order)
        initial.append(
            StageCost(
                alternative=alternative,
                simulations=train_simulations,
                wall_s=duration,
                estimated=False,
                note=(
                    f"búsqueda de las etiquetas de entrenamiento ({train_simulations} "
                    f"simulaciones, tiempo no registrado) y entrenamiento {training_id} "
                    f"({duration:.3f} s, medido)"
                ),
            )
        )
    search_simulations = sum(stored.label.simulation_count for stored in labels.values())
    initial.append(
        StageCost(
            alternative="search",
            simulations=search_simulations,
            wall_s=None,
            estimated=False,
            note=(
                f"búsqueda de las etiquetas de los {len(labels)} escenarios de la comparación "
                "(tiempo no registrado; se estima con el tiempo medio por simulación)"
            ),
        )
    )
    for alternative in ("current_plan", "webster"):
        initial.append(
            StageCost(
                alternative=alternative,
                simulations=0,
                wall_s=0.0,
                estimated=False,
                note="sin costo inicial: el plan se lee o se calcula con una fórmula",
            )
        )
    return PreparedExperiment(
        spec=spec,
        spec_sha256=spec_sha256,
        protocol=protocol,
        protocol_sha256=protocol_sha256,
        case=case,
        case_path=case_path,
        prepared=prepared,
        scenarios=scenarios,
        plans=plans,
        query_costs=query_costs,
        queries={
            f"{spec.experiment_id}-{s}-{a}": answer.folder for (s, a), answer in answers.items()
        },
        labels=labels,
        policy=policy,
        notes=notes,
        plan_error=_plan_errors(case, spec, answers, labels),
        initial=initial,
        query_cold_s=cold,
        query_warm_s=warm,
    )


# --- simular, comparar y publicar ----------------------------------------------------------------


@dataclass(frozen=True)
class ExperimentResult:
    folder: Path
    content: ComparisonContent
    manifest: ComparisonManifest
    costs: CostReport


def canonical_bytes(model: FrozenModel) -> bytes:
    """JSON con las claves ordenadas: la huella no depende del orden en que se armó un dict.

    Sin esto, una corrida recién medida (total primero, después los accesos) y la misma corrida
    leída de la bitácora (claves ordenadas) daban otra huella con las mismas cifras (ensayo F2).
    """
    text = json.dumps(model.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def _scopes(runs: Sequence[SeedRun]) -> list[str]:
    accesses = {
        scope
        for run in runs
        for by_scope in run.measures.values()
        for scope in by_scope
        if scope != TOTAL
    }
    return [TOTAL, *sorted(accesses)]


def _compare(
    ready: PreparedExperiment, runs: Sequence[SeedRun]
) -> tuple[list[ComparisonRow], list[Difference], list[PairedSummary]]:
    spec = ready.spec
    rows = comparison_rows(ready.plans, runs, spec.seeds)
    check_same_demand(rows)
    differences: list[Difference] = []
    summaries: list[PairedSummary] = []
    for first, second in spec.pairs:
        for metric in METRICS:
            for scope in _scopes(runs):
                found = paired_differences(
                    rows,
                    runs,
                    first,
                    second,
                    metric=metric,
                    scope=scope,
                    tolerance=spec.tolerances[metric],
                )
                if scope == TOTAL:
                    differences.extend(found)
                summaries.append(
                    summarize(
                        found,
                        level=spec.bootstrap.level,
                        replicates=spec.bootstrap.replicates,
                        seed=spec.bootstrap.seed,
                    )
                )
    return rows, differences, summaries


def _costs(
    ready: PreparedExperiment, records: Sequence[RunRecord], environment: Mapping[str, str]
) -> CostReport:
    walls = [record.wall_s for record in records]
    mean = statistics.fmean(walls) if walls else None
    initial = [
        cost.model_copy(update={"wall_s": mean * cost.simulations, "estimated": True})
        if cost.alternative == "search" and mean is not None
        else cost
        for cost in ready.initial
    ]
    cold: dict[str, float | None] = dict(ready.query_cold_s)
    warm: dict[str, float | None] = dict(ready.query_warm_s)
    by_key = {(r.run.scenario_id, r.run.plan_key): 0.0 for r in records}
    counts = dict.fromkeys(by_key, 0)
    for record in records:
        key = (record.run.scenario_id, record.run.plan_key)
        by_key[key] += record.wall_s
        counts[key] += 1
    evaluation: list[StageCost] = []
    alternatives = sorted({plan.alternative for plan in ready.plans})
    for alternative in alternatives:
        keys = {
            (p.scenario_id, p.plan_key)
            for p in ready.plans
            if p.alternative == alternative and p.plan_key is not None
        }
        evaluation.append(
            StageCost(
                alternative=alternative,
                simulations=sum(counts.get(key, 0) for key in keys),
                wall_s=math.fsum(by_key.get(key, 0.0) for key in keys),
                estimated=False,
                note=(
                    "preparar, simular y medir cada semilla; una corrida que comparten dos "
                    "alternativas (el mismo plan) cuenta para las dos"
                ),
            )
        )
    machine = {k: v for k, v in environment.items() if k in {"cpu", "cpu_cores", "memory_gb"}}
    return CostReport(
        machine=machine,
        initial=initial,
        queries=ready.query_costs,
        query_cold_s=cold,
        query_warm_median_s=warm,
        evaluation=evaluation,
        mean_simulation_s=mean,
    )


def run_experiment(  # noqa: PLR0913  (los opcionales son de solo palabra clave)
    workspace: Path,
    experiment_path: Path,
    protocol_path: Path,
    *,
    workers: int = 4,
    can_start: Callable[[], bool] | None = None,
    progress: Callable[[RunRecord, int, int], None] | None = None,
    require_clean_code: bool = True,
    sumo: Path | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> ExperimentResult:
    """Todos los pasos del módulo; devuelve la carpeta publicada.

    Raises:
        EvaluacionError: lo de ``prepare_experiment``; INPUT_SCHEMA si el código tiene cambios
            sin confirmar (con ``require_clean_code``); HASH_MISMATCH si dos alternativas no usan
            la misma demanda o red; RUN_EXISTS si la carpeta ya existe.
        DomainError: lo que lanzan la simulación y las lecturas verificadas.
    """
    environment = process_environment(PROJECT_ROOT)
    if require_clean_code and environment.get("code_modified") != "false":
        raise _error(
            ErrorCode.INPUT_SCHEMA,
            "el código tiene cambios sin confirmar: confírmelos antes de comparar",
            "code",
        )
    ready = prepare_experiment(workspace, experiment_path, protocol_path, clock=clock)
    spec, case = ready.spec, ready.case
    if SAFE_FOLDER.fullmatch(case.case_id) is None:
        raise _error(ErrorCode.PATH_NOT_ALLOWED, "el caso no sirve como nombre de carpeta")
    binary = sumo if sumo is not None else find_sumo()
    case_dir = ready.case_path.parent
    if case.network is None:
        raise _error(ErrorCode.INPUT_SCHEMA, "el caso no tiene red", "case")
    setup = RunSetup(
        case=case,
        case_dir=case_dir,
        network_map=build_network_map(case_dir / case.network.path, case),
        scenarios=ready.scenarios,
        routes=read_routes(resolve(workspace, spec.routes_file)),
        vehicle_types=read_vehicle_types(resolve(workspace, spec.vehicle_types_file)),
        protocol=ready.protocol,
        policy=ready.policy,
        programs_root=workspace / "derivados/programas",
        inputs_root=workspace / "derivados/entradas",
        runs_root=workspace / "ejecuciones",
        sumo_options=spec.sumo_options,
        sumo=binary,
    )
    planned = [
        PlannedRun(p.scenario_id, p.plan_key, p.plan_s)
        for p in ready.plans
        if p.plan_key is not None and p.plan_s is not None
    ]
    version = sumo_version(binary)
    identity: dict[str, object] = {
        "experiment_sha256": ready.spec_sha256,
        "protocol_sha256": ready.protocol_sha256,
        "seeds": list(spec.seeds),
        "sumo_version": version,
        "plans": sorted(f"{p.scenario_id}:{p.plan_key}" for p in planned),
    }
    journal = workspace / JOURNALS / spec.experiment_id / JOURNAL_FILE
    records = simulate_plans(
        setup,
        planned,
        spec.seeds,
        journal,
        identity,
        workers=workers,
        can_start=can_start,
        progress=progress,
    )
    runs = [record.run for record in records]
    rows, differences, summaries = _compare(ready, runs)
    origins = {s.request.origin for s in ready.scenarios.values()}
    origin = evidence_origin(case.origin, "field" if origins == {"field"} else "synthetic")
    content = ComparisonContent(
        experiment_id=spec.experiment_id,
        kind=spec.kind,
        description=spec.description,
        experiment_sha256=ready.spec_sha256,
        protocol_id=ready.protocol.protocol_id,
        protocol_sha256=ready.protocol_sha256,
        case_id=case.case_id,
        case_version=case.case_version,
        evidence_origin=origin,
        selection_rule=spec.selection_rule,
        seeds=list(spec.seeds),
        tolerances={str(k): v for k, v in spec.tolerances.items()},
        level=spec.bootstrap.level,
        replicates=spec.bootstrap.replicates,
        bootstrap_seed=spec.bootstrap.seed,
        scenarios=list(spec.scenarios),
        notes=ready.notes,
        plans=ready.plans,
        rows=[row.model_copy(update={"run_id": None}) for row in rows],
        runs=[run.model_copy(update={"run_id": None}) for run in runs],
        differences=differences,
        summaries=summaries,
        plan_error=ready.plan_error,
    )
    trace = TraceFile(
        journal=_relative(journal, workspace),
        runs=[
            RunTrace(
                scenario_id=r.run.scenario_id,
                plan_key=r.run.plan_key,
                seed=r.run.seed,
                run_id=r.run.run_id,
                run_status=r.run.run_status,
                inputs_dir=r.inputs_dir,
            )
            for r in records
        ],
        queries=dict(sorted(ready.queries.items())),
    )
    costs = _costs(ready, records, environment)
    content_bytes, trace_bytes, costs_bytes = (
        canonical_bytes(content),
        canonical_bytes(trace),
        canonical_bytes(costs),
    )
    content_id = sha256_bytes(content_bytes)
    moment = clock().astimezone(UTC)
    manifest = ComparisonManifest(
        created_at=moment,
        case_id=case.case_id,
        case_version=case.case_version,
        experiment_id=spec.experiment_id,
        kind=spec.kind,
        content_id=content_id,
        protocol_id=ready.protocol.protocol_id,
        evidence_origin=origin,
        sumo_version=version,
        environment=dict(environment),
        files={
            CONTENT_FILE: content_id,
            TRACE_FILE: sha256_bytes(trace_bytes),
            COSTS_FILE: sha256_bytes(costs_bytes),
        },
    )
    final = (
        workspace
        / COMPARISONS
        / case.case_id
        / f"{moment:%Y%m%dT%H%M%SZ}_{content_id[:SHORT_HASH]}"
    )
    try:
        publish_files(
            final,
            {
                CONTENT_FILE: content_bytes,
                TRACE_FILE: trace_bytes,
                COSTS_FILE: costs_bytes,
                MANIFEST_FILE: canonical_bytes(manifest),
            },
        )
    except FileExistsError as error:
        raise _error(
            ErrorCode.RUN_EXISTS, "ya hay una comparación publicada en esa carpeta", "folder"
        ) from error
    return ExperimentResult(folder=final, content=content, manifest=manifest, costs=costs)


def free_resources(workspace: Path) -> tuple[float, float | None]:
    """Disco libre (GB) donde se publica y memoria libre (MB), antes de simular (D9 de DEV16)."""
    free_mb = memory_bytes()[1]
    return (
        shutil.disk_usage(workspace).free / 1024**3,
        None if free_mb is None else free_mb / 1024**2,
    )


def memory_gate(min_free_mb: int) -> Callable[[], bool]:
    """Deja lanzar una corrida solo si quedan ``min_free_mb`` MB de memoria libres."""
    return free_memory_gate(min_free_mb * 1024**2, lambda: memory_bytes()[1])


def read_comparison(folder: Path) -> StoredComparison:
    """La comparación de ``folder``, después de verificar la carpeta y las huellas.

    Raises:
        TrazabilidadError: si falta algo, cambió (HASH_MISMATCH) o tiene enlaces.
        EvaluacionError: INPUT_SCHEMA si un archivo no cumple su modelo o la huella del
            contenido no es la del manifiesto.
    """
    manifest = read_verified(folder, MANIFEST_FILE, ComparisonManifest, lambda m: m.files)
    if set(manifest.files) != {CONTENT_FILE, TRACE_FILE, COSTS_FILE}:
        raise _error(ErrorCode.INPUT_SCHEMA, "la comparación no tiene sus tres archivos")
    if manifest.files[CONTENT_FILE] != manifest.content_id:
        raise _error(ErrorCode.INPUT_SCHEMA, "la huella del contenido no es la del manifiesto")
    data: dict[str, bytes] = {}
    for name, digest in manifest.files.items():
        raw = (folder / name).read_bytes()
        if sha256_bytes(raw) != digest:
            raise _error(ErrorCode.HASH_MISMATCH, f"{name} cambió después de publicarse", name)
        data[name] = raw
    try:
        content = ComparisonContent.model_validate_json(data[CONTENT_FILE])
        trace = TraceFile.model_validate_json(data[TRACE_FILE])
        costs = CostReport.model_validate_json(data[COSTS_FILE])
    except ValueError as error:
        raise _error(ErrorCode.INPUT_SCHEMA, f"un archivo no es válido: {error}") from error
    return StoredComparison(folder, manifest, content, trace, costs)
