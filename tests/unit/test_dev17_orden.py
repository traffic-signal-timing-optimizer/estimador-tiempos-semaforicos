"""El paquete del modelo y el orden de ajuste del caso (hallazgo I3 de DEV17).

La selección de DEV16 corrigió los planes con el orden de ajuste del caso. El paquete debe declarar
esas mismas reglas: se arma con el orden y solo se abre con el orden con que se armó.
"""

import json
from pathlib import Path

import pytest

from learning_tools import NOW, case_dataset
from scenario_tools import the_case
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle, read_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.caso.adjust_order_file import ADJUST_ORDER_FILE, read_case_order
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import prepare

BY = {"commit": "abc"}


def an_order(*, reverse: bool = True) -> AdjustOrder:
    case = the_case()
    slots = [slot.id for slot in case.slots if slot.kind == "variable"]
    return AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=slots[::-1] if reverse else slots,
        evidence=["prueba"],
    )


def training(tmp_path: Path) -> Path:
    trained = train_median(case_dataset(), {"commit": "abc"}, clock=lambda: NOW)
    return publish_training(tmp_path / "e", trained, clock=lambda: NOW).folder


def test_the_order_is_part_of_the_rules_version() -> None:
    assert prepare(the_case(), an_order()).rules_version != prepare(the_case()).rules_version


def test_a_bundle_records_the_rules_with_the_order(tmp_path: Path) -> None:
    order = an_order()
    bundle = build_bundle(the_case(), case_dataset(), training(tmp_path), order)
    assert bundle.manifest.rules_version == prepare(the_case(), order).rules_version
    folder = publish_bundle(tmp_path / "p", bundle, BY).folder
    assert read_bundle(folder, the_case(), order).bundle.manifest == bundle.manifest


@pytest.mark.parametrize("opened_with", ["none", "other"])
def test_a_bundle_with_the_order_is_not_opened_without_it(tmp_path: Path, opened_with: str) -> None:
    bundle = build_bundle(the_case(), case_dataset(), training(tmp_path), an_order())
    folder = publish_bundle(tmp_path / "p", bundle, BY).folder
    order = None if opened_with == "none" else an_order(reverse=False)
    with pytest.raises(DomainError) as caught:
        read_bundle(folder, the_case(), order)
    assert (caught.value.code, caught.value.field) == (
        ErrorCode.MODEL_INCOMPATIBLE,
        "rules_version",
    )


def test_a_bundle_without_the_order_is_not_opened_with_it(tmp_path: Path) -> None:
    """Es el caso de los paquetes de DEV17 F4: la consulta no los acepta."""
    bundle = build_bundle(the_case(), case_dataset(), training(tmp_path))
    folder = publish_bundle(tmp_path / "p", bundle, BY).folder
    with pytest.raises(DomainError) as caught:
        read_bundle(folder, the_case(), an_order())
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE


def test_the_case_order_is_read_next_to_the_case(tmp_path: Path) -> None:
    case_path = tmp_path / "case.json"
    assert read_case_order(case_path) is None
    order = an_order()
    (tmp_path / ADJUST_ORDER_FILE).write_text(json.dumps(order.model_dump(mode="json")), "utf-8")
    assert read_case_order(case_path) == order
