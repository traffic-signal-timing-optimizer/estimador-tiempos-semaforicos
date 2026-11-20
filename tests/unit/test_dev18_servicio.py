"""La consulta local (DEV18 F2; HU10, HU11 y QA22), con datos sintéticos y sin SUMO.

- La respuesta tiene la estructura del contrato publicado ``response`` v1.0.0.
- Una solicitud válida recibe un plan admisible con su propuesta original, reglas y tiempos.
- QA22: lo mismo dos veces da lo mismo; todo plan aceptado o corregido cumple las reglas; las
  propuestas fuera de límites se corrigen; NaN es una falla; lo irreparable se rechaza y cuenta
  en la cobertura.
- La solicitud inválida, la de otro caso y la demanda fuera de los límites del caso se rechazan
  con su estado; la demanda que el modelo no vio recibe propuesta con su aviso (D1).
- Mantener el plan actual (D2): 5 s por tramo y 10 s de ciclo.
"""

import json
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from learning_tools import NOW, case_dataset, demand_of
from scenario_tools import the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import StoredBundle, build_bundle, publish_bundle, read_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import (
    Correction,
    PreparedCase,
    check_plan,
    prepare,
    summarize,
)
from semaforo.estimacion.response import PlanResponse
from semaforo.estimacion.service import (
    KEEP_CURRENT_PLAN,
    LEARNED_WARNING,
    PLAN_INFEASIBLE,
    PREDICTION_FAILED,
    STAGES,
    Estimate,
    KeepRule,
    estimate,
)

ROOT = Path(__file__).resolve().parents[2]
GRID = [XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")]
BY = {"commit": "abc"}


def an_order(case: Case) -> AdjustOrder:
    slots = [slot.id for slot in case.slots if slot.kind == "variable"]
    return AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=slots[::-1],
        evidence=["prueba"],
    )


def opened(workspace: Path, case: Case, name: str) -> StoredBundle:
    data = case_dataset()
    if name == "median":
        trained = train_median(data, BY, clock=lambda: NOW)
        folder = publish_training(workspace / "e", trained, clock=lambda: NOW).folder
    else:
        boosted = train_xgboost(data, BY, grid=GRID, clock=lambda: NOW)
        folder = publish_xgboost(workspace / "e", boosted, clock=lambda: NOW).folder
    order = an_order(case)
    bundle = build_bundle(case, data, folder, order)
    published = publish_bundle(workspace / "p", bundle, BY)
    return read_bundle(published.folder, case, order)


@pytest.fixture(scope="module")
def bundles(tmp_path_factory: pytest.TempPathFactory) -> dict[str, StoredBundle]:
    return {
        name: opened(tmp_path_factory.mktemp(name), the_case(), name)
        for name in ("median", "xgboost")
    }


@pytest.fixture(scope="module")
def ready() -> PreparedCase:
    return prepare(the_case(), an_order(the_case()))


def request(north: float = 400.0, east: float = 775.0, **change: object) -> dict[str, Any]:
    data = json.loads((ROOT / "tests/fixtures/request.json").read_text(encoding="utf-8"))
    data["demand"] = [row.model_dump(mode="json") for row in demand_of(north, east)]
    return {**data, **change}


@dataclass(frozen=True)
class Fixed:
    """Un modelo falso que propone siempre lo mismo (o falla)."""

    values: Sequence[float] | None

    def predict(self, features: Sequence[float]) -> list[float]:
        del features
        if self.values is None:
            raise ValueError("falla de prueba")
        return list(self.values)


def faking(bundle: StoredBundle, values: Sequence[float] | None) -> StoredBundle:
    return replace(bundle, predictor=Fixed(values))


def codes(result: Estimate) -> list[str]:
    return [error.code for error in result.response.errors]


def ticking() -> Iterator[float]:
    value = 0.0
    while True:
        yield value
        value += 0.25


# --- contrato ------------------------------------------------------------------------------------


def test_the_response_model_is_the_published_contract() -> None:
    from test_case_contract import without_documentation  # noqa: PLC0415  (herramienta de prueba)

    published = json.loads((ROOT / "schemas/response.schema.json").read_text(encoding="utf-8"))
    assert without_documentation(PlanResponse.model_json_schema()) == without_documentation(
        published
    )


def test_the_published_example_is_a_valid_response() -> None:
    data = json.loads((ROOT / "tests/fixtures/response.json").read_text(encoding="utf-8"))
    assert PlanResponse.model_validate(data).status == "accepted"


# --- consulta válida -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["median", "xgboost"])
def test_a_valid_request_gets_an_admissible_plan(
    bundles: dict[str, StoredBundle], ready: PreparedCase, name: str
) -> None:
    result = estimate(request(), bundles[name], ready)
    response = result.response
    assert response.status in ("accepted", "corrected")
    assert response.model_id == bundles[name].bundle.manifest.model_id
    assert response.rules_version == ready.rules_version
    assert response.request_id == "REQ_DEMO_001"
    assert response.plan is not None
    durations = response.plan.slot_durations_s
    assert list(durations) == [slot.id for slot in the_case().slots]
    assert check_plan(ready, durations).feasible
    assert response.plan.cycle_s == pytest.approx(math.fsum(durations.values()))
    assert set(response.plan.greens_s) == {"NS", "EW"}
    assert set(response.original_variable_durations_s or {}) == {"s1", "s4"}
    assert LEARNED_WARNING not in codes(result)
    PlanResponse.model_validate(response.model_dump(mode="json"))


def test_each_stage_has_its_time(bundles: dict[str, StoredBundle], ready: PreparedCase) -> None:
    times = ticking()
    result = estimate(request(), bundles["median"], ready, clock=lambda: next(times))
    assert result.response.duration_ms == {
        "request": 250.0,
        "domain": 250.0,
        "predict": 250.0,
        "correct": 250.0,
        "compare": 250.0,
        "total": 1250.0,
    }
    assert tuple(result.response.duration_ms)[:-1] == STAGES


# --- QA22 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["median", "xgboost"])
def test_the_same_request_twice_gives_the_same_response(
    bundles: dict[str, StoredBundle], ready: PreparedCase, name: str
) -> None:
    first = estimate(request(), bundles[name], ready).response.model_dump()
    second = estimate(request(), bundles[name], ready).response.model_dump()
    del first["duration_ms"], second["duration_ms"]
    assert first == second


def test_correcting_the_final_plan_again_changes_nothing(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    first = estimate(request(), faking(bundles["median"], [77.7, 3.2]), ready)
    assert first.response.status == "corrected"
    assert first.response.plan is not None
    final = first.response.plan.slot_durations_s
    again = estimate(request(), faking(bundles["median"], [final["s1"], final["s4"]]), ready)
    assert again.response.status == "accepted"
    assert again.response.plan == first.response.plan


@pytest.mark.parametrize(
    "values", [[1e308, 1e308], [-50.0, 0.0], [10.4, 49.6], [0.0, 0.0], [500.0, 2.0]]
)
def test_proposals_outside_the_limits_are_corrected(
    bundles: dict[str, StoredBundle], ready: PreparedCase, values: list[float]
) -> None:
    result = estimate(request(), faking(bundles["median"], values), ready)
    assert result.response.status == "corrected"
    assert result.response.plan is not None
    assert check_plan(ready, result.response.plan.slot_durations_s).feasible
    assert result.response.original_variable_durations_s == {"s1": values[0], "s4": values[1]}


@pytest.mark.parametrize("values", [[float("nan"), 20.0], [20.0, float("inf")], None])
def test_a_model_that_fails_or_proposes_nan_is_a_failure(
    bundles: dict[str, StoredBundle], ready: PreparedCase, values: list[float] | None
) -> None:
    result = estimate(request(), faking(bundles["median"], values), ready)
    assert result.response.status == "failed"
    assert codes(result) == [PREDICTION_FAILED]
    assert result.response.plan is None
    PlanResponse.model_validate(result.response.model_dump(mode="json"))


def strict_case() -> Case:
    """El caso de ejemplo con el grupo NS más estricto que su tramo: hay propuestas irreparables."""
    case = the_case()
    groups = [
        group.model_copy(update={"min_s": 45.0}) if group.id == "NS" else group
        for group in case.green_groups
    ]
    return case.model_copy(update={"green_groups": groups})


def test_an_irreparable_proposal_is_rejected_with_its_rule(tmp_path: Path) -> None:
    case = strict_case()
    strict = prepare(case, an_order(case))
    bundle = faking(opened(tmp_path, case, "median"), [20.0, 20.0])
    result = estimate(request(), bundle, strict)
    assert result.response.status == "rejected"
    assert result.response.plan is None
    assert result.response.original_variable_durations_s == {"s1": 20.0, "s4": 20.0}
    (error,) = result.response.errors
    assert (error.code, error.field) == (PLAN_INFEASIBLE, "PLAN-05")


def test_every_admissible_plan_meets_the_rules_and_rejections_count(tmp_path: Path) -> None:
    case = strict_case()
    strict = prepare(case, an_order(case))
    base = opened(tmp_path, case, "median")
    corrections: list[Correction] = []
    for s1 in (-10.0, 0.0, 20.0, 44.5, 45.0, 47.3, 60.0, 1e9):
        for s4 in (-1.0, 9.6, 30.0, 51.0):
            result = estimate(request(), faking(base, [s1, s4]), strict)
            assert result.correction is not None
            corrections.append(result.correction)
            if result.response.plan is not None:
                assert check_plan(strict, result.response.plan.slot_durations_s).feasible
    coverage = summarize(corrections)
    assert coverage.rejected > 0
    assert coverage.admissible > 0
    assert coverage.evaluated == len(corrections) == coverage.total
    assert coverage.rejected_by_rule == {"PLAN-05": coverage.rejected}


# --- solicitud y dominio -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "request_id", "field"),
    [
        ({**request(), "origin": "otro"}, "REQ_DEMO_001", "origin"),
        ({k: v for k, v in request().items() if k != "demand"}, "REQ_DEMO_001", "demand"),
        ({**request(), "extra": 1}, "REQ_DEMO_001", "extra"),
        ("no es un objeto", "sin_identificador", None),
        ({**request(), "request_id": 7}, "sin_identificador", "request_id"),
    ],
    ids=["origen", "sin_demanda", "campo_de_mas", "texto", "identificador"],
)
def test_a_request_outside_its_contract_is_invalid_input(
    bundles: dict[str, StoredBundle],
    ready: PreparedCase,
    data: object,
    request_id: str,
    field: str | None,
) -> None:
    result = estimate(data, bundles["median"], ready)
    response = result.response
    assert response.status == "invalid_input"
    assert response.request_id == request_id
    assert response.plan is None
    assert response.original_variable_durations_s is None
    assert {error.code for error in response.errors} == {"INPUT_SCHEMA"}
    assert field is None or response.errors[0].field == field
    assert set(response.duration_ms) == {"request", "total"}


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"case_id": "OTRO_CASO"}, "case_id"),
        ({"case_version": "9.9.9"}, "case_id"),
        ({"observation_start": "2026-10-18T08:00:00"}, "observation_start"),
        ({"observation_end": "mañana"}, "observation_end"),
        ({"observation_end": "2026-10-18T07:00:00-05:00"}, "observation_end"),
    ],
    ids=["caso", "version", "sin_zona", "no_es_fecha", "termina_antes"],
)
def test_a_request_that_does_not_fit_the_case_is_invalid_input(
    bundles: dict[str, StoredBundle], ready: PreparedCase, change: dict[str, str], field: str
) -> None:
    result = estimate(request(400.0, 775.0, **change), bundles["median"], ready)
    assert result.response.status == "invalid_input"
    assert [error.field for error in result.response.errors] == [field]
    assert result.request is not None


def test_a_demand_without_a_movement_is_invalid_input(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    data = request()
    data["demand"] = data["demand"][:1]
    result = estimate(data, bundles["median"], ready)
    assert result.response.status == "invalid_input"
    assert codes(result) == ["INPUT_SCHEMA"]


def test_a_flow_above_the_case_limits_is_out_of_domain(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    result = estimate(request(north=1300.0), bundles["median"], ready)
    assert result.response.status == "out_of_domain"
    assert codes(result) == ["OUT_OF_DOMAIN"]
    assert result.response.errors[0].field == "demand.N_S.flow_vph"


@pytest.mark.parametrize("name", ["median", "xgboost"])
def test_a_low_demand_gets_a_proposal_with_a_warning(
    bundles: dict[str, StoredBundle], ready: PreparedCase, name: str
) -> None:
    result = estimate(request(north=20.0, east=10.0), bundles[name], ready)
    assert result.response.status in ("accepted", "corrected")
    assert result.response.plan is not None
    assert codes(result) == [LEARNED_WARNING]
    assert result.demand is not None
    assert not result.demand.learned


# --- mantener el plan actual (D2) ----------------------------------------------------------------


def current_from(result: Estimate, **change: float) -> dict[str, float]:
    assert result.response.plan is not None
    return {**result.response.plan.slot_durations_s, **change}


def test_a_plan_close_to_the_current_one_recommends_keeping_it(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    first = estimate(request(), bundles["median"], ready)
    plan = current_from(first)
    current = {**plan, "s1": plan["s1"] - 5.0, "s4": plan["s4"] + 5.0}
    result = estimate(request(), bundles["median"], ready, current_plan=current)
    assert result.keep_current is True
    assert codes(result) == [KEEP_CURRENT_PLAN]
    assert result.response.plan == first.response.plan


def test_a_plan_far_from_the_current_one_does_not(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    first = estimate(request(), bundles["median"], ready)
    plan = current_from(first)
    current = {**plan, "s1": plan["s1"] - 6.0}
    result = estimate(request(), bundles["median"], ready, current_plan=current)
    assert result.keep_current is False
    assert codes(result) == []


def test_the_cycle_limit_also_counts(bundles: dict[str, StoredBundle], ready: PreparedCase) -> None:
    first = estimate(request(), bundles["median"], ready)
    plan = current_from(first)
    current = {**plan, "s1": plan["s1"] - 4.0, "s4": plan["s4"] - 4.0}
    rule = KeepRule(max_slot_change_s=5.0, max_cycle_change_s=7.0)
    result = estimate(request(), bundles["median"], ready, current_plan=current, keep_rule=rule)
    assert result.keep_current is False


def test_without_a_current_plan_nothing_is_compared(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    assert estimate(request(), bundles["median"], ready).keep_current is None


@pytest.mark.parametrize("value", [-1.0, float("nan"), float("inf")])
def test_the_keep_rule_needs_finite_non_negative_limits(value: float) -> None:
    with pytest.raises(DomainError):
        KeepRule(max_slot_change_s=value)


# --- lo que no es de la solicitud -----------------------------------------------------------------


def test_a_bundle_of_other_rules_is_incompatible(bundles: dict[str, StoredBundle]) -> None:
    with pytest.raises(DomainError) as caught:
        estimate(request(), bundles["median"], prepare(the_case()))
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE


def test_a_current_plan_without_the_case_slots_is_refused(
    bundles: dict[str, StoredBundle], ready: PreparedCase
) -> None:
    with pytest.raises(DomainError) as caught:
        estimate(request(), bundles["median"], ready, current_plan={"s1": 30.0})
    assert (caught.value.code, caught.value.field) == (ErrorCode.INPUT_SCHEMA, "current_plan")
