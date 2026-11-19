"""QA19 para la mediana y el conjunto de desarrollo (DEV16 F2; D11 a D13 y D22 de F0; sin SUMO).

QA19: «etiquetas sintéticas conocidas → medianas esperadas; registro completo; no obliga a que
gane XGBoost». Aquí se cubre la parte de la mediana: el conjunto solo trae entrenamiento y
validación, la mediana se ajusta solo con entrenamiento y da los valores esperados, el modelo se
repite byte a byte y el registro trae todo lo que pide la base. La selección (F4) es la que no
obliga a que gane XGBoost.

Las etiquetas son sintéticas: no salen de ninguna búsqueda en SUMO.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from learning_tools import NOW, PROTOCOL, labels_for_all, write_label
from scenario_tools import publish_set, the_case
from semaforo.aprendizaje.dataset import (
    Dataset,
    build_dataset,
    publish_dataset,
    read_dataset,
)
from semaforo.aprendizaje.features import (
    FeatureError,
    demand_inputs,
    input_order,
    output_order,
    served_movements,
)
from semaforo.aprendizaje.split_access import ids_for
from semaforo.aprendizaje.split_store import StoredSplit, publish_split, read_split
from semaforo.aprendizaje.splits import PROVISIONAL_POLICY
from semaforo.aprendizaje.train import (
    OutputError,
    fit_median,
    publish_training,
    read_training,
    train_median,
)
from semaforo.datos.scenario_set import ScenarioSet, read_scenario_set
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import DemandRow
from semaforo.trazabilidad.store import TrazabilidadError

ENVIRONMENT = {"commit": "abc", "python": "3.12"}


# --- ayudas -------------------------------------------------------------------------------------


def workspace_with_split(tmp_path: Path) -> tuple[Path, ScenarioSet, StoredSplit]:
    workspace = tmp_path / "datos"
    scenario_set = read_scenario_set(publish_set(workspace, 6).folder)
    published = publish_split(workspace, scenario_set, PROVISIONAL_POLICY, 7, clock=lambda: NOW)
    return workspace, scenario_set, read_split(published.folder)


def build(workspace: Path, scenario_set: ScenarioSet, stored: StoredSplit) -> Dataset:
    return build_dataset(
        the_case(),
        scenario_set,
        stored,
        workspace / "derivados/referencias/SYNTHETIC_DEMO",
        PROTOCOL,
    )


def ready(tmp_path: Path) -> tuple[Path, ScenarioSet, StoredSplit, Path]:
    workspace, scenario_set, stored = workspace_with_split(tmp_path)
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    labels_for_all(root, stored)
    return workspace, scenario_set, stored, root


# --- entradas (D11) -----------------------------------------------------------------------------


def test_the_inputs_follow_the_case_order_and_add_one_summary_per_variable_slot() -> None:
    case = the_case()
    assert input_order(case) == [
        "N_S.flow_vph",
        "N_S.share.car",
        "N_S.share.bus",
        "E_W.flow_vph",
        "E_W.share.car",
        "E_W.share.bus",
        "s1.served_flow_vph",
        "s4.served_flow_vph",
    ]
    assert output_order(case) == ["s1", "s4"]
    assert served_movements(case) == {"s1": ["N_S"], "s4": ["E_W"]}


def test_the_inputs_of_a_known_demand() -> None:
    demand = [
        DemandRow(movement_id="E_W", flow_vph=200.0, composition={"car": 1.0}),
        DemandRow(movement_id="N_S", flow_vph=600.0, composition={"car": 0.9, "bus": 0.1}),
    ]
    assert demand_inputs(the_case(), demand) == [600.0, 0.9, 0.1, 200.0, 1.0, 0.0, 600.0, 200.0]


def test_a_movement_without_vehicles_has_no_share_of_any_class() -> None:
    demand = [
        DemandRow(movement_id="N_S", flow_vph=0.0, composition=None),
        DemandRow(movement_id="E_W", flow_vph=100.0, composition={"car": 0.5, "bus": 0.5}),
    ]
    assert demand_inputs(the_case(), demand)[:3] == [0.0, 0.0, 0.0]


@pytest.mark.parametrize(
    "demand",
    [
        [DemandRow(movement_id="N_S", flow_vph=10.0, composition={"car": 1.0})],
        [
            DemandRow(movement_id="N_S", flow_vph=10.0, composition=None),
            DemandRow(movement_id="E_W", flow_vph=10.0, composition={"car": 1.0}),
        ],
        [
            DemandRow(movement_id="N_S", flow_vph=10.0, composition={"truck": 1.0}),
            DemandRow(movement_id="E_W", flow_vph=10.0, composition={"car": 1.0}),
        ],
        [
            DemandRow(movement_id="N_S", flow_vph=10.0, composition={"car": 0.5}),
            DemandRow(movement_id="E_W", flow_vph=10.0, composition={"car": 1.0}),
        ],
    ],
    ids=["falta un movimiento", "flujo sin composición", "clase ajena", "no suma 1"],
)
def test_nothing_is_imputed(demand: list[DemandRow]) -> None:
    with pytest.raises(FeatureError):
        demand_inputs(the_case(), demand)


# --- el conjunto ------------------------------------------------------------------------------


def test_the_dataset_has_train_and_validation_and_never_test(tmp_path: Path) -> None:
    workspace, scenario_set, stored, _ = ready(tmp_path)
    dataset = build(workspace, scenario_set, stored)
    train = set(ids_for(stored.split, "train", "fit"))
    validation = set(ids_for(stored.split, "validation", "select"))
    assert {row.scenario_id for row in dataset.rows_of("train")} == train
    assert {row.scenario_id for row in dataset.rows_of("validation")} == validation
    assert all(row.scenario_id in train | validation for row in dataset.rows)
    assert dataset.output_order == ["s1", "s4"]
    assert dataset.fixed_s == 8.0


def test_a_development_label_without_reference_is_kept_as_excluded(tmp_path: Path) -> None:
    workspace, scenario_set, stored = workspace_with_split(tmp_path)
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    victim = ids_for(stored.split, "train", "fit")[0]
    for number, assignment in enumerate(stored.split.assignments):
        sid = assignment.scenario_id
        write_label(root, sid, None if sid == victim else 30.0 + number)
    dataset = build(workspace, scenario_set, stored)
    assert victim not in {row.scenario_id for row in dataset.rows}
    assert [(item.scenario_id, item.reason) for item in dataset.excluded] == [
        (victim, "no_eligible_finalist")
    ]


def test_a_missing_or_repeated_development_label_is_an_error(tmp_path: Path) -> None:
    workspace, scenario_set, stored, root = ready(tmp_path)
    some = ids_for(stored.split, "validation", "select")[0]
    write_label(root, some, 99.0, name="otra")
    with pytest.raises(DomainError, match="más de una etiqueta"):
        build(workspace, scenario_set, stored)


def test_a_missing_development_label_is_an_error(tmp_path: Path) -> None:
    workspace, scenario_set, stored = workspace_with_split(tmp_path)
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    with pytest.raises(DomainError, match="falta la etiqueta"):
        build(workspace, scenario_set, stored)


def test_labels_of_another_protocol_are_ignored(tmp_path: Path) -> None:
    workspace, scenario_set, stored, root = ready(tmp_path)
    before = build(workspace, scenario_set, stored)
    for assignment in stored.split.assignments:
        write_label(root, assignment.scenario_id, 1.0, protocol_id="OTRO")
    assert build(workspace, scenario_set, stored) == before


@pytest.mark.parametrize("damage", ["cambiar", "romper", "borrar"])
def test_altering_a_test_label_does_not_change_the_dataset(tmp_path: Path, damage: str) -> None:
    """QA15 en el conjunto: el contenido de una etiqueta de la prueba ni se abre."""
    workspace, scenario_set, stored, root = ready(tmp_path)
    before = build(workspace, scenario_set, stored)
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
    after = build(workspace, scenario_set, stored)
    assert after == before
    assert after.dataset_id == before.dataset_id


def test_altering_a_development_label_is_detected(tmp_path: Path) -> None:
    workspace, scenario_set, stored, root = ready(tmp_path)
    victim = ids_for(stored.split, "train", "fit")[0]
    (root / f"etiqueta_{victim}_{PROTOCOL}" / "label.json").write_bytes(b"{}")
    with pytest.raises(TrazabilidadError) as caught:
        build(workspace, scenario_set, stored)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_the_published_dataset_reads_back_the_same(tmp_path: Path) -> None:
    workspace, scenario_set, stored, _ = ready(tmp_path)
    dataset = build(workspace, scenario_set, stored)
    published = publish_dataset(workspace, dataset, clock=lambda: NOW)
    again = read_dataset(published.folder)
    assert again.dataset == dataset
    assert again.manifest.counts == {
        "train": len(dataset.rows_of("train")),
        "validation": len(dataset.rows_of("validation")),
        "excluded": 0,
    }


# --- la mediana (D13) y QA19 ----------------------------------------------------------------


def known_dataset(tmp_path: Path, train_values: list[float]) -> tuple[Dataset, StoredSplit]:
    """Un conjunto cuyas etiquetas de entrenamiento tienen ``s1`` = ``train_values``."""
    workspace, scenario_set, stored = workspace_with_split(tmp_path)
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    train = ids_for(stored.split, "train", "fit")
    assert len(train) >= len(train_values)
    values = dict(zip(train, train_values, strict=False))
    for assignment in stored.split.assignments:
        sid = assignment.scenario_id
        if assignment.partition == "train":
            write_label(root, sid, values.get(sid), s4=10.0 + values.get(sid, 0.0) / 2)
        else:
            write_label(root, sid, 500.0, s4=500.0)
    return build(workspace, scenario_set, stored), stored


@pytest.mark.parametrize(
    ("values", "expected"),
    [([10.0, 40.0, 20.0, 30.0, 50.0], 30.0), ([10.0, 40.0, 20.0, 30.0], 25.0), ([7.0], 7.0)],
    ids=["impar", "par", "una"],
)
def test_the_median_of_known_labels(tmp_path: Path, values: list[float], expected: float) -> None:
    dataset, _ = known_dataset(tmp_path, values)
    model = fit_median(dataset)
    assert model.medians_s == [expected, 10.0 + expected / 2]
    assert model.cycle_s(model.medians_s) == pytest.approx(sum(model.medians_s) + 8.0)


def test_the_median_ignores_validation_and_labels_without_reference(tmp_path: Path) -> None:
    dataset, stored = known_dataset(tmp_path, [10.0, 20.0])
    train = ids_for(stored.split, "train", "fit")
    model = fit_median(dataset)
    assert model.fit_partitions == ["train"]
    assert model.fit_scenarios == list(train[:2])
    assert model.medians_s[0] == 15.0
    assert 500.0 not in model.medians_s
    assert len(dataset.excluded) == len(train) - 2


def test_changing_validation_does_not_change_the_median(tmp_path: Path) -> None:
    dataset, _ = known_dataset(tmp_path, [10.0, 20.0, 60.0])
    altered_rows = [
        row if row.assignment == "train" else row.model_copy(update={"targets": [1e6, 1e6]})
        for row in dataset.rows
    ]
    altered = dataset.model_copy(update={"rows": altered_rows})
    assert fit_median(altered) == fit_median(dataset)


def test_the_median_proposes_the_same_plan_for_any_demand(tmp_path: Path) -> None:
    dataset, _ = known_dataset(tmp_path, [10.0, 20.0, 60.0])
    model = fit_median(dataset)
    assert model.predict([0.0] * 8) == model.predict([1e4] * 8) == model.medians_s
    with pytest.raises(OutputError):
        model.predict([0.0] * 7)
    with pytest.raises(OutputError):
        model.predict([float("nan")] * 8)


def test_training_twice_gives_the_same_model_file(tmp_path: Path) -> None:
    dataset, _ = known_dataset(tmp_path, [10.0, 20.0, 60.0])
    first = train_median(dataset, ENVIRONMENT, clock=lambda: NOW)
    later = datetime(2026, 12, 1, tzinfo=UTC)
    second = train_median(dataset, {"commit": "otro"}, clock=lambda: later)
    assert first.model.model_dump_json() == second.model.model_dump_json()
    assert first.record.training_id != second.record.training_id


def test_the_record_is_complete(tmp_path: Path) -> None:
    dataset, _ = known_dataset(tmp_path, [10.0, 20.0, 60.0])
    trained = train_median(dataset, ENVIRONMENT, clock=lambda: NOW)
    record = trained.record
    assert record.algorithm == "median"
    assert record.configuration == {}
    assert record.seed is None
    assert record.library_version is None
    assert record.fit_partitions == ["train"]
    assert record.refit_policy == "train_only"
    assert record.environment == ENVIRONMENT
    assert record.dataset_id == dataset.dataset_id
    assert record.model_id == trained.model.model_id
    assert record.train_rows == len(dataset.rows_of("train"))
    assert set(record.train_mae_s) == {"s1", "s4", "all"}
    assert record.train_mae_s["s1"] == pytest.approx((10.0 + 0.0 + 40.0) / 3)


def test_the_published_training_reads_back_and_detects_changes(tmp_path: Path) -> None:
    dataset, _ = known_dataset(tmp_path, [10.0, 20.0, 60.0])
    trained = train_median(dataset, ENVIRONMENT, clock=lambda: NOW)
    workspace = tmp_path / "datos"
    published = publish_training(workspace, trained, clock=lambda: NOW)
    again = read_training(published.folder)
    assert (again.model, again.record) == (trained.model, trained.record)
    model_file = published.folder / "modelo.json"
    model_file.chmod(0o644)
    model_file.write_text(model_file.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(TrazabilidadError) as caught:
        read_training(published.folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH
