"""El protocolo declara la regla C como censura alternativa aprobada (DEC06; sin SUMO).

La medición acepta un protocolo que nombre una regla de selección programada; un protocolo del
experimento principal debe declarar la misma regla que usa la búsqueda. El borrador versionado en
``docs/protocolo`` es válido y lo acepta la medición.
"""

import json
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from search_tools import SUMO_VERSION, protocol, search_in
from semaforo.dominio.protocol import ProtocolInvalidError, parse_protocol
from semaforo.evaluacion.cohort import ALTERNATIVE_CENSORING_RULES, require_supported
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.referencias import evaluation
from semaforo.referencias.errors import ReferenciasError
from semaforo.referencias.evaluation import SearchOutcome, run_search
from semaforo.referencias.selection import RULE_C_POLICY, STRICT_POLICY, IncidentPolicy

DRAFT = Path(__file__).resolve().parents[2] / "docs" / "protocolo" / "borrador-dev16-regla-c.json"
RULE_C = {"censoring_policy": "approved_alternative", "alternate_censoring_rule": "selection-1.1.0"}


def draft() -> dict[str, Any]:
    return json.loads(DRAFT.read_text(encoding="utf-8"))


def fake_binary() -> Path:
    return Path("sumo")


def fake_version(_binary: Path) -> str:
    return SUMO_VERSION


@pytest.fixture(autouse=True)
def without_sumo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evaluation, "find_sumo", fake_binary)
    monkeypatch.setattr(evaluation, "sumo_version", fake_version)


def started(tmp_path: Path, policy: IncidentPolicy, **changes: Any) -> SearchOutcome:  # noqa: ANN401
    """Arma la búsqueda y la retoma con la cancelación activada: no corre SUMO, pero sí revisa
    que el protocolo y la regla sean coherentes.
    """
    root = tmp_path / "busqueda"
    root.mkdir()
    search = search_in(root, policy=policy)
    setup = replace(search.setup, protocol=protocol(**changes))
    stop = threading.Event()
    stop.set()
    return run_search(setup, search.candidates, search.journal, cancel=stop)


# La medición


def test_the_identifiers_of_the_programmed_rules_are_the_ones_of_the_policies() -> None:
    assert RULE_C_POLICY.rule_id in ALTERNATIVE_CENSORING_RULES
    assert STRICT_POLICY.rule_id not in ALTERNATIVE_CENSORING_RULES


def test_the_measurement_accepts_a_protocol_that_declares_the_rule_c() -> None:
    require_supported(parse_protocol({**draft()}))


@pytest.mark.parametrize("rule", ["penalizar", "selection-1.0.0", "selection-9.9.9"])
def test_the_measurement_rejects_a_rule_that_is_not_programmed(rule: str) -> None:
    data = {**draft(), "alternate_censoring_rule": rule}
    with pytest.raises(EvaluacionError) as caught:
        require_supported(parse_protocol(data))
    assert caught.value.field == "alternate_censoring_rule"


# El borrador


def test_the_draft_is_a_valid_protocol_that_is_not_frozen() -> None:
    data = draft()
    protocol_ = parse_protocol(data)
    assert protocol_.status == "draft"
    assert protocol_.purpose == "synthetic_fixture"
    assert protocol_.censoring_policy == "approved_alternative"
    assert protocol_.alternate_censoring_rule == RULE_C_POLICY.rule_id
    assert protocol_.approval_reference is not None
    assert "DEC06" in protocol_.approval_reference


def test_the_draft_keeps_the_final_seeds_untouched_and_apart() -> None:
    seeds = parse_protocol(draft()).seeds
    assert seeds.final == list(range(3001, 3014))
    assert not set(seeds.final) & {*seeds.search, *seeds.finalists}


def test_the_draft_leaves_the_criteria_of_the_main_experiment_open() -> None:
    data = draft()
    assert data["acceptance_margin_s"] is None
    assert data["count_error_tolerance"] is None
    assert data["simulation_fit_tolerance"] is None
    with pytest.raises(ProtocolInvalidError, match="sin resolver"):
        parse_protocol({**data, "status": "frozen", "purpose": "main_experiment"})


# La coherencia entre el protocolo principal y la regla de la búsqueda


def test_a_main_protocol_that_declares_the_rule_of_the_search_is_accepted(tmp_path: Path) -> None:
    outcome = started(tmp_path, RULE_C_POLICY, purpose="main_experiment", **RULE_C)
    assert outcome.interrupted


def test_a_main_protocol_with_the_strict_censoring_is_rejected_with_the_rule_c(
    tmp_path: Path,
) -> None:
    with pytest.raises(ReferenciasError, match="no declara la regla"):
        started(tmp_path, RULE_C_POLICY, purpose="main_experiment")


def test_a_main_protocol_that_declares_the_rule_c_is_rejected_with_the_strict_rule(
    tmp_path: Path,
) -> None:
    with pytest.raises(ReferenciasError, match="no declara la regla"):
        started(tmp_path, STRICT_POLICY, purpose="main_experiment", **RULE_C)


def test_a_main_protocol_with_the_strict_censoring_is_accepted_with_the_strict_rule(
    tmp_path: Path,
) -> None:
    assert started(tmp_path, STRICT_POLICY, purpose="main_experiment").interrupted


def test_a_synthetic_protocol_is_not_forced_to_agree(tmp_path: Path) -> None:
    """El piloto reclasificado usa un protocolo con la censura estricta y la regla C."""
    assert started(tmp_path, RULE_C_POLICY).interrupted
