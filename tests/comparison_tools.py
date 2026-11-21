"""Una comparación publicada de prueba (DEV20), para las pruebas unitarias y de seguridad.

``publish_comparison`` publica en ``<workspace>/derivados/comparaciones/demo/`` una comparación
coherente (manifiesto, resultado, traza y costos) con un texto inyectado para comprobar el escape.
"""

from datetime import UTC, datetime
from pathlib import Path

from semaforo.evaluacion.compare import (
    TOTAL,
    AlternativePlan,
    Measure,
    SeedRun,
    comparison_rows,
    failed_seed_run,
    paired_differences,
    summarize,
)
from semaforo.evaluacion.comparison_store import (
    CONTENT_FILE,
    COSTS_FILE,
    MANIFEST_FILE,
    TRACE_FILE,
    ComparisonContent,
    ComparisonManifest,
    CostReport,
    RunTrace,
    StageCost,
    TraceFile,
)
from semaforo.evaluacion.plan_error import PlanErrorSummary
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_bytes

__all__ = [
    "INJECTED",
    "NETWORK",
    "NOW",
    "ROUTES",
    "SEEDS",
    "alternative",
    "measured",
    "publish_comparison",
]

NOW = datetime(2026, 11, 20, 12, 0, 0, tzinfo=UTC)
SEEDS = [4001, 4002]
ROUTES = "a" * 64
NETWORK = "b" * 64


def measured(scenario_id: str, key: str, seed: int, delay: float = 30.0) -> SeedRun:
    return SeedRun(
        scenario_id=scenario_id,
        plan_key=key,
        seed=seed,
        run_id=f"run-{key}-{seed}",
        run_status="succeeded",
        routes_sha256=ROUTES,
        network_sha256=NETWORK,
        requested=10,
        finished=10,
        unfinished=0,
        not_inserted=0,
        measures={"delay": {TOTAL: Measure(status="complete", value=delay)}},
    )


INJECTED = '<script>alert("x")</script>'


def alternative(name: str, key: str | None, reason: str | None = None) -> AlternativePlan:
    return AlternativePlan.model_validate(
        {
            "scenario_id": "E1",
            "family_id": "F1",
            "alternative": name,
            "applicable": key is not None,
            "reason": reason,
            "plan_key": key,
            "plan_s": None if key is None else {"s1": 30.0, "s2": 90.0},
            "source_id": "origen",
        }
    )


def publish_comparison(workspace: Path) -> Path:
    plans = [
        alternative("model", "p-a"),
        alternative("current_plan", "p-b"),
        alternative("webster", None, f"el ciclo no cabe {INJECTED}"),
    ]
    runs = [measured("E1", "p-a", s, 30.0) for s in SEEDS] + [
        measured("E1", "p-b", SEEDS[0], 35.0),
        failed_seed_run("E1", "p-b", SEEDS[1], run_id=None, run_status="failed", reason="x"),
    ]
    rows = comparison_rows(plans, runs, SEEDS)
    found = paired_differences(rows, runs, "model", "current_plan", metric="delay", tolerance=2.0)
    summary = summarize(found, level=0.95, replicates=50, seed=20)
    empty = PlanErrorSummary(
        pairs=1,
        evaluated=0,
        missing_prediction=0,
        missing_reference=1,
        cycle_mae_s=None,
        green_mae_s={},
    )
    content = ComparisonContent(
        experiment_id="PRUEBA-01",
        kind="development",
        description=f"descripción {INJECTED}",
        experiment_sha256="d" * 64,
        protocol_id="P",
        protocol_sha256="e" * 64,
        case_id="demo",
        case_version="1.0.0",
        evidence_origin="synthetic",
        selection_rule="selection-1.2.0",
        seeds=SEEDS,
        tolerances={"delay": 2.0, "queue": 0.0, "stops": 0.0},
        level=0.95,
        replicates=50,
        bootstrap_seed=20,
        scenarios=[],
        notes=["El estimador es la mediana: prueba"],
        plans=plans,
        rows=rows,
        runs=runs,
        differences=found,
        summaries=[summary],
        plan_error={"model": {"before": empty, "after": empty}},
    )
    costs = CostReport(
        machine={"cpu": "prueba"},
        initial=[
            StageCost(alternative="model", simulations=5, wall_s=1.0, estimated=False, note="i"),
            StageCost(alternative="search", simulations=7, wall_s=21.0, estimated=True, note="b"),
        ],
        queries=[],
        query_cold_s={"model": 0.5},
        query_warm_median_s={"model": 0.01},
        evaluation=[
            StageCost(alternative="model", simulations=2, wall_s=3.0, estimated=False, note="e")
        ],
        mean_simulation_s=1.5,
    )
    trace = TraceFile(
        journal="bitacora.jsonl",
        runs=[
            RunTrace(
                scenario_id=r.scenario_id,
                plan_key=r.plan_key,
                seed=r.seed,
                run_id=r.run_id,
                run_status=r.run_status,
                inputs_dir=None,
            )
            for r in runs
        ],
        queries={"origen": ""},
    )
    data = {
        CONTENT_FILE: (content.model_dump_json(indent=2) + "\n").encode("utf-8"),
        TRACE_FILE: (trace.model_dump_json(indent=2) + "\n").encode("utf-8"),
        COSTS_FILE: (costs.model_dump_json(indent=2) + "\n").encode("utf-8"),
    }
    manifest = ComparisonManifest(
        created_at=NOW,
        case_id="demo",
        case_version="1.0.0",
        experiment_id="PRUEBA-01",
        kind="development",
        content_id=sha256_bytes(data[CONTENT_FILE]),
        protocol_id="P",
        evidence_origin="synthetic",
        sumo_version="1.27.1",
        environment={},
        files={name: sha256_bytes(raw) for name, raw in data.items()},
    )
    folder = workspace / "derivados/comparaciones/demo/20261120T120000Z_prueba"
    publish_files(
        folder, {**data, MANIFEST_FILE: manifest.model_dump_json(indent=2).encode("utf-8")}
    )
    return folder
