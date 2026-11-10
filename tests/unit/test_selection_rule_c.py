"""Regla C de DEC06 en la selección de referencias (sin SUMO).

Cada semilla es limpia, un incidente aislado (a lo sumo 1 teletransporte, 1 choque y 1 % de la
cohorte sin terminar) o un colapso; las tres cuentan con su demora. Un candidato es elegible si
todas sus semillas cuentan y los colapsos no pasan de 0 en la búsqueda ni de 1 en los finalistas.
La regla estricta del piloto de DEV14 sigue disponible y no cambia.

Datos sintéticos: métricas armadas a mano con las piezas de DEV19.
"""

import math
from typing import Any

import pytest

from semaforo.dominio.errors import ErrorCode
from semaforo.evaluacion.cohort import CohortDelay, DelaySummary
from semaforo.evaluacion.metrics import QueueSummary, StopsSummary, ZoneMetrics
from semaforo.evaluacion.run_metrics import RunMetrics
from semaforo.referencias.errors import ReferenciasError
from semaforo.referencias.selection import (
    RULE_C_POLICY,
    RULE_C_SELECTION_RULE,
    SELECTION_RULE,
    STRICT_POLICY,
    CandidateScore,
    IncidentPolicy,
    SeedOutcome,
    Stage,
    failed_seed,
    policy_for_rule,
    score_candidate,
    seed_outcome,
    select,
)

REQUESTED = 1000


def metrics(  # noqa: PLR0913 - cada argumento cambia una cifra de la corrida
    seed: int = 101,
    *,
    delay: float = 100.0,
    status: str = "complete",
    finished: int = REQUESTED,
    lower_bound: float | None = None,
    requested: int = REQUESTED,
    teleports: int = 0,
    collisions: int = 0,
    queue: float | None = 5.0,
    stops: float | None = 1.2,
    stops_bound: float | None = None,
    zone: bool = True,
) -> RunMetrics:
    total = DelaySummary.model_construct(
        status=status,
        requested=requested,
        finished=finished,
        mean_delay_s=delay if status == "complete" else None,
        lower_bound_mean_delay_s=lower_bound,
    )
    zone_metrics = ZoneMetrics.model_construct(
        queue=QueueSummary.model_construct(status="complete", mean_vehicles=queue),
        stops=StopsSummary.model_construct(mean_stops=stops, lower_bound_mean_stops=stops_bound),
    )
    return RunMetrics.model_construct(
        run_id=f"run-{seed}",
        sumo_seed=seed,
        cohort=CohortDelay.model_construct(total=total),
        zone=zone_metrics if zone else None,
        teleports_total=teleports,
        collisions=collisions,
    )


def outcome(seed: int = 101, policy: IncidentPolicy = RULE_C_POLICY, **changes: Any) -> SeedOutcome:  # noqa: ANN401
    return seed_outcome(seed, metrics(seed, **changes), policy)


def collapsed(seed: int, delay: float = 300.0) -> SeedOutcome:
    """Un colapso: 20 teletransportes y el 8 % de la cohorte sin terminar (cota inferior)."""
    return outcome(
        seed, status="censored", finished=920, lower_bound=delay, teleports=20, collisions=0
    )


def isolated(seed: int, delay: float = 110.0) -> SeedOutcome:
    """Un incidente aislado: 1 teletransporte y 1 choque, la cohorte completa."""
    return outcome(seed, delay=delay, teleports=1, collisions=1)


def clean(seed: int, delay: float = 100.0) -> SeedOutcome:
    return outcome(seed, delay=delay)


def candidate(
    name: str, stage: Stage, outcomes: list[SeedOutcome], policy: IncidentPolicy = RULE_C_POLICY
) -> CandidateScore:
    seeds = [o.seed for o in outcomes]
    return score_candidate(name, (len(name),), stage, seeds, outcomes, policy=policy)


def seeds13(*special: SeedOutcome, delay: float = 100.0) -> list[SeedOutcome]:
    """13 semillas de finalistas: las ``special`` primero y limpias las demás."""
    return [*special, *(clean(s, delay) for s in range(201 + len(special), 214))]


# La política


def test_the_rule_c_policy_has_the_approved_limits() -> None:
    assert RULE_C_POLICY.tolerant
    assert (RULE_C_POLICY.isolated_max_teleports, RULE_C_POLICY.isolated_max_collisions) == (1, 1)
    assert RULE_C_POLICY.isolated_max_unfinished_share == 0.01
    assert RULE_C_POLICY.max_collapsed("finalists") == 1
    assert RULE_C_POLICY.max_collapsed("search") == 0


def test_the_strict_policy_tolerates_nothing_and_keeps_the_pilot_text() -> None:
    assert not STRICT_POLICY.tolerant
    assert STRICT_POLICY.rule == SELECTION_RULE
    assert SELECTION_RULE.startswith("selection-1.0.0")
    assert RULE_C_POLICY.rule == RULE_C_SELECTION_RULE
    assert RULE_C_SELECTION_RULE.startswith("selection-1.1.0")


def test_a_published_rule_text_gives_back_its_policy() -> None:
    assert policy_for_rule(SELECTION_RULE) is STRICT_POLICY
    assert policy_for_rule(RULE_C_SELECTION_RULE) is RULE_C_POLICY


def test_an_unknown_rule_text_is_rejected() -> None:
    with pytest.raises(ReferenciasError) as caught:
        policy_for_rule("selection-9.9.9")
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


# Una semilla


def test_a_clean_seed_is_clean_and_keeps_its_figures() -> None:
    seed = outcome(delay=97.5, queue=12.0, stops=1.4)
    assert seed.incident_class == "clean"
    assert seed.problems == ()
    assert (seed.mean_delay_s, seed.mean_queue_veh, seed.mean_stops) == (97.5, 12.0, 1.4)
    assert seed.unfinished_share == 0.0
    assert not seed.delay_is_lower_bound
    assert seed.counted


@pytest.mark.parametrize(
    ("teleports", "collisions"),
    [(1, 0), (0, 1), (1, 1)],
)
def test_one_teleport_and_one_collision_are_an_isolated_incident(
    teleports: int, collisions: int
) -> None:
    seed = outcome(teleports=teleports, collisions=collisions)
    assert seed.incident_class == "isolated_incident"
    assert seed.counted
    assert seed.mean_delay_s == 100.0
    assert (seed.teleports, seed.collisions) == (teleports, collisions)
    assert seed.problems  # el incidente sigue anotado


@pytest.mark.parametrize(
    "changes",
    [{"teleports": 2}, {"collisions": 2}, {"teleports": 30, "collisions": 1}],
)
def test_more_incidents_than_the_isolated_limit_are_a_collapse(changes: dict[str, Any]) -> None:
    seed = outcome(**changes)
    assert seed.incident_class == "collapse"
    assert seed.counted
    assert seed.mean_delay_s == 100.0


def test_one_percent_unfinished_is_isolated_and_more_is_a_collapse() -> None:
    at_limit = outcome(status="censored", finished=990, lower_bound=95.0)
    over = outcome(status="censored", finished=989, lower_bound=95.0)
    assert at_limit.unfinished_share == pytest.approx(0.01)
    assert at_limit.incident_class == "isolated_incident"
    assert over.unfinished_share == pytest.approx(0.011)
    assert over.incident_class == "collapse"


def test_an_incomplete_cohort_scores_with_its_lower_bound() -> None:
    seed = outcome(status="censored", finished=995, lower_bound=88.0)
    assert seed.mean_delay_s == 88.0
    assert seed.delay_is_lower_bound
    assert seed.problems == ("cohort_incomplete",)


def test_an_incomplete_cohort_uses_the_lower_bound_of_the_stops_too() -> None:
    seed = outcome(status="censored", finished=995, lower_bound=88.0, stops=None, stops_bound=0.9)
    assert seed.counted
    assert seed.mean_stops == 0.9
    assert "zone_incomplete" not in seed.problems


def test_an_incomplete_cohort_without_any_stops_figure_does_not_count() -> None:
    seed = outcome(status="censored", finished=995, lower_bound=88.0, stops=None)
    assert not seed.counted
    assert seed.problems == ("cohort_incomplete", "zone_incomplete")


def test_the_strict_policy_does_not_use_a_lower_bound_of_the_stops() -> None:
    seed = outcome(
        policy=STRICT_POLICY,
        status="censored",
        finished=995,
        lower_bound=88.0,
        stops=None,
        stops_bound=0.9,
    )
    assert not seed.counted
    assert seed.mean_stops is None


def test_a_complete_cohort_is_not_marked_as_a_lower_bound() -> None:
    assert not outcome(teleports=1).delay_is_lower_bound


@pytest.mark.parametrize(
    "changes",
    [
        {"zone": False},
        {"queue": None},
        {"stops": None},
        {"zone": False, "teleports": 1},
        {"status": "empty", "finished": 0, "requested": 0},
        {"status": "censored", "finished": 990, "lower_bound": None},
    ],
)
def test_a_seed_that_cannot_be_measured_does_not_count(changes: dict[str, Any]) -> None:
    seed = outcome(**changes)
    assert seed.incident_class is None
    assert not seed.counted
    assert seed.mean_delay_s is None
    assert seed.mean_queue_veh is None
    assert seed.mean_stops is None


def test_a_failed_run_does_not_count() -> None:
    assert not failed_seed(101, "run-x", "failed", "run_failed", "falló").counted


def test_the_strict_policy_still_discards_the_same_isolated_incident() -> None:
    seed = outcome(policy=STRICT_POLICY, teleports=1, collisions=1)
    assert seed.incident_class is None
    assert not seed.counted
    assert seed.mean_delay_s is None
    assert seed.problems == ("teleports", "collisions")


def test_the_strict_policy_keeps_the_trace_of_the_pilot() -> None:
    keys = set(outcome(policy=STRICT_POLICY).to_json())
    assert keys == {
        "seed",
        "run_id",
        "run_status",
        "mean_delay_s",
        "mean_queue_veh",
        "mean_stops",
        "teleports",
        "collisions",
        "problems",
        "message",
    }


def test_the_rule_c_trace_adds_the_class_and_the_unfinished_share() -> None:
    data = outcome(teleports=1).to_json()
    assert data["incident_class"] == "isolated_incident"
    assert data["unfinished_share"] == 0.0
    assert "delay_is_lower_bound" not in data
    assert outcome(status="censored", finished=995, lower_bound=88.0).to_json()[
        "delay_is_lower_bound"
    ]


# Un candidato


def test_a_search_candidate_with_isolated_incidents_is_eligible() -> None:
    score = candidate("a", "search", [clean(101), isolated(102, 110.0), isolated(103, 120.0)])
    assert score.eligible
    assert score.score_s == pytest.approx(110.0)
    assert score.incident_classes == {"clean": 1, "isolated_incident": 2}


def test_a_search_candidate_does_not_tolerate_a_collapse() -> None:
    score = candidate("a", "search", [clean(101), clean(102), collapsed(103)])
    assert not score.eligible
    assert score.score_s is None
    assert score.incident_classes == {"clean": 2, "collapse": 1}


def test_a_finalist_tolerates_one_collapse_in_thirteen_seeds() -> None:
    score = candidate("a", "finalists", seeds13(collapsed(201, delay=400.0)))
    assert score.eligible
    assert score.incident_classes == {"clean": 12, "collapse": 1}


def test_the_collapse_enters_the_average_with_its_delay() -> None:
    score = candidate("a", "finalists", seeds13(collapsed(201, delay=400.0)))
    assert score.score_s == pytest.approx(math.fsum([400.0] + [100.0] * 12) / 13)


def test_a_finalist_with_two_collapses_is_ineligible() -> None:
    score = candidate("a", "finalists", seeds13(collapsed(201), collapsed(202)))
    assert not score.eligible
    assert score.incident_classes == {"clean": 11, "collapse": 2}


def test_a_seed_that_does_not_count_makes_the_candidate_ineligible() -> None:
    bad = outcome(202, zone=False)
    score = candidate("a", "finalists", seeds13(clean(201), bad))
    assert not score.eligible


def test_a_missing_seed_makes_the_candidate_ineligible() -> None:
    score = score_candidate("a", (1,), "search", [101, 102], [clean(101)], policy=RULE_C_POLICY)
    assert not score.eligible
    assert score.missing_seeds == (102,)


def test_the_queue_and_stops_are_the_mean_of_every_seed() -> None:
    first = outcome(201, queue=4.0, stops=1.0)
    second = outcome(202, status="censored", finished=900, lower_bound=300.0, queue=20.0, stops=3.0)
    score = candidate("a", "finalists", [first, second])
    assert score.eligible
    assert score.mean_queue_veh == pytest.approx(12.0)
    assert score.mean_stops == pytest.approx(2.0)


def test_the_strict_policy_still_rejects_a_candidate_with_a_collapse() -> None:
    strict = [
        outcome(s, STRICT_POLICY, teleports=20) if s == 201 else outcome(s, STRICT_POLICY)
        for s in range(201, 214)
    ]
    score = candidate("a", "finalists", strict, STRICT_POLICY)
    assert not score.eligible
    assert score.incident_classes == {}


def test_the_candidate_trace_counts_the_classes_only_with_the_rule_c() -> None:
    with_c = candidate("a", "finalists", seeds13(isolated(201), collapsed(202))).to_json()
    assert with_c["incident_classes"] == {"clean": 11, "collapse": 1, "isolated_incident": 1}
    strict = [outcome(s, STRICT_POLICY) for s in range(201, 214)]
    assert "incident_classes" not in candidate("a", "finalists", strict, STRICT_POLICY).to_json()


# La referencia


def pilot_like(policy: IncidentPolicy) -> tuple[list[CandidateScore], list[CandidateScore]]:
    """Tres finalistas parecidos a los del piloto: ninguno tiene sus 13 semillas limpias."""

    def finalist(name: str, delay: float, special: dict[int, dict[str, Any]]) -> CandidateScore:
        outcomes = [outcome(s, policy, delay=delay, **special.get(s, {})) for s in range(201, 214)]
        return candidate(name, "finalists", outcomes, policy)

    collapse = {
        "status": "censored",
        "finished": 920,
        "lower_bound": 200.0,
        "teleports": 20,
    }
    one_isolated = {"teleports": 1, "collisions": 1}
    unfinished = {"status": "censored", "finished": 995, "lower_bound": 130.0}
    search = [
        candidate(name, "search", [outcome(s, policy, delay=d) for s in (101, 102, 103)], policy)
        for name, d in (("fast", 60.0), ("mid", 90.0), ("slow", 130.0))
    ]
    finalists = [
        finalist("fast", 76.0, {201: collapse, 202: one_isolated}),
        finalist("mid", 90.0, {201: one_isolated, 202: one_isolated}),
        finalist("slow", 130.0, {201: unfinished}),
    ]
    return search, finalists


def test_the_rule_c_finds_a_reference_where_the_strict_rule_found_none() -> None:
    search, finalists = pilot_like(RULE_C_POLICY)
    chosen = select(search, finalists, 3, 2.0, RULE_C_POLICY)
    assert chosen.status == "reference"
    assert chosen.reason is None
    assert chosen.winner is not None
    assert chosen.rule == RULE_C_SELECTION_RULE
    assert chosen.to_json()["rule"] == RULE_C_SELECTION_RULE
    strict_search, strict_finalists = pilot_like(STRICT_POLICY)
    refused = select(strict_search, strict_finalists, 3, 2.0, STRICT_POLICY)
    assert refused.status == "no_reference"
    assert refused.reason == "no_eligible_finalist"
    assert refused.rule == SELECTION_RULE


def test_the_best_mean_wins_even_if_one_of_its_seeds_collapsed() -> None:
    fast = candidate("fast", "finalists", seeds13(collapsed(201, delay=400.0), delay=70.0))
    slow = candidate("slow", "finalists", seeds13(delay=130.0))
    search = [
        candidate("fast", "search", [clean(s, 60.0) for s in (101, 102, 103)]),
        candidate("slow", "search", [clean(s, 120.0) for s in (101, 102, 103)]),
    ]
    chosen = select(search, [fast, slow], 2, 2.0, RULE_C_POLICY)
    assert chosen.winner is not None
    assert chosen.winner.candidate_id == "fast"


def test_only_ineligible_candidates_are_counted_by_problem() -> None:
    tolerated = candidate("ok", "finalists", seeds13(isolated(201)))
    refused = candidate("bad", "finalists", seeds13(collapsed(201), collapsed(202)))
    search = [
        candidate(name, "search", [clean(s) for s in (101, 102, 103)]) for name in ("ok", "bad")
    ]
    chosen = select(search, [tolerated, refused], 2, 2.0, RULE_C_POLICY)
    assert chosen.ineligible_finalists == {"cohort_incomplete": 1, "teleports": 1}


def test_scores_made_with_another_rule_are_rejected() -> None:
    search = [candidate("a", "search", [clean(s) for s in (101, 102, 103)], STRICT_POLICY)]
    final = [candidate("a", "finalists", seeds13(), RULE_C_POLICY)]
    with pytest.raises(ReferenciasError) as caught:
        select(search, final, 1, 2.0, RULE_C_POLICY)
    assert caught.value.code == ErrorCode.OUTPUT_INVALID
    assert caught.value.field == "rule"
