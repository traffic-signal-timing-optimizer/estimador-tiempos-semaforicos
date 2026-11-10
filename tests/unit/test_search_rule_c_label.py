"""La regla C en la identidad, la bitácora y la etiqueta de una búsqueda (sin SUMO).

La regla entra en la identidad de la búsqueda: una búsqueda con la regla C y otra con la estricta
nunca comparten bitácora ni identificadores. Datos sintéticos: red de demostración.
"""

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from search_tools import SUMO_VERSION, Search, rule_c_outcome, search_in
from semaforo.referencias import evaluation
from semaforo.referencias.errors import ReferenciasError
from semaforo.referencias.evaluation import (
    SearchOutcome,
    identity_digest,
    run_search,
    search_identity,
)
from semaforo.referencias.label import COVERAGE_FILE, TRACE_FILE, publish_label, read_label
from semaforo.referencias.selection import (
    RULE_C_POLICY,
    RULE_C_SELECTION_RULE,
    SELECTION_RULE,
    STRICT_POLICY,
    SeedOutcome,
)


def fake_binary() -> Path:
    return Path("sumo")


def fake_version(_binary: Path) -> str:
    return SUMO_VERSION


@pytest.fixture(autouse=True)
def without_sumo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Estas pruebas no corren SUMO: la versión se fija a mano."""
    monkeypatch.setattr(evaluation, "find_sumo", fake_binary)
    monkeypatch.setattr(evaluation, "sumo_version", fake_version)


def resumed(search: Search) -> SearchOutcome:
    """Retoma la bitácora sin correr nada: con la cancelación activada no se lanza ninguna
    corrida, y los resultados anotados son los que se leen.
    """
    stop = threading.Event()
    stop.set()
    return run_search(search.setup, search.candidates, search.journal, cancel=stop)


@pytest.fixture
def strict(tmp_path: Path) -> Search:
    root = tmp_path / "estricta"
    root.mkdir()
    return search_in(root, policy=STRICT_POLICY)


@pytest.fixture
def rule_c(tmp_path: Path) -> Search:
    root = tmp_path / "regla-c"
    root.mkdir()
    return search_in(root, policy=RULE_C_POLICY)


def write_journal(search: Search, identity: dict[str, Any], *records: dict[str, Any]) -> None:
    search.journal.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "header", "identity": identity}, *records]
    search.journal.write_bytes(
        b"".join(json.dumps(line).encode("utf-8") + bytes([10]) for line in lines)
    )


def seed_record(search: Search, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    data = SeedOutcome(101, None, "succeeded", 100.0, 5.0, 1.0, 1, 0, ("teleports",)).to_json()
    data.update(incident_class="isolated_incident", unfinished_share=0.0)
    data.update(changes)
    return {
        "type": "seed",
        "stage": "search",
        "candidate_id": search.candidates.candidates[0].candidate_id,
        "seed": 101,
        "inputs_dir": "x",
        "outcome": data,
    }


# La identidad


def test_the_rule_is_part_of_the_identity_of_the_search(strict: Search, rule_c: Search) -> None:
    old = search_identity(strict.setup, strict.candidates, SUMO_VERSION)
    new = search_identity(rule_c.setup, rule_c.candidates, SUMO_VERSION)
    assert old["selection_rule"] == SELECTION_RULE
    assert new["selection_rule"] == RULE_C_SELECTION_RULE
    assert identity_digest(old) != identity_digest(new)


def test_the_strict_identity_keeps_the_text_of_the_pilot(strict: Search) -> None:
    identity = search_identity(strict.setup, strict.candidates, SUMO_VERSION)
    assert str(identity["selection_rule"]).startswith("selection-1.0.0")


# La bitácora


def test_a_journal_of_the_strict_rule_is_not_the_one_of_the_rule_c(
    strict: Search, rule_c: Search
) -> None:
    write_journal(rule_c, search_identity(strict.setup, strict.candidates, SUMO_VERSION))
    with pytest.raises(ReferenciasError) as caught:
        run_search(rule_c.setup, rule_c.candidates, rule_c.journal)
    assert "otra búsqueda" in caught.value.message


def test_a_result_with_its_incident_class_is_read_back(rule_c: Search) -> None:
    identity = search_identity(rule_c.setup, rule_c.candidates, SUMO_VERSION)
    write_journal(rule_c, identity, seed_record(rule_c))
    (read,) = resumed(rule_c).search_scores[0].outcomes
    assert read.incident_class == "isolated_incident"
    assert read.unfinished_share == 0.0
    assert not read.delay_is_lower_bound
    assert read.counted


def test_a_result_with_a_lower_bound_delay_is_read_back(rule_c: Search) -> None:
    identity = search_identity(rule_c.setup, rule_c.candidates, SUMO_VERSION)
    record = seed_record(rule_c, delay_is_lower_bound=True, incident_class="collapse")
    write_journal(rule_c, identity, record)
    (read,) = resumed(rule_c).search_scores[0].outcomes
    assert read.delay_is_lower_bound
    assert read.incident_class == "collapse"


@pytest.mark.parametrize(
    "changes",
    [{"incident_class": "otra"}, {"unfinished_share": "mucho"}, {"delay_is_lower_bound": 1}],
)
def test_a_result_with_a_wrong_class_is_rejected(rule_c: Search, changes: dict[str, Any]) -> None:
    identity = search_identity(rule_c.setup, rule_c.candidates, SUMO_VERSION)
    write_journal(rule_c, identity, seed_record(rule_c, **changes))
    with pytest.raises(ReferenciasError) as caught:
        run_search(rule_c.setup, rule_c.candidates, rule_c.journal)
    assert caught.value.field == "journal"


# La etiqueta


def test_a_label_of_the_rule_c_records_the_rule_and_the_class_of_every_seed(
    tmp_path: Path, rule_c: Search
) -> None:
    outcome = rule_c_outcome(rule_c)
    assert outcome.selection is not None
    assert outcome.selection.status == "reference"
    folder = publish_label(tmp_path / "datos", rule_c.setup, outcome)
    assert read_label(folder).label.status == "reference"
    trace = json.loads((folder / TRACE_FILE).read_text(encoding="utf-8"))
    assert trace["selection"]["rule"] == RULE_C_SELECTION_RULE
    assert trace["identity"]["selection_rule"] == RULE_C_SELECTION_RULE
    classes = [s["incident_class"] for s in trace["search_scores"][0]["seeds"]]
    assert classes == ["clean", "isolated_incident"]
    final = trace["finalist_scores"][0]
    assert [s["incident_class"] for s in final["seeds"]] == ["clean", "collapse"]
    assert final["incident_classes"] == {"clean": 1, "collapse": 1}
    assert final["seeds"][1]["delay_is_lower_bound"] is True


def test_the_coverage_counts_the_seeds_of_every_class(tmp_path: Path, rule_c: Search) -> None:
    folder = publish_label(tmp_path / "datos", rule_c.setup, rule_c_outcome(rule_c))
    coverage = json.loads((folder / COVERAGE_FILE).read_text(encoding="utf-8"))
    assert coverage["search"]["seeds_by_class"] == {"clean": 1, "isolated_incident": 1}
    assert coverage["finalists"]["seeds_by_class"] == {"clean": 1, "collapse": 1}
    assert coverage["finalists"]["eligible"] == 1
    assert coverage["finalists"]["ineligible"] == {}
