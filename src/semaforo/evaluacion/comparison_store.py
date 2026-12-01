"""Una comparación publicada (DEV20): su formato, su serialización y su lectura verificada.

Lo usan ``evaluate run`` y ``evaluate report`` (``semaforo.app``) y el cargador de la base
(``semaforo.bd``), que no puede depender de la capa de aplicación. Carpeta publicada:
``<datos>/derivados/comparaciones/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/`` con ``comparacion.json``
(el resultado; su huella es la del resultado), ``corridas.json``, ``costos.json`` y
``manifiesto.json``.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import ErrorCode
from semaforo.evaluacion.compare import (
    TOTAL,
    AlternativePlan,
    ComparisonRow,
    Difference,
    PairedSummary,
    SeedRun,
    comparison_rows,
    paired_differences,
    summarize,
)
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.experiment import ExperimentScenario, ModelAlternative
from semaforo.evaluacion.plan_error import PlanErrorSummary
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "COMPARISONS",
    "CONTENT_FILE",
    "COSTS_FILE",
    "MANIFEST_FILE",
    "TRACE_FILE",
    "ComparisonContent",
    "ComparisonManifest",
    "CostReport",
    "QueryCost",
    "RunTrace",
    "StageCost",
    "StoredComparison",
    "TraceFile",
    "canonical_bytes",
    "read_comparison",
]

COMPARISONS = "derivados/comparaciones"
CONTENT_FILE = "comparacion.json"
TRACE_FILE = "corridas.json"
COSTS_FILE = "costos.json"
MANIFEST_FILE = "manifiesto.json"


def _error(code: ErrorCode, message: str, field: str | None = None) -> EvaluacionError:
    return EvaluacionError(code, message, field)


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


def canonical_bytes(model: FrozenModel) -> bytes:
    """JSON con las claves ordenadas: la huella no depende del orden en que se armó un dict.

    Sin esto, una corrida recién medida (total primero, después los accesos) y la misma corrida
    leída de la bitácora (claves ordenadas) daban otra huella con las mismas cifras (ensayo F2).
    """
    text = json.dumps(model.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


QUERIED = frozenset({"model", "median", "xgboost"})
"""Las alternativas cuyo plan sale de una consulta publicada (DEV18)."""
IDENTITY_FIELDS = (
    "experiment_id",
    "kind",
    "case_id",
    "case_version",
    "protocol_id",
    "evidence_origin",
)


def _coherence(manifest: ComparisonManifest, content: ComparisonContent, trace: TraceFile) -> str:
    """Lo primero que no cuadra entre el manifiesto, el resultado y la traza; vacío si todo cuadra.

    Una carpeta con las huellas rehechas puede tener archivos válidos que no cuadran entre sí:
    un manifiesto «final» con un resultado de desarrollo, una fila sin su plan, o una corrida que
    la traza no tiene (hallazgo I1 de DEV20 F5).
    """
    for name in IDENTITY_FIELDS:
        if getattr(manifest, name) != getattr(content, name):
            return f"el manifiesto y el resultado no dicen lo mismo en {name}"
    plans = {(plan.scenario_id, plan.alternative) for plan in content.plans}
    # El resultado no guarda el run_id (su huella no depende de él): se comparan las claves.
    traced = {(r.scenario_id, r.plan_key, r.seed): r.run_status for r in trace.runs}
    measured = {(r.scenario_id, r.plan_key, r.seed): r.run_status for r in content.runs}
    if len(traced) != len(trace.runs) or traced != measured:
        return "la traza y el resultado no tienen las mismas corridas"
    rows: set[tuple[str, str, int]] = set()
    for row in content.rows:
        if (row.scenario_id, row.alternative) not in plans:
            return f"una fila de {row.scenario_id} no tiene el plan de {row.alternative}"
        if row.plan_key is not None and (row.scenario_id, row.plan_key, row.seed) not in traced:
            return f"la fila de {row.scenario_id}, {row.alternative} y {row.seed} no tiene corrida"
        rows.add((row.scenario_id, row.alternative, row.seed))
    for item in content.differences:
        if (
            not {
                (item.scenario_id, item.alternative_a, item.seed),
                (item.scenario_id, item.alternative_b, item.seed),
            }
            <= rows
        ):
            return "una diferencia no tiene sus dos filas"
    return ""


def _recomputed(content: ComparisonContent, trace: TraceFile) -> str:
    """Lo primero que no sale igual al recalcularlo desde las corridas; vacío si todo sale igual.

    Las filas, las diferencias y los resúmenes se derivan de los planes y de lo medido en cada
    corrida. Recalcularlos al leer impide cambiar una cifra (por ejemplo, una demora) sin rehacer
    toda la comparación con su herramienta (daño 16 de DEV20 F5). Las consultas del estimador y de
    XGBoost deben estar en la traza (daño 15).
    """
    for plan in content.plans:
        if plan.applicable and plan.alternative in QUERIED and plan.source_id not in trace.queries:
            return f"la consulta {plan.source_id} no está en la traza"
    if comparison_rows(content.plans, content.runs, content.seeds) != content.rows:
        return "las filas no son las que salen de los planes y las corridas"
    totals: list[Difference] = []
    for summary in content.summaries:
        found = paired_differences(
            content.rows,
            content.runs,
            summary.alternative_a,
            summary.alternative_b,
            metric=summary.metric,
            scope=summary.scope,
            tolerance=content.tolerances[summary.metric],
        )
        if summary.scope == TOTAL:
            totals.extend(found)
        again = summarize(
            found, level=content.level, replicates=content.replicates, seed=content.bootstrap_seed
        )
        if again != summary:
            return (
                f"el resumen de {summary.alternative_a} y {summary.alternative_b} "
                f"({summary.metric}, {summary.scope}) no es el que sale de las corridas"
            )
    if totals != content.differences:
        return "las diferencias no son las que salen de las corridas"
    return ""


def read_comparison(folder: Path) -> StoredComparison:
    """La comparación de ``folder``, después de verificar la carpeta y las huellas.

    Raises:
        TrazabilidadError: si falta algo, cambió (HASH_MISMATCH) o tiene enlaces.
        EvaluacionError: INPUT_SCHEMA si un archivo no cumple su modelo, la huella del
            contenido no es la del manifiesto o los archivos no cuadran entre sí.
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
    problem = _coherence(manifest, content, trace) or _recomputed(content, trace)
    if problem:
        raise _error(ErrorCode.INPUT_SCHEMA, problem)
    return StoredComparison(folder, manifest, content, trace, costs)
