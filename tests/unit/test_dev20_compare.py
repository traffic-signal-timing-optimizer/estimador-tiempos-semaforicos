"""Núcleo de la comparación de alternativas (DEV20 F1; QA18, QA25, QA26 y QA28), sin SUMO.

- QA18: una semilla repetida o de otra etapa del protocolo detiene la comparación; dos alternativas
  del mismo escenario y semilla con otra demanda o red, también.
- QA25: los vehículos pedidos, terminados, sin terminar y no insertados se conservan; una corrida
  que falta o falla queda como tal, sin reemplazo; Webster no aplicable lleva su motivo.
- QA26: un plan que solo atiende a los rápidos (cohorte censurada) no sale ganador por la media
  de los que terminaron.
- QA28: el resumen agrega semillas, escenarios y familias con el mismo peso; el intervalo
  remuestrea familias y se repite igual. Coincide con un cálculo a mano.
"""

import pytest

from search_tools import FINAL_SEEDS, SEARCH_SEEDS, protocol
from semaforo.dominio.errors import ErrorCode
from semaforo.evaluacion.cohort import CohortDelay, DelaySummary
from semaforo.evaluacion.compare import (
    TOTAL,
    AlternativePlan,
    Measure,
    SeedRun,
    check_same_demand,
    check_seeds,
    comparison_rows,
    failed_seed_run,
    paired_differences,
    seed_run,
    summarize,
    verdict,
)
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.metrics import QueueSummary, StopsSummary, ZoneMetrics
from semaforo.evaluacion.run_metrics import RunMetrics

SEEDS = [4001, 4002]
ROUTES = "a" * 64
NETWORK = "b" * 64


def complete(value: float) -> Measure:
    return Measure(status="complete", value=value)


def censored(bound: float) -> Measure:
    return Measure(status="censored", value=bound)


def plan(
    scenario: str, alternative: str, key: str | None, family: str = "F1", reason: str | None = None
) -> AlternativePlan:
    return AlternativePlan.model_validate(
        {
            "scenario_id": scenario,
            "family_id": family,
            "alternative": alternative,
            "applicable": key is not None,
            "reason": reason,
            "plan_key": key,
            "plan_s": None if key is None else {"s1": 30.0},
            "source_id": f"src-{alternative}",
        }
    )


def run(  # noqa: PLR0913  (cada argumento cambia una cifra de la corrida)
    scenario: str,
    key: str,
    seed: int,
    delay: Measure,
    *,
    routes: str = ROUTES,
    network: str = NETWORK,
    access: Measure | None = None,
) -> SeedRun:
    return SeedRun(
        scenario_id=scenario,
        plan_key=key,
        seed=seed,
        run_id=f"run-{scenario}-{key}-{seed}",
        run_status="succeeded",
        routes_sha256=routes,
        network_sha256=network,
        requested=100,
        finished=100 if delay.status == "complete" else 60,
        unfinished=0 if delay.status == "complete" else 40,
        not_inserted=0,
        measures={"delay": {TOTAL: delay, "norte": access or delay}},
    )


# --- QA18: semillas y misma demanda --------------------------------------------------------------


def test_new_seeds_pass() -> None:
    check_seeds(protocol(), [4001, 4002, 4003])


@pytest.mark.parametrize(
    "seeds",
    [[4001, 4001], [101, 4001], [201], [301, 4002]],
    ids=["repetida", "de-busqueda", "de-finalistas", "de-prueba-final"],
)
def test_a_reused_seed_stops_the_comparison(seeds: list[int]) -> None:
    with pytest.raises(EvaluacionError) as caught:
        check_seeds(protocol(), seeds)
    assert caught.value.code == ErrorCode.SPLIT_LEAKAGE


def test_a_final_comparison_uses_exactly_the_final_seeds() -> None:
    check_seeds(protocol(), list(reversed(FINAL_SEEDS)), kind="final")


@pytest.mark.parametrize(
    "seeds",
    [[4001], FINAL_SEEDS[:1], [*FINAL_SEEDS, 4001], [*FINAL_SEEDS, FINAL_SEEDS[0]], SEARCH_SEEDS],
    ids=["nuevas", "solo-una", "una-de-mas", "repetida", "de-busqueda"],
)
def test_a_final_comparison_with_other_seeds_stops(seeds: list[int]) -> None:
    with pytest.raises(EvaluacionError) as caught:
        check_seeds(protocol(), seeds, kind="final")
    assert caught.value.code == ErrorCode.SPLIT_LEAKAGE


@pytest.mark.parametrize("seeds", [[], [-1]])
def test_no_seeds_or_a_negative_one_is_invalid(seeds: list[int]) -> None:
    with pytest.raises(EvaluacionError) as caught:
        check_seeds(protocol(), seeds)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def two_alternatives(
    routes: str = ROUTES, network: str = NETWORK
) -> tuple[list[AlternativePlan], list[SeedRun]]:
    plans = [plan("E1", "model", "pA"), plan("E1", "current_plan", "pB")]
    runs = [run("E1", "pA", s, complete(50.0)) for s in SEEDS] + [
        run("E1", "pB", s, complete(60.0), routes=routes, network=network) for s in SEEDS
    ]
    return plans, runs


def test_the_same_demand_and_network_pass() -> None:
    plans, runs = two_alternatives()
    check_same_demand(comparison_rows(plans, runs, SEEDS))


@pytest.mark.parametrize(
    ("other", "field"),
    [({"routes": "c" * 64}, "routes_sha256"), ({"network": "d" * 64}, "network_sha256")],
)
def test_another_demand_or_network_stops_the_comparison(other: dict[str, str], field: str) -> None:
    plans, runs = two_alternatives(**other)
    with pytest.raises(EvaluacionError) as caught:
        check_same_demand(comparison_rows(plans, runs, SEEDS))
    assert (caught.value.code, caught.value.field) == (ErrorCode.HASH_MISMATCH, field)


# --- QA25: nada se reemplaza ni se esconde ------------------------------------------------------


def test_a_missing_or_failed_run_stays_and_webster_says_why() -> None:
    plans = [
        plan("E1", "model", "pA"),
        plan("E1", "current_plan", "pB"),
        plan("E1", "webster", None, reason="Y = 1,08: la intersección está sobresaturada"),
    ]
    runs = [
        run("E1", "pA", 4001, complete(50.0)),
        failed_seed_run("E1", "pA", 4002, run_id="r", run_status="failed", reason="SUMO falló"),
        run("E1", "pB", 4001, complete(60.0)),
    ]
    rows = comparison_rows(plans, runs, SEEDS)
    assert len(rows) == 6
    status = {(r.alternative, r.seed): r.run_status for r in rows}
    assert status == {
        ("model", 4001): "succeeded",
        ("model", 4002): "failed",
        ("current_plan", 4001): "succeeded",
        ("current_plan", 4002): "missing",
        ("webster", 4001): None,
        ("webster", 4002): None,
    }
    webster = [r for r in rows if r.alternative == "webster"]
    assert all(not r.applicable and r.reason and "sobresaturada" in r.reason for r in webster)

    differences = paired_differences(
        rows, runs, "model", "current_plan", metric="delay", tolerance=2.0
    )
    assert [d.verdict for d in differences] == ["a_lower", "not_comparable"]
    summary = summarize(differences, level=0.95, replicates=200, seed=20)
    assert (summary.pairs, summary.with_value, summary.missing) == (2, 1, 1)

    against_webster = paired_differences(
        rows, runs, "model", "webster", metric="delay", tolerance=2.0
    )
    assert {d.verdict for d in against_webster} == {"not_comparable"}
    assert "sobresaturada" in against_webster[0].reason


def test_the_cohort_counts_are_kept() -> None:
    delay = DelaySummary(
        requested=10,
        finished=7,
        unfinished=2,
        not_inserted=1,
        status="censored",
        sum_delay_s=400.0,
        mean_delay_s=None,
        mean_time_loss_s=None,
        mean_depart_delay_s=None,
        lower_bound_mean_delay_s=40.0,
        lower_bound_mean_time_loss_s=30.0,
        lower_bound_mean_depart_delay_s=10.0,
    )
    metrics = RunMetrics.model_construct(
        run_id="run-1",
        scenario_id="E1",
        sumo_seed=4001,
        cohort=CohortDelay.model_construct(total=delay, by_access={"norte": delay}),
        zone=ZoneMetrics.model_construct(
            queue=QueueSummary.model_construct(status="incomplete", mean_vehicles=None),
            queue_by_access={},
            stops=StopsSummary.model_construct(
                status="censored", mean_stops=None, lower_bound_mean_stops=0.5
            ),
            stops_by_access={},
        ),
        zone_unavailable=None,
        teleports_total=3,
        collisions=1,
    )
    measured = seed_run(
        metrics, plan_key="pA", routes_sha256=ROUTES, network_sha256=NETWORK, incident_class="x"
    )
    counts = (measured.requested, measured.finished, measured.unfinished, measured.not_inserted)
    assert counts == (10, 7, 2, 1)
    assert (measured.teleports, measured.collisions, measured.seed) == (3, 1, 4001)
    assert measured.measures["delay"][TOTAL] == censored(40.0)
    assert measured.measures["delay"]["norte"] == censored(40.0)
    assert measured.measures["stops"][TOTAL] == censored(0.5)
    queue = measured.measures["queue"][TOTAL]
    assert queue.status == "missing"
    assert queue.reason is not None


def test_a_run_without_its_zone_says_why() -> None:
    delay = DelaySummary.model_construct(
        status="empty", mean_delay_s=None, requested=0, finished=0, unfinished=0, not_inserted=0
    )
    metrics = RunMetrics.model_construct(
        run_id="run-1",
        scenario_id="E1",
        sumo_seed=4001,
        cohort=CohortDelay.model_construct(total=delay, by_access={}),
        zone=None,
        zone_unavailable="corrida 1.0.0 sin FCD",
        teleports_total=0,
        collisions=0,
    )
    measured = seed_run(metrics, plan_key="pA", routes_sha256=ROUTES, network_sha256=NETWORK)
    assert measured.measures["queue"][TOTAL].reason == "corrida 1.0.0 sin FCD"
    assert measured.measures["delay"][TOTAL].status == "missing"


def test_a_failed_run_cannot_say_it_succeeded() -> None:
    with pytest.raises(EvaluacionError):
        failed_seed_run("E1", "pA", 1, run_id=None, run_status="succeeded", reason="x")


def test_repeated_alternatives_or_runs_are_refused() -> None:
    plans, runs = two_alternatives()
    with pytest.raises(EvaluacionError):
        comparison_rows([*plans, plans[0]], runs, SEEDS)
    with pytest.raises(EvaluacionError):
        comparison_rows(plans, [*runs, runs[0]], SEEDS)


# --- QA26: la censura no premia al plan que atasca -----------------------------------------------


def test_verdict_by_hand() -> None:
    assert verdict(complete(50.0), complete(60.0), 2.0)[0] == "a_lower"
    assert verdict(complete(61.0), complete(60.0), 2.0)[0] == "equal"
    assert verdict(complete(70.0), complete(60.0), 2.0)[0] == "b_lower"
    assert verdict(complete(50.0), censored(80.0), 2.0)[0] == "a_lower"
    assert verdict(complete(79.0), censored(80.0), 2.0)[0] == "undetermined"
    assert verdict(censored(80.0), complete(50.0), 2.0)[0] == "b_lower"
    assert verdict(censored(80.0), censored(90.0), 2.0)[0] == "undetermined"
    gone = Measure(status="missing", value=None, reason="sin FCD")
    assert verdict(gone, complete(1.0), 2.0)[0] == "not_comparable"


def test_a_plan_that_only_serves_fast_vehicles_does_not_win() -> None:
    """A deja 40 de 100 vehículos sin terminar: la media de sus 60 terminados es 20 s, pero lo
    medido entre los 100 pedidos (cota inferior) es 70 s. B termina todo con 60 s."""
    plans = [plan("E1", "model", "pA"), plan("E1", "current_plan", "pB")]
    runs = [run("E1", "pA", s, censored(70.0)) for s in SEEDS] + [
        run("E1", "pB", s, complete(60.0)) for s in SEEDS
    ]
    rows = comparison_rows(plans, runs, SEEDS)
    differences = paired_differences(
        rows, runs, "model", "current_plan", metric="delay", tolerance=2.0
    )
    assert {d.verdict for d in differences} == {"b_lower"}
    assert all(d.censored and d.difference == pytest.approx(10.0) for d in differences)
    summary = summarize(differences, level=0.95, replicates=200, seed=20)
    assert summary.verdicts["a_lower"] == 0
    assert summary.censored == 2
    assert summary.mean_difference == pytest.approx(10.0)


def test_a_censored_plan_whose_bound_does_not_decide_is_undetermined() -> None:
    plans = [plan("E1", "model", "pA"), plan("E1", "current_plan", "pB")]
    runs = [run("E1", "pA", s, censored(55.0)) for s in SEEDS] + [
        run("E1", "pB", s, complete(60.0)) for s in SEEDS
    ]
    rows = comparison_rows(plans, runs, SEEDS)
    differences = paired_differences(
        rows, runs, "model", "current_plan", metric="delay", tolerance=2.0
    )
    assert {d.verdict for d in differences} == {"undetermined"}


def test_differences_by_access() -> None:
    plans, _ = two_alternatives()
    runs = [run("E1", "pA", s, complete(50.0), access=complete(10.0)) for s in SEEDS] + [
        run("E1", "pB", s, complete(60.0), access=complete(30.0)) for s in SEEDS
    ]
    rows = comparison_rows(plans, runs, SEEDS)
    by_access = paired_differences(
        rows, runs, "model", "current_plan", metric="delay", scope="norte", tolerance=2.0
    )
    assert [d.difference for d in by_access] == [-20.0, -20.0]
    unknown = paired_differences(
        rows, runs, "model", "current_plan", metric="delay", scope="sur", tolerance=2.0
    )
    assert {d.verdict for d in unknown} == {"not_comparable"}


def test_the_same_alternative_twice_is_refused() -> None:
    plans, runs = two_alternatives()
    with pytest.raises(EvaluacionError):
        paired_differences(
            comparison_rows(plans, runs, SEEDS), runs, "model", "model", metric="delay", tolerance=0
        )


# --- QA28: agregación y remuestreo por familias ------------------------------------------------


def three_families() -> tuple[list[AlternativePlan], list[SeedRun]]:
    """F1 tiene dos escenarios; F2 y F3, uno. Diferencias (modelo menos vigente), a mano:

    - F1: E1 = (-10, -20) → -15; E2 = (-30, -30) → -30; familia F1 = -22,5;
    - F2: E3 = (0, +10) → +5;
    - F3: E4 = (+40, +40) → +40;
    - media por familias = (-22,5 + 5 + 40) / 3 = 7,5. La media de las 8 semillas sería 3,75.
    """
    values = {
        ("E1", "F1"): (-10.0, -20.0),
        ("E2", "F1"): (-30.0, -30.0),
        ("E3", "F2"): (0.0, 10.0),
        ("E4", "F3"): (40.0, 40.0),
    }
    plans: list[AlternativePlan] = []
    runs: list[SeedRun] = []
    for (scenario, family), diffs in values.items():
        plans += [
            plan(scenario, "model", "pA", family),
            plan(scenario, "current_plan", "pB", family),
        ]
        for seed, diff in zip(SEEDS, diffs, strict=True):
            runs += [
                run(scenario, "pA", seed, complete(100.0 + diff)),
                run(scenario, "pB", seed, complete(100.0)),
            ]
    return plans, runs


def test_the_summary_weighs_families_equally() -> None:
    plans, runs = three_families()
    differences = paired_differences(
        comparison_rows(plans, runs, SEEDS),
        runs,
        "model",
        "current_plan",
        metric="delay",
        tolerance=2.0,
    )
    summary = summarize(differences, level=0.95, replicates=2000, seed=20)
    assert summary.families == 3
    assert summary.pairs == summary.with_value == 8
    assert summary.mean_difference == pytest.approx(7.5)
    low, high = summary.low, summary.high
    assert low is not None and high is not None
    assert -22.5 <= low <= 7.5 <= high <= 40.0


def test_the_interval_repeats_with_the_same_seed() -> None:
    plans, runs = three_families()
    differences = paired_differences(
        comparison_rows(plans, runs, SEEDS),
        runs,
        "model",
        "current_plan",
        metric="delay",
        tolerance=2.0,
    )
    first = summarize(differences, level=0.95, replicates=500, seed=20)
    again = summarize(differences, level=0.95, replicates=500, seed=20)
    assert first == again
    assert first.seed == 20


def test_a_single_family_gives_a_point_interval() -> None:
    plans = [plan("E1", "model", "pA"), plan("E1", "current_plan", "pB")]
    runs = [run("E1", "pA", s, complete(50.0)) for s in SEEDS] + [
        run("E1", "pB", s, complete(60.0)) for s in SEEDS
    ]
    differences = paired_differences(
        comparison_rows(plans, runs, SEEDS),
        runs,
        "model",
        "current_plan",
        metric="delay",
        tolerance=2.0,
    )
    summary = summarize(differences, level=0.95, replicates=100, seed=20)
    assert (summary.mean_difference, summary.low, summary.high) == (-10.0, -10.0, -10.0)


def test_without_any_value_the_summary_has_no_mean() -> None:
    plans = [plan("E1", "model", "pA"), plan("E1", "webster", None, reason="no aplica")]
    runs = [run("E1", "pA", s, complete(50.0)) for s in SEEDS]
    differences = paired_differences(
        comparison_rows(plans, runs, SEEDS), runs, "model", "webster", metric="delay", tolerance=2.0
    )
    summary = summarize(differences, level=0.95, replicates=100, seed=20)
    assert (summary.mean_difference, summary.low, summary.families) == (None, None, 0)
    assert summary.missing == 2


@pytest.mark.parametrize(
    ("level", "replicates"), [(0.0, 10), (1.0, 10), (0.95, 0)], ids=["0", "1", "sin-remuestreo"]
)
def test_bad_interval_settings_are_refused(level: float, replicates: int) -> None:
    plans, runs = three_families()
    differences = paired_differences(
        comparison_rows(plans, runs, SEEDS),
        runs,
        "model",
        "current_plan",
        metric="delay",
        tolerance=2.0,
    )
    with pytest.raises(EvaluacionError):
        summarize(differences, level=level, replicates=replicates, seed=20)


def test_mixed_or_empty_differences_are_refused() -> None:
    plans, runs = three_families()
    rows = comparison_rows(plans, runs, SEEDS)
    delay = paired_differences(rows, runs, "model", "current_plan", metric="delay", tolerance=2.0)
    by_access = paired_differences(
        rows, runs, "model", "current_plan", metric="delay", scope="norte", tolerance=2.0
    )
    with pytest.raises(EvaluacionError):
        summarize([*delay, *by_access], level=0.95, replicates=10, seed=20)
    with pytest.raises(EvaluacionError):
        summarize([], level=0.95, replicates=10, seed=20)


def test_an_alternative_plan_must_be_coherent() -> None:
    with pytest.raises(ValueError, match="dice por qué"):
        plan("E1", "webster", None, reason=None)
    with pytest.raises(ValueError, match="lleva su plan"):
        AlternativePlan.model_validate(
            {
                "scenario_id": "E1",
                "family_id": "F1",
                "alternative": "model",
                "applicable": True,
                "plan_key": None,
            }
        )
