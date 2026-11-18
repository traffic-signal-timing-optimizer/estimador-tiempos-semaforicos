"""La regla C con hasta 3 colapsos en los finalistas (``selection-1.2.0``; DEV16 F1; sin SUMO).

El PO la aprobó el 2026-11-17 solo para el conjunto de desarrollo de DEV16: clasifica cada semilla
igual que la regla C y solo cambia cuántos colapsos tolera un finalista. Un protocolo del
experimento principal no puede declararla.
"""

import json
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest

from semaforo.dominio.protocol import parse_protocol
from semaforo.evaluacion.cohort import (
    ALTERNATIVE_CENSORING_RULES,
    DEVELOPMENT_ONLY_RULES,
    require_supported,
)
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.referencias.selection import (
    DEV16_DEVELOPMENT_POLICY,
    DEV16_DEVELOPMENT_SELECTION_RULE,
    RULE_C_POLICY,
    RULE_C_SELECTION_RULE,
    policy_for_rule,
)

DRAFT = Path(__file__).resolve().parents[2] / "docs" / "protocolo" / "borrador-dev16-regla-c.json"
DEVELOPMENT = {
    "censoring_policy": "approved_alternative",
    "alternate_censoring_rule": "selection-1.2.0",
}


def draft(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return {**json.loads(DRAFT.read_text(encoding="utf-8")), **changes}


def test_it_only_changes_the_collapses_tolerated_by_a_finalist() -> None:
    differing = {
        field.name
        for field in fields(RULE_C_POLICY)
        if getattr(RULE_C_POLICY, field.name) != getattr(DEV16_DEVELOPMENT_POLICY, field.name)
    }
    assert differing == {"rule_id", "rule", "max_collapsed_finalists"}
    assert DEV16_DEVELOPMENT_POLICY.max_collapsed("finalists") == 3
    assert DEV16_DEVELOPMENT_POLICY.max_collapsed("search") == 0


def test_its_text_names_its_version_and_its_tolerance() -> None:
    assert DEV16_DEVELOPMENT_SELECTION_RULE.startswith("selection-1.2.0")
    assert "ni de 3 al reevaluar" in DEV16_DEVELOPMENT_SELECTION_RULE
    assert DEV16_DEVELOPMENT_SELECTION_RULE != RULE_C_SELECTION_RULE
    assert policy_for_rule(DEV16_DEVELOPMENT_SELECTION_RULE) is DEV16_DEVELOPMENT_POLICY


def test_the_measurement_accepts_it_in_a_development_protocol() -> None:
    assert DEV16_DEVELOPMENT_POLICY.rule_id in ALTERNATIVE_CENSORING_RULES
    assert DEV16_DEVELOPMENT_POLICY.rule_id in DEVELOPMENT_ONLY_RULES
    require_supported(parse_protocol(draft(**DEVELOPMENT)))


def test_the_main_experiment_cannot_declare_it() -> None:
    with pytest.raises(EvaluacionError, match="solo para desarrollo") as caught:
        require_supported(parse_protocol(draft(purpose="main_experiment", **DEVELOPMENT)))
    assert caught.value.field == "alternate_censoring_rule"


def test_the_rule_c_is_still_accepted_in_the_main_experiment() -> None:
    require_supported(parse_protocol(draft(purpose="main_experiment")))
