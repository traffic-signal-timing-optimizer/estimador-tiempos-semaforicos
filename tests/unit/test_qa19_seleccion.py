"""QA19 y QA15 para la selección entre la mediana y XGBoost (DEV16 F4; D17 a D22 de F0; sin SUMO).

- D17: el orden de los cinco criterios, con sus márgenes (más de 2 s de demora, más de 1 s de
  error); ante la duda gana la mediana. **No obliga a que gane XGBoost** (QA19).
- D18: el plan actual se simula y se informa, pero no compite.
- D20: el intervalo remuestrea familias con semilla fija y no decide nada.
- D21: el registro trae todas las propuestas, sus correcciones y cada semilla.
- QA15: alterar una etiqueta de la prueba no cambia la selección.

La simulación es falsa: la demora de cada semilla sale de una fórmula del plan, no de SUMO.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest

from learning_tools import NOW, PROTOCOL, labels_for_all
from scenario_tools import publish_set, the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, train_xgboost
from semaforo.aprendizaje.dataset import Dataset, build_dataset
from semaforo.aprendizaje.model_selection import (
    CandidateInfo,
    ModelSelection,
    Proposal,
    SeedRecord,
    SelectionError,
    decide,
    paired_interval,
    plan_key,
    propose,
    publish_selection,
    read_selection,
)
from semaforo.aprendizaje.split_access import ids_for
from semaforo.aprendizaje.split_store import publish_split, read_split
from semaforo.aprendizaje.splits import PROVISIONAL_POLICY
from semaforo.aprendizaje.train import fit_median
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import prepare
from semaforo.trazabilidad.store import TrazabilidadError

SEEDS = [2001, 2002, 2003]
CURRENT = {"s1": 30.0, "s4": 30.0}
INFOS = [
    CandidateInfo(name="median", model_id="model-median-x", training_id="training-m"),
    CandidateInfo(name="xgboost", model_id="model-xgboost-x", training_id="training-x"),
    CandidateInfo(name="current_plan", model_id=None, training_id=None),
]
Predictor = Callable[[Sequence[float]], Sequence[float]]


# --- ayudas -------------------------------------------------------------------------------------


def a_row(number: int, assignment: str) -> dict[str, object]:
    north = 200.0 + 40.0 * number
    east = 900.0 - 25.0 * number
    return {
        "scenario_id": f"{assignment[:3]}-{number:02d}",
        "group_id": f"F{assignment[:3]}{number:02d}",
        "label_id": f"label-{assignment[:3]}-{number:02d}",
        "assignment": assignment,
        "features": [north, 1.0, east, 1.0, north, east],
        "targets": [10.0 + north / 20.0, 5.0 + east / 30.0],
    }


def dataset(validation: int = 4) -> Dataset:
    rows = [a_row(n, "train") for n in range(6)] + [
        a_row(n, "validation") for n in range(validation)
    ]
    return Dataset.model_validate(
        {
            "dataset_id": "dataset-sintetico",
            "case_id": "SYNTHETIC_DEMO",
            "case_version": "1.0.0",
            "split_id": "split-sintetico",
            "scenario_set_content_id": "set-sintetico",
            "protocol_id": PROTOCOL,
            "input_order": ["a", "b", "c", "d", "e", "f"],
            "vector_inputs": 4,
            "summary_inputs": 2,
            "output_order": ["s1", "s4"],
            "fixed_s": 8.0,
            "rows": rows,
            "excluded": [],
        }
    )


def follows(features: Sequence[float]) -> list[float]:
    """Un predictor que acierta la etiqueta (con decimales que hay que redondear al tick)."""
    return [10.0 + features[0] / 20.0 + 0.3, 5.0 + features[2] / 30.0 - 0.3]


def constant(features: Sequence[float]) -> list[float]:
    del features
    return [25.0, 25.0]


def proposals_for(
    data: Dataset, median: Predictor = constant, xgboost: Predictor = follows
) -> list[Proposal]:
    return propose(data, prepare(the_case()), {"median": median, "xgboost": xgboost}, CURRENT)


def simulate(
    proposals: Sequence[Proposal],
    delay: Callable[[Proposal, int], float | None],
) -> list[SeedRecord]:
    """Semillas falsas: la demora la da ``delay`` (None = la semilla no cuenta)."""
    records: dict[tuple[str, str, int], SeedRecord] = {}
    for proposal in proposals:
        if not proposal.admissible or proposal.final_s is None:
            continue
        key = plan_key(proposal.final_s)
        for seed in SEEDS:
            value = delay(proposal, seed)
            records[(proposal.scenario_id, key, seed)] = SeedRecord(
                scenario_id=proposal.scenario_id,
                plan_key=key,
                seed=seed,
                run_id=f"run-{proposal.scenario_id}-{key}-{seed}",
                inputs_dir=None,
                run_status="succeeded",
                counted=value is not None,
                mean_delay_s=value,
                delay_is_lower_bound=False,
                mean_queue_veh=1.0,
                mean_stops=0.5,
                teleports=0,
                collisions=0,
                incident_class="clean" if value is not None else None,
                unfinished_share=0.0,
                problems=[] if value is not None else ["zone_incomplete"],
            )
    return list(records.values())


def by_candidate(values: Mapping[str, float]) -> Callable[[Proposal, int], float]:
    def delay(proposal: Proposal, seed: int) -> float:
        return values[proposal.candidate] + (seed - 2000) * 0.1

    return delay


def choose(
    proposals: Sequence[Proposal], delay: Callable[[Proposal, int], float | None]
) -> ModelSelection:
    return decide(
        dataset(),
        proposals,
        simulate(proposals, delay),
        INFOS,
        protocol_id=PROTOCOL,
        selection_rule="selection-1.2.0",
        rules_version="reglas",
        seeds=SEEDS,
    )


# --- propuestas ---------------------------------------------------------------------------------


def test_each_validation_scenario_gets_three_corrected_plans() -> None:
    data = dataset()
    proposals = proposals_for(data)
    validation = [row.scenario_id for row in data.rows_of("validation")]
    assert [p.scenario_id for p in proposals] == [s for s in validation for _ in range(3)]
    assert [p.candidate for p in proposals[:3]] == ["median", "xgboost", "current_plan"]
    xgb = proposals[1]
    assert xgb.status == "corrected"
    assert xgb.final_s is not None
    assert xgb.original_s is not None
    assert xgb.final_s["s1"] == round(xgb.original_s["s1"])
    assert set(xgb.final_s) == {"s1", "s2", "s3", "s4", "s5", "s6"}
    assert proposals[0].status == "accepted"
    assert proposals[2].final_s == {
        "s1": 30.0,
        "s2": 3.0,
        "s3": 1.0,
        "s4": 30.0,
        "s5": 3.0,
        "s6": 1.0,
    }


def test_a_proposal_out_of_limits_is_corrected_to_a_valid_plan() -> None:
    proposals = proposals_for(dataset(), median=lambda _: [80.0, 2.0])
    median = proposals[0]
    assert median.status == "corrected"
    assert median.violated_before
    assert median.violated_after == []
    assert median.final_s is not None
    assert (median.final_s["s1"], median.final_s["s4"]) == (50.0, 10.0)


def test_a_failing_predictor_is_recorded_and_does_not_stop_the_selection() -> None:
    def broken(features: Sequence[float]) -> list[float]:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "fuera de servicio", "features")

    proposals = proposals_for(dataset(), xgboost=broken)
    failed = [p for p in proposals if p.candidate == "xgboost"]
    assert {p.status for p in failed} == {"failed"}
    assert failed[0].message == "fuera de servicio"
    proposals_nan = proposals_for(dataset(), xgboost=lambda _: [float("nan"), 1.0])
    assert {p.status for p in proposals_nan if p.candidate == "xgboost"} == {"failed"}


def test_the_candidates_must_be_the_median_and_xgboost() -> None:
    with pytest.raises(SelectionError):
        propose(dataset(), prepare(the_case()), {"median": constant}, CURRENT)


# --- D17: el orden de los criterios -------------------------------------------------------------


def test_more_than_two_seconds_of_delay_decides() -> None:
    proposals = proposals_for(dataset())
    result = choose(
        proposals, by_candidate({"median": 40.0, "xgboost": 37.0, "current_plan": 60.0})
    )
    assert result.winner == "xgboost"
    assert result.winner_model_id == "model-xgboost-x"
    assert [r.evaluated for r in result.results] == [True, True, True, False, False]
    assert result.results[2].decided


def test_two_seconds_or_less_is_a_tie_and_precision_decides() -> None:
    proposals = proposals_for(dataset())
    result = choose(
        proposals, by_candidate({"median": 40.0, "xgboost": 38.0, "current_plan": 60.0})
    )
    assert not result.results[2].decided
    assert result.results[3].decided
    assert result.winner == "xgboost"  # acierta la etiqueta; la mediana no


def test_the_median_wins_when_everything_ties() -> None:
    proposals = proposals_for(dataset(), median=follows)
    result = choose(
        proposals, by_candidate({"median": 40.0, "xgboost": 40.0, "current_plan": 60.0})
    )
    assert result.winner == "median"
    assert result.results[4].decided
    assert "más barata" in result.reason


def test_the_median_can_win_on_delay() -> None:
    """QA19: no obliga a que gane XGBoost."""
    proposals = proposals_for(dataset())
    result = choose(
        proposals, by_candidate({"median": 30.0, "xgboost": 40.0, "current_plan": 20.0})
    )
    assert result.winner == "median"


def test_the_current_plan_never_competes_even_if_it_is_better() -> None:
    proposals = proposals_for(dataset())
    result = choose(proposals, by_candidate({"median": 40.0, "xgboost": 37.0, "current_plan": 1.0}))
    assert result.winner == "xgboost"
    context = next(c for c in result.candidates if c.name == "current_plan")
    assert not context.competes
    assert context.mean_delay_s is not None


def test_without_full_coverage_a_candidate_is_out() -> None:
    calls = {"n": 0}

    def sometimes(features: Sequence[float]) -> list[float]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise DomainError(ErrorCode.INPUT_SCHEMA, "una falla", "features")
        return follows(features)

    proposals = proposals_for(dataset(), xgboost=sometimes)
    result = choose(
        proposals, by_candidate({"median": 50.0, "xgboost": 30.0, "current_plan": 60.0})
    )
    assert result.winner == "median"
    assert result.results[1].decided
    assert result.results[1].remaining_after == ["median"]
    xgb = next(c for c in result.candidates if c.name == "xgboost")
    assert xgb.coverage == pytest.approx(0.75)


def test_an_infeasible_plan_puts_the_candidate_out_at_the_first_criterion() -> None:
    proposals = proposals_for(dataset())
    damaged = [
        p.model_copy(update={"status": "rejected"})
        if p.candidate == "median" and p.scenario_id == "val-00"
        else p
        for p in proposals
    ]
    result = choose(damaged, by_candidate({"median": 10.0, "xgboost": 40.0, "current_plan": 60.0}))
    assert result.winner == "xgboost"
    assert result.results[0].remaining_after == ["xgboost"]
    assert [r.evaluated for r in result.results[2:]] == [False, False, False]


def test_a_missing_simulation_is_an_error() -> None:
    proposals = proposals_for(dataset())
    records = simulate(
        proposals, by_candidate({"median": 1.0, "xgboost": 1.0, "current_plan": 1.0})
    )
    with pytest.raises(SelectionError, match="falta simular"):
        decide(
            dataset(),
            proposals,
            records[1:],
            INFOS,
            protocol_id=PROTOCOL,
            selection_rule="r",
            rules_version="v",
            seeds=SEEDS,
        )


def test_an_uncounted_seed_is_left_out_of_the_pairs_and_reported() -> None:
    proposals = proposals_for(dataset())

    def delay(proposal: Proposal, seed: int) -> float | None:
        if proposal.candidate == "median" and proposal.scenario_id == "val-01" and seed == 2002:
            return None
        return {"median": 40.0, "xgboost": 37.0, "current_plan": 60.0}[proposal.candidate]

    result = choose(proposals, delay)
    pair = next(i for i in result.intervals if (i.first, i.second) == ("xgboost", "median"))
    assert (pair.pairs, pair.excluded_pairs) == (11, 1)
    median = next(c for c in result.candidates if c.name == "median")
    assert median.counted_seeds == 11
    assert median.mean_delay_s is None
    assert result.winner == "xgboost"


# --- D20 y D21 ----------------------------------------------------------------------------------


def test_the_interval_resamples_families_with_a_fixed_seed() -> None:
    differences = {("a", 1): -1.0, ("a", 2): -3.0, ("b", 1): 2.0, ("c", 1): -4.0}
    family = {"a": "A", "b": "B", "c": "C"}
    first = paired_interval("x", "y", differences, family, 0)
    assert first == paired_interval("x", "y", differences, family, 0)
    assert first.families == 3
    assert first.mean_difference_s == pytest.approx((-2.0 + 2.0 - 4.0) / 3)
    low, mean, high = first.low_s, first.mean_difference_s, first.high_s
    assert low is not None and mean is not None and high is not None
    assert -4.0 <= low <= mean <= high <= 2.0
    equal = paired_interval("x", "y", {("a", 1): 1.5, ("b", 1): 1.5}, family, 0)
    assert (equal.low_s, equal.high_s) == (1.5, 1.5)


def test_the_record_keeps_everything_and_repeats() -> None:
    proposals = proposals_for(dataset())
    delay = by_candidate({"median": 40.0, "xgboost": 37.0, "current_plan": 60.0})
    first, second = choose(proposals, delay), choose(proposals, delay)
    assert first == second
    assert first.selection_id.startswith("selection-")
    assert len(first.proposals) == 12
    assert len(first.seed_records) == 3 * 4 * 3
    assert first.criteria == ["feasibility", "coverage", "simulated_delay", "precision", "cost"]
    assert {(i.first, i.second) for i in first.intervals} == {
        ("xgboost", "median"),
        ("xgboost", "current_plan"),
        ("median", "current_plan"),
    }


def test_publish_and_read_the_selection(tmp_path: Path) -> None:
    proposals = proposals_for(dataset())
    result = choose(proposals, by_candidate({"median": 40.0, "xgboost": 37.0, "current_plan": 60}))
    stored = publish_selection(tmp_path / "datos", result, clock=lambda: NOW)
    again = read_selection(stored.folder)
    assert again.selection == result
    assert again.manifest.training_ids == {
        "median": "training-m",
        "xgboost": "training-x",
        "current_plan": None,
    }
    target = stored.folder / "seleccion.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(TrazabilidadError) as caught:
        read_selection(stored.folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


# --- QA15: la prueba no entra a la selección ----------------------------------------------------


@pytest.mark.parametrize("damage", ["cambiar", "romper", "borrar"])
def test_altering_a_test_label_does_not_change_the_selection(tmp_path: Path, damage: str) -> None:
    workspace = tmp_path / "datos"
    scenario_set = read_scenario_set(publish_set(workspace, 10).folder)
    published = publish_split(workspace, scenario_set, PROVISIONAL_POLICY, 7, clock=lambda: NOW)
    stored = read_split(published.folder)
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    labels_for_all(root, stored)
    grid = [
        XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")
    ]

    def selected() -> str:
        data = build_dataset(the_case(), scenario_set, stored, root, PROTOCOL)
        median = fit_median(data)
        xgb = train_xgboost(data, {}, grid=grid, clock=lambda: NOW).predictor()
        proposals = propose(
            data,
            prepare(the_case()),
            {"median": median.predict, "xgboost": xgb.predict},
            CURRENT,
        )
        records = simulate(proposals, lambda p, s: 30.0 + (p.final_s or {}).get("s1", 0) + s % 3)
        return decide(
            data,
            proposals,
            records,
            INFOS,
            protocol_id=PROTOCOL,
            selection_rule="r",
            rules_version="v",
            seeds=SEEDS,
        ).model_dump_json()

    before = selected()
    victim = ids_for(stored.split, "test", "final_evaluation")[0]
    label_file = root / f"etiqueta_{victim}_{PROTOCOL}" / "label.json"
    if damage == "cambiar":
        data = json.loads(label_file.read_text(encoding="utf-8"))
        data["plan"]["slot_durations_s"]["s1"] = 1_000_000.0
        label_file.write_text(json.dumps(data), encoding="utf-8")
    elif damage == "romper":
        label_file.write_bytes(b"no es json")
    else:
        label_file.unlink()
    assert selected() == before
