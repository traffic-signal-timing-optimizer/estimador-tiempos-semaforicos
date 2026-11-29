"""Paquete del modelo, parte 1: manifiesto del contrato y dominio de demanda (DEV17 F1; D1 de F0).

- El manifiesto tiene los mismos campos que ``schemas/model_manifest.schema.json``: la versión 1.1.0
  solo agrega el algoritmo ``xgboost_plan_choice``, que la exige (ADR13); un 1.0.0 sigue valiendo.
- El dominio se aprende **solo** de las filas de entrenamiento (QA15).
- Toda demanda dentro de los límites del caso recibe sus entradas; si queda fuera de lo aprendido,
  con un aviso que nombra las entradas (pedido del PO: aceptar cualquier demanda, también la baja).
- Se rechaza solo lo que no es una demanda válida (``INPUT_SCHEMA``), lo que sale de los límites
  del caso (``OUT_OF_DOMAIN``) y un dominio de otro caso (``MODEL_INCOMPATIBLE``).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from scenario_tools import the_case
from semaforo.aprendizaje.bundle import (
    ModelDomain,
    ModelManifest,
    build_domain,
    check_compatible,
    check_demand,
)
from semaforo.aprendizaje.dataset import Dataset
from semaforo.aprendizaje.features import demand_inputs, input_order, output_order
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import DemandRow
from semaforo.simulacion.environment import process_environment

ROOT = Path(__file__).resolve().parents[2]
CASE = the_case()


def demand(north: float, east: float, bus: float = 0.1) -> list[DemandRow]:
    composition = {"car": 1.0 - bus, "bus": bus}
    return [
        DemandRow(movement_id="N_S", flow_vph=north, composition=composition if north else None),
        DemandRow(movement_id="E_W", flow_vph=east, composition=composition if east else None),
    ]


def dataset(
    train: list[tuple[float, float]], validation: list[tuple[float, float]] | None = None
) -> Dataset:
    def row(index: int, flows: tuple[float, float], assignment: str) -> dict[str, Any]:
        return {
            "scenario_id": f"{assignment}-{index}",
            "group_id": f"G-{assignment}-{index}",
            "label_id": f"label-{assignment}-{index}",
            "assignment": assignment,
            "features": demand_inputs(CASE, demand(*flows)),
            "targets": [30.0, 30.0],
        }

    rows = [row(i, flows, "train") for i, flows in enumerate(train)]
    rows += [row(i, flows, "validation") for i, flows in enumerate(validation or [])]
    return Dataset.model_validate(
        {
            "dataset_id": "dataset-prueba",
            "case_id": CASE.case_id,
            "case_version": CASE.case_version,
            "split_id": "split-prueba",
            "scenario_set_content_id": "set-prueba",
            "protocol_id": "PROTOCOLO",
            "input_order": input_order(CASE),
            "vector_inputs": 6,
            "summary_inputs": 2,
            "output_order": output_order(CASE),
            "fixed_s": 8.0,
            "rows": rows,
            "excluded": [],
        }
    )


TRAIN = [(400.0, 600.0), (500.0, 700.0), (600.0, 800.0)]


# --- manifiesto del contrato -------------------------------------------------------------------


def test_the_manifest_has_the_fields_of_the_contract() -> None:
    schema = json.loads((ROOT / "schemas/model_manifest.schema.json").read_text(encoding="utf-8"))
    fields = ModelManifest.model_fields
    assert set(fields) == set(schema["properties"])
    required = {name for name, field in fields.items() if field.is_required()}
    assert required == set(schema["required"])
    assert schema["title"] == "Contrato model_manifest v1.1"
    assert schema["properties"]["schema_version"]["enum"] == ["1.0.0", "1.1.0"]
    assert schema["properties"]["schema_version"]["default"] == "1.0.0"
    assert schema["properties"]["algorithm"]["enum"] == [
        "median",
        "xgboost_per_output",
        "xgboost_plan_choice",
    ]


def test_the_fixture_of_the_contract_is_a_valid_manifest() -> None:
    data = json.loads((ROOT / "tests/fixtures/model_manifest.json").read_text(encoding="utf-8"))
    assert ModelManifest.model_validate(data).status == "draft"


def test_the_plan_classifier_needs_the_contract_1_1_0() -> None:
    """ADR13: el clasificador de planes solo existe en la 1.1.0; la 1.0.0 sigue valiendo."""
    data = json.loads((ROOT / "tests/fixtures/model_manifest.json").read_text(encoding="utf-8"))
    chooser = {**data, "algorithm": "xgboost_plan_choice"}
    with pytest.raises(ValidationError, match=r"1\.1\.0"):
        ModelManifest.model_validate({**chooser, "schema_version": "1.0.0"})
    assert ModelManifest.model_validate({**chooser, "schema_version": "1.1.0"}).algorithm == (
        "xgboost_plan_choice"
    )
    assert ModelManifest.model_validate({**data, "schema_version": "1.1.0"}).status == "draft"
    with pytest.raises(ValidationError):
        ModelManifest.model_validate({**data, "schema_version": "1.2.0"})


@pytest.mark.parametrize(
    "change",
    [
        {"status": "frozen"},  # congelado sin archivos
        {"feature_order": ["a", "a"]},
        {"algorithm": "xgboost"},  # el contrato dice xgboost_per_output
        {"training_partitions": ["test"]},
        {"extra": 1},
    ],
    ids=["congelado-vacio", "entrada-repetida", "algoritmo", "prueba", "campo-de-mas"],
)
def test_an_invalid_manifest_is_rejected(change: dict[str, Any]) -> None:
    data = json.loads((ROOT / "tests/fixtures/model_manifest.json").read_text(encoding="utf-8"))
    with pytest.raises(ValidationError):
        ModelManifest.model_validate({**data, **change})


# --- dominio aprendido --------------------------------------------------------------------------


def test_the_domain_uses_only_the_training_rows() -> None:
    domain = build_domain(CASE, dataset(TRAIN, validation=[(50.0, 1100.0)]))
    learned = {item.name: (item.min, item.max) for item in domain.learned}
    assert learned["N_S.flow_vph"] == (400.0, 600.0)
    assert learned["E_W.flow_vph"] == (600.0, 800.0)
    assert domain.learned_rows == 3
    assert [item.name for item in domain.learned] == input_order(CASE)
    assert [(lim.movement_id, lim.max_vph) for lim in domain.case_limits] == [
        ("N_S", 1200.0),
        ("E_W", 1200.0),
    ]


def test_the_validation_rows_do_not_change_the_domain() -> None:
    alone = build_domain(CASE, dataset(TRAIN))
    with_validation = build_domain(CASE, dataset(TRAIN, validation=[(0.0, 1200.0)]))
    assert alone.learned == with_validation.learned


def test_a_dataset_of_another_case_is_incompatible() -> None:
    data = dataset(TRAIN).model_copy(update={"case_version": "9.9.9"})
    with pytest.raises(DomainError) as caught:
        build_domain(CASE, data)
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE


def test_a_dataset_without_training_rows_is_rejected() -> None:
    with pytest.raises(DomainError) as caught:
        build_domain(CASE, dataset([], validation=[(400.0, 600.0)]))
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_the_domain_round_trips_as_json() -> None:
    domain = build_domain(CASE, dataset(TRAIN))
    assert ModelDomain.model_validate_json(domain.model_dump_json()) == domain


# --- demandas (D1) -----------------------------------------------------------------------------


def test_a_known_demand_has_no_warning() -> None:
    checked = check_demand(CASE, build_domain(CASE, dataset(TRAIN)), demand(500.0, 700.0))
    assert checked.learned
    assert checked.warning() is None
    assert checked.inputs == demand_inputs(CASE, demand(500.0, 700.0))


@pytest.mark.parametrize(
    ("north", "east"), [(0.0, 0.0), (20.0, 30.0), (1200.0, 1200.0)], ids=["cero", "baja", "tope"]
)
def test_any_demand_within_the_case_gets_inputs_with_a_warning(north: float, east: float) -> None:
    checked = check_demand(CASE, build_domain(CASE, dataset(TRAIN)), demand(north, east))
    assert not checked.learned
    assert len(checked.inputs) == len(input_order(CASE))
    names = {item.name for item in checked.outside}
    assert {"N_S.flow_vph", "E_W.flow_vph"} <= names
    warning = checked.warning()
    assert warning is not None
    assert "N_S.flow_vph" in warning


def test_a_new_composition_is_only_a_warning() -> None:
    checked = check_demand(CASE, build_domain(CASE, dataset(TRAIN)), demand(500.0, 700.0, 0.3))
    assert {item.name for item in checked.outside} == {
        "N_S.share.car",
        "N_S.share.bus",
        "E_W.share.car",
        "E_W.share.bus",
    }


def test_a_flow_above_the_case_limit_is_out_of_domain() -> None:
    with pytest.raises(DomainError) as caught:
        check_demand(CASE, build_domain(CASE, dataset(TRAIN)), demand(1300.0, 700.0))
    assert caught.value.code == ErrorCode.OUT_OF_DOMAIN
    assert caught.value.field == "demand.N_S.flow_vph"


def test_a_negative_flow_is_not_a_demand() -> None:
    with pytest.raises(ValidationError):
        DemandRow(movement_id="N_S", flow_vph=-1.0, composition=None)


@pytest.mark.parametrize(
    "rows",
    [
        [DemandRow(movement_id="N_S", flow_vph=100.0, composition={"car": 1.0})],
        [
            *demand(100.0, 100.0),
            DemandRow(movement_id="X", flow_vph=1.0, composition={"car": 1.0}),
        ],
        [
            DemandRow(movement_id="N_S", flow_vph=100.0, composition={"car": 0.5}),
            DemandRow(movement_id="E_W", flow_vph=100.0, composition={"car": 1.0}),
        ],
    ],
    ids=["falta", "no-existe", "no-suma-1"],
)
def test_an_invalid_demand_is_rejected(rows: list[DemandRow]) -> None:
    with pytest.raises(DomainError) as caught:
        check_demand(CASE, build_domain(CASE, dataset(TRAIN)), rows)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


@pytest.mark.parametrize(
    "change",
    [
        {"case_version": "9.9.9"},
        {"case_limits": "cambiados"},
        {"learned": "reordenadas"},
    ],
    ids=["version", "limites", "orden"],
)
def test_a_domain_of_another_case_is_incompatible(change: dict[str, Any]) -> None:
    domain = build_domain(CASE, dataset(TRAIN))
    if change.get("case_limits"):
        limits = [lim.model_copy(update={"max_vph": 9000.0}) for lim in domain.case_limits]
        change = {"case_limits": limits}
    if change.get("learned"):
        change = {"learned": list(reversed(domain.learned))}
    other = domain.model_copy(update=change)
    with pytest.raises(DomainError) as caught:
        check_compatible(other, CASE)
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE
    with pytest.raises(DomainError):
        check_demand(CASE, other, demand(500.0, 700.0))


# --- entorno (P3 de DEV16) -----------------------------------------------------------------------


def test_the_process_environment_records_python_and_the_system() -> None:
    environment = process_environment(environ={})
    assert environment["python"].count(".") == 2
    assert environment["os"]
    assert environment["location"] == "local"
