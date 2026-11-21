"""La carga de las comparaciones publicadas en la base (DEV20 F4; D10, opción A), sin base de datos.

- Las comparaciones se descubren después de las consultas.
- Cada fila tiene exactamente las columnas del diseño.
- El experimento es de desarrollo y lleva la huella del resultado; una comparación por escenario,
  alternativa y semilla; Webster no aplicable lleva su motivo y no tiene plan ni corrida.
- Las diferencias y los indicadores I11, I12, I13 e I15 salen del resultado; los costos, por
  separado.
- La unidad espera a sus corridas, consultas, etiquetas, protocolo y escenarios.
- Las corridas de la comparación quedan como ``development_comparison``.
- Una comparación alterada no se carga.
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from scenario_tools import the_case
from semaforo.bd import diseno
from semaforo.bd.carga.evaluacion import comparison_runs, comparison_unit, indicator_of
from semaforo.bd.carga.fuentes import KINDS, discover
from semaforo.bd.carga.modelo import Unit
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.evaluacion.compare import (
    TOTAL,
    Alternative,
    AlternativePlan,
    Difference,
    Measure,
    Metric,
    PairedSummary,
    SeedRun,
    comparison_rows,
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
    canonical_bytes,
)
from semaforo.evaluacion.plan_error import PlanErrorSummary
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_bytes

ROOT = Path(__file__).resolve().parents[2]
DESIGN = diseno.load(ROOT / "docs/bd/esquema.toml")
CASE = the_case()
CASES = {(CASE.case_id, CASE.case_version): CASE}
NOW = datetime(2026, 11, 20, 12, 0, 0, tzinfo=UTC)
SEEDS = [4001, 4002]
FOLDER = "derivados/comparaciones/SYNTHETIC_DEMO/20261120T120000Z_prueba"
PLAN_A = {"s1": 20.0, "s2": 3.0, "s3": 1.0, "s4": 30.0, "s5": 3.0, "s6": 1.0}
PLAN_B = {"s1": 25.0, "s2": 3.0, "s3": 1.0, "s4": 25.0, "s5": 3.0, "s6": 1.0}
PAIRS: tuple[tuple[Alternative, Alternative], ...] = (
    ("model", "current_plan"),
    ("model", "search"),
)
METRIC_PAIR: tuple[Metric, ...] = ("delay", "queue")
ENVIRONMENT = {"commit": "abc", "python": "3.12.0", "os": "Prueba"}


def alternative(name: str, plan: dict[str, float] | None, source: str) -> AlternativePlan:
    return AlternativePlan.model_validate(
        {
            "scenario_id": "E1",
            "family_id": "F1",
            "alternative": name,
            "applicable": plan is not None,
            "reason": None if plan is not None else "Webster da 80 s; no se recorta",
            "plan_key": None if plan is None else f"plan-{name}",
            "plan_s": plan,
            "source_id": source,
        }
    )


def measured(key: str, seed: int, delay: float) -> SeedRun:
    return SeedRun(
        scenario_id="E1",
        plan_key=key,
        seed=seed,
        run_id=f"run-{key}-{seed}",
        run_status="succeeded",
        routes_sha256="a" * 64,
        network_sha256="b" * 64,
        requested=10,
        finished=10,
        unfinished=0,
        not_inserted=0,
        measures={
            "delay": {TOTAL: Measure(status="complete", value=delay)},
            "queue": {TOTAL: Measure(status="complete", value=delay / 10)},
        },
    )


TOLERANCES = {"delay": 2.0, "queue": 0.0, "stops": 0.0}


def publish(workspace: Path) -> str:
    plans = [
        alternative("model", PLAN_A, "PRUEBA-01-E1-model"),
        alternative("current_plan", PLAN_B, "programa demo"),
        alternative("webster", None, "webster-parametros-v2 (provisional)"),
        alternative("search", PLAN_B, "label-demo"),
    ]
    runs = [
        measured(f"plan-{name}", seed, 30.0 + i)
        for i, name in enumerate(("model", "current_plan", "search"))
        for seed in SEEDS
    ]
    rows = comparison_rows(plans, runs, SEEDS)
    differences: list[Difference] = []
    summaries: list[PairedSummary] = []
    for first, second in PAIRS:
        for metric in METRIC_PAIR:
            found = paired_differences(
                rows, runs, first, second, metric=metric, tolerance=TOLERANCES[metric]
            )
            differences += found
            summaries.append(summarize(found, level=0.95, replicates=20, seed=20))
    error = PlanErrorSummary(
        pairs=1,
        evaluated=1,
        missing_prediction=0,
        missing_reference=0,
        cycle_mae_s=4.0,
        green_mae_s={"g1": 2.0},
    )
    content = ComparisonContent(
        experiment_id="PRUEBA-01",
        kind="development",
        description="prueba",
        experiment_sha256="d" * 64,
        protocol_id="P",
        protocol_sha256="e" * 64,
        case_id=CASE.case_id,
        case_version=CASE.case_version,
        evidence_origin="synthetic",
        selection_rule="selection-1.2.0",
        seeds=SEEDS,
        tolerances=TOLERANCES,
        level=0.95,
        replicates=20,
        bootstrap_seed=20,
        scenarios=[],
        notes=["nota"],
        plans=plans,
        rows=[row.model_copy(update={"run_id": None}) for row in rows],
        runs=[run.model_copy(update={"run_id": None}) for run in runs],
        differences=differences,
        summaries=summaries,
        plan_error={"model": {"before": error, "after": error}},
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
        queries={"PRUEBA-01-E1-model": ""},
    )
    costs = CostReport(
        machine={},
        initial=[
            StageCost(alternative="model", simulations=5, wall_s=1.0, estimated=False, note="i"),
            StageCost(alternative="search", simulations=7, wall_s=21.0, estimated=True, note="b"),
            StageCost(
                alternative="current_plan", simulations=0, wall_s=0.0, estimated=False, note="0"
            ),
        ],
        queries=[],
        query_cold_s={"model": 0.5},
        query_warm_median_s={"model": 0.01},
        evaluation=[
            StageCost(alternative="model", simulations=2, wall_s=3.0, estimated=False, note="e"),
            StageCost(alternative="webster", simulations=0, wall_s=0.0, estimated=False, note="e"),
        ],
        mean_simulation_s=1.5,
    )
    data = {
        CONTENT_FILE: canonical_bytes(content),
        TRACE_FILE: canonical_bytes(trace),
        COSTS_FILE: canonical_bytes(costs),
    }
    manifest = ComparisonManifest(
        created_at=NOW,
        case_id=CASE.case_id,
        case_version=CASE.case_version,
        experiment_id="PRUEBA-01",
        kind="development",
        content_id=sha256_bytes(data[CONTENT_FILE]),
        protocol_id="P",
        evidence_origin="synthetic",
        sumo_version="1.27.1",
        environment=ENVIRONMENT,
        files={name: sha256_bytes(raw) for name, raw in data.items()},
    )
    publish_files(workspace / FOLDER, {**data, MANIFEST_FILE: canonical_bytes(manifest)})
    return FOLDER


def check_columns(unit: Unit) -> None:
    for table_name, rows in unit.rows.items():
        table = DESIGN.table(table_name)
        assert table is not None, table_name
        names = {column.nombre for column in table.columnas}
        for row in rows:
            assert set(row) == names - {"carga_id"}, (table_name, set(row) ^ names)


def test_comparisons_are_discovered_after_the_queries(tmp_path: Path) -> None:
    publish(tmp_path)
    sources = discover(tmp_path)
    assert [s.folder for s in sources.of("comparison")] == [FOLDER]
    assert KINDS.index("comparison") == KINDS.index("query") + 1


def test_a_comparison_gives_its_rows(tmp_path: Path) -> None:
    unit = comparison_unit(tmp_path, publish(tmp_path), CASES)
    check_columns(unit)
    (experiment,) = unit.rows["evaluacion.experimentos"]
    assert experiment["experimento_id"] == "PRUEBA-01/20261120T120000Z_prueba"
    assert experiment["tipo"] == "development"
    assert experiment["particion_id"] is None
    assert experiment["alternativas"] == ["current_plan", "model", "search", "webster"]
    comparisons = unit.rows["evaluacion.comparaciones"]
    assert len(comparisons) == 4 * len(SEEDS)
    webster = [c for c in comparisons if c["alternativa"] == "webster"]
    assert all(
        not c["aplicable"]
        and c["plan_id"] is None
        and c["run_id"] is None
        and c["motivo_no_aplicable"]
        for c in webster
    )
    model = next(c for c in comparisons if c["alternativa"] == "model")
    assert model["request_id"] == "PRUEBA-01-E1-model"
    assert model["run_id"] == "run-plan-model-4001"
    search = next(c for c in comparisons if c["alternativa"] == "search")
    assert search["etiqueta_id"] == "label-demo"
    current = next(c for c in comparisons if c["alternativa"] == "current_plan")
    assert current["origen_plan"] == "programa demo"
    assert len(unit.rows["evaluacion.diferencias"]) == 4 * len(SEEDS)
    indicators = {row["indicador"] for row in unit.rows["evaluacion.indicadores"]}
    assert indicators == {"I11", "I12", "I13", "I15"}
    costs = {
        (row["etapa"], row["proceso_tipo"], row["alternativa"])
        for row in unit.rows["evaluacion.costos"]
    }
    assert costs == {
        ("initial", "training", "model"),
        ("initial", "search", "search"),
        ("query", "query_cold", "model"),
        ("query", "query_warm", "model"),
        ("evaluation", "evaluation", "model"),
    }


def test_a_comparison_waits_for_what_it_names(tmp_path: Path) -> None:
    unit = comparison_unit(tmp_path, publish(tmp_path), CASES)
    needs = {(need.table, tuple(need.key.values())) for need in unit.needs}
    assert ("simulacion.corridas", ("run-plan-model-4001",)) in needs
    assert ("aprendizaje.consultas", ("PRUEBA-01-E1-model",)) in needs
    assert ("simulacion.etiquetas", ("label-demo",)) in needs
    assert ("experimento.protocolos", ("P",)) in needs
    assert ("experimento.escenarios", ("E1",)) in needs


def test_its_runs_are_of_the_development_comparison(tmp_path: Path) -> None:
    runs = comparison_runs(tmp_path, publish(tmp_path))
    assert len(runs) == 3 * len(SEEDS)
    entry = runs["run-plan-model-4002"]
    assert (entry.stage, entry.protocol_id, entry.seed) == ("development_comparison", "P", 4002)
    assert dict(entry.durations_s) == PLAN_A


@pytest.mark.parametrize(
    ("metric", "pair", "expected"),
    [
        ("delay", ("model", "current_plan"), "I11"),
        ("delay", ("model", "search"), "I12"),
        ("queue", ("model", "current_plan"), "I15"),
        ("stops", ("model", "search"), "I15"),
    ],
)
def test_each_summary_has_its_thesis_indicator(
    metric: str, pair: tuple[str, str], expected: str
) -> None:
    summary = PairedSummary.model_validate(
        {
            "alternative_a": pair[0],
            "alternative_b": pair[1],
            "metric": metric,
            "scope": TOTAL,
            "unit": "s/veh",
            "pairs": 1,
            "with_value": 0,
            "missing": 1,
            "censored": 0,
            "verdicts": {},
            "families": 0,
            "mean_difference": None,
            "low": None,
            "high": None,
            "level": 0.95,
            "replicates": 1,
            "seed": 1,
        }
    )
    assert indicator_of(summary) == expected


def test_an_altered_comparison_is_not_loaded(tmp_path: Path) -> None:
    folder = publish(tmp_path)
    target = tmp_path / folder / CONTENT_FILE
    target.chmod(0o644)
    target.write_text(target.read_text(encoding="utf-8").replace("prueba", "otra"), "utf-8")
    with pytest.raises(DomainError) as caught:
        comparison_unit(tmp_path, folder, CASES)
    assert caught.value.code == ErrorCode.HASH_MISMATCH
