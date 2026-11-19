"""QA19 y QA15 para XGBoost (DEV16 F3; D14 a D16, D21 a D23 de F0; ADR05 y ADR08; sin SUMO).

- D14: las 12 configuraciones, fijas y en el mismo orden.
- D15: los bloques son de familias, no miran etiquetas y una familia nunca ajusta y mide a la vez;
  la elección es la del menor error, salvo empate de 0,5 s, que gana la más simple; la validación
  no cambia nada.
- D16: entrenar dos veces da los mismos archivos; un hilo, CPU y semilla 16; JSON nativo.
- D21: el registro y la validación cruzada traen todos los intentos.
- QA15 (la mitad del modelo): alterar una etiqueta de la prueba no cambia el modelo ni la elección.

Las etiquetas son sintéticas: no salen de ninguna búsqueda en SUMO.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import xgboost as xgb

from learning_tools import NOW, PROTOCOL, labels_for_all
from scenario_tools import publish_set, the_case
from semaforo.aprendizaje.boosting import (
    CROSS_VALIDATION_FILE,
    SEED,
    ConfigScore,
    XGBoostConfig,
    assign_folds,
    choose_configuration,
    configuration_grid,
    cross_validate,
    publish_xgboost,
    read_xgboost,
    train_xgboost,
)
from semaforo.aprendizaje.dataset import Dataset, build_dataset
from semaforo.aprendizaje.split_access import ids_for
from semaforo.aprendizaje.split_store import publish_split, read_split
from semaforo.aprendizaje.splits import PROVISIONAL_POLICY
from semaforo.aprendizaje.train import (
    OutputError,
    publish_training,
    read_training,
    train_median,
)
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.errors import ErrorCode
from semaforo.trazabilidad.store import TrazabilidadError

ENVIRONMENT = {"commit": "abc", "python": "3.12"}
INPUTS = [
    "N_S.flow_vph",
    "N_S.share.car",
    "E_W.flow_vph",
    "E_W.share.car",
    "s1.served_flow_vph",
    "s4.served_flow_vph",
]
SMALL_GRID = [
    XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector"),
    XGBoostConfig(
        config_id="d2-n020-vector_summary", max_depth=2, n_estimators=20, inputs="vector_summary"
    ),
]


# --- ayudas -------------------------------------------------------------------------------------


def a_row(number: int, assignment: str = "train") -> dict[str, object]:
    """Una fila cuya etiqueta sigue a la demanda: ``s1`` crece con N_S y ``s4`` con E_W."""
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


def synthetic(train: int = 12, validation: int = 4, excluded: bool = True) -> Dataset:
    rows = [a_row(n) for n in range(train)] + [a_row(n, "validation") for n in range(validation)]
    return Dataset.model_validate(
        {
            "dataset_id": "dataset-sintetico",
            "case_id": "SYNTHETIC_DEMO",
            "case_version": "1.0.0",
            "split_id": "split-sintetico",
            "scenario_set_content_id": "set-sintetico",
            "protocol_id": PROTOCOL,
            "input_order": INPUTS,
            "vector_inputs": 4,
            "summary_inputs": 2,
            "output_order": ["s1", "s4"],
            "fixed_s": 8.0,
            "rows": rows,
            "excluded": (
                [
                    {
                        "scenario_id": "tra-99",
                        "group_id": "Ftra99",
                        "label_id": "label-tra-99",
                        "assignment": "train",
                        "status": "no_reference",
                        "reason": "no_eligible_finalist",
                    }
                ]
                if excluded
                else []
            ),
        }
    )


def score(
    config_id: str, depth: int, trees: int, mae: float, inputs: str = "vector"
) -> ConfigScore:
    config = XGBoostConfig.model_validate(
        {"config_id": config_id, "max_depth": depth, "n_estimators": trees, "inputs": inputs}
    )
    return ConfigScore(config=config, folds=[], cv_mae_s={"all": mae})


# --- D14: configuraciones -----------------------------------------------------------------------


def test_the_grid_is_the_twelve_configurations_of_d14() -> None:
    grid = configuration_grid()
    assert len(grid) == 12
    assert len({config.config_id for config in grid}) == 12
    assert {(c.max_depth, c.n_estimators, c.inputs) for c in grid} == {
        (depth, trees, inputs)
        for depth in (2, 3)
        for trees in (50, 150, 300)
        for inputs in ("vector", "vector_summary")
    }
    for config in grid:
        assert (config.learning_rate, config.min_child_weight, config.reg_lambda) == (0.05, 2, 1)
        assert (config.subsample, config.colsample_bytree) == (1.0, 1.0)
        assert config.objective == "reg:absoluteerror"
    assert grid == configuration_grid()


def test_the_parameters_run_on_one_thread_on_cpu_with_the_seed() -> None:
    params = configuration_grid()[0].params(SEED)
    assert SEED == 16
    assert (params["seed"], params["nthread"], params["device"]) == (16, 1, "cpu")
    assert params["validate_parameters"] is True


def test_the_pinned_library_version() -> None:
    assert xgb.__version__ == "3.4.1"


# --- D15: bloques y elección --------------------------------------------------------------------


def test_the_folds_are_of_families_and_include_the_one_without_reference() -> None:
    dataset = synthetic()
    fold_of = assign_folds(dataset)
    assert set(fold_of) == {row.group_id for row in dataset.rows_of("train")} | {"Ftra99"}
    assert sorted(list(fold_of.values()).count(fold) for fold in range(4)) == [3, 3, 3, 4]
    assert not {row.group_id for row in dataset.rows_of("validation")} & set(fold_of)


def test_the_folds_do_not_look_at_the_labels() -> None:
    dataset = synthetic()
    altered = dataset.model_copy(
        update={"rows": [row.model_copy(update={"targets": [1.0, 2.0]}) for row in dataset.rows]}
    )
    assert assign_folds(altered) == assign_folds(dataset)
    assert assign_folds(dataset, seed=17) != assign_folds(dataset)


def test_too_few_families_for_the_folds_is_an_error() -> None:
    with pytest.raises(OutputError, match="bloques"):
        assign_folds(synthetic(train=2, excluded=False))


def test_each_row_is_measured_once_and_never_by_a_model_that_saw_its_family() -> None:
    dataset = synthetic()
    result = cross_validate(dataset, SMALL_GRID)
    fold_of = result.fold_of_group
    group_of = {row.scenario_id: row.group_id for row in dataset.rows}
    for config_score in result.scores:
        measured = [sid for fold in config_score.folds for sid in fold.held_out]
        assert sorted(measured) == sorted(row.scenario_id for row in dataset.rows_of("train"))
        for fold in config_score.folds:
            assert all(fold_of[group_of[sid]] == fold.fold for sid in fold.held_out)


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([("a", 3, 300, 5.0), ("b", 2, 300, 5.4), ("c", 2, 50, 5.6)], "b"),
        ([("a", 3, 300, 5.0), ("b", 2, 300, 5.5), ("c", 2, 50, 5.51)], "b"),
        ([("a", 3, 50, 4.0), ("b", 2, 50, 5.0)], "a"),
        ([("a", 2, 150, 5.0), ("b", 2, 50, 5.3)], "b"),
    ],
    ids=["empate gana menos profundo", "0,5 s exacto empata", "más de 0,5 s gana", "menos árboles"],
)
def test_the_simplest_wins_a_tie_of_half_a_second(
    scores: list[tuple[str, int, int, float]], expected: str
) -> None:
    chosen, reason = choose_configuration([score(*item) for item in scores])
    assert chosen.config.config_id == expected
    assert "más simple" in reason


def test_with_the_same_depth_and_trees_fewer_inputs_win_a_tie() -> None:
    chosen, _ = choose_configuration(
        [score("suma", 2, 50, 5.0, "vector_summary"), score("vector", 2, 50, 5.2)]
    )
    assert chosen.config.config_id == "vector"


def test_the_cross_validation_keeps_every_attempt_and_the_median_as_context() -> None:
    dataset = synthetic()
    result = cross_validate(dataset)
    assert [s.config.config_id for s in result.scores] == [
        c.config_id for c in configuration_grid()
    ]
    for config_score in result.scores:
        assert len(config_score.folds) == 4
        assert set(config_score.cv_mae_s) == {"s1", "s4", "all"}
    assert set(result.median_cv_mae_s) == {"s1", "s4", "all"}
    assert result.chosen_config_id in {c.config_id for c in configuration_grid()}
    # La etiqueta sigue a la demanda: XGBoost aprende algo que la mediana no puede.
    best = min(s.cv_mae_s["all"] for s in result.scores)
    assert best < result.median_cv_mae_s["all"]


def test_validation_does_not_change_anything(tmp_path: Path) -> None:
    dataset = synthetic()
    altered_rows = [
        row
        if row.assignment == "train"
        else row.model_copy(update={"targets": [1e6, 1e6], "features": [0.0] * 6})
        for row in dataset.rows
    ]
    altered = dataset.model_copy(update={"rows": altered_rows})
    first = train_xgboost(dataset, ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    second = train_xgboost(altered, ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    assert first.cross_validation == second.cross_validation
    assert first.boosters == second.boosters
    assert first.model == second.model


# --- D16 y D21: reproducible y registro completo ------------------------------------------------


def test_training_twice_gives_the_same_files() -> None:
    dataset = synthetic()
    first = train_xgboost(dataset, ENVIRONMENT, clock=lambda: NOW)
    later = datetime(2026, 12, 1, tzinfo=UTC)
    second = train_xgboost(dataset, {"commit": "otro"}, clock=lambda: later)
    assert first.model.model_dump_json() == second.model.model_dump_json()
    assert first.boosters == second.boosters
    assert first.cross_validation.model_dump_json() == second.cross_validation.model_dump_json()
    assert first.record.training_id != second.record.training_id


def test_the_boosters_are_native_json() -> None:
    trained = train_xgboost(synthetic(), ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    assert set(trained.boosters) == {"xgb_s1.json", "xgb_s4.json"}
    for data in trained.boosters.values():
        assert json.loads(data)["version"] == [3, 4, 1]


def test_the_record_is_complete() -> None:
    dataset = synthetic()
    trained = train_xgboost(dataset, ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    record, model = trained.record, trained.model
    assert record.algorithm == "xgboost"
    assert record.configuration == model.configuration.model_dump(mode="json")
    assert record.configuration["config_id"] == trained.cross_validation.chosen_config_id
    assert record.seed == 16
    assert record.library_version == "3.4.1"
    assert record.fit_partitions == ["train"]
    assert record.refit_policy == "train_only"
    assert record.environment == ENVIRONMENT
    assert record.train_rows == len(dataset.rows_of("train"))
    assert set(record.train_mae_s) == {"s1", "s4", "all"}
    assert model.fit_scenarios == [row.scenario_id for row in dataset.rows_of("train")]
    used = 4 if model.configuration.inputs == "vector" else 6
    assert model.used_inputs == INPUTS[:used]


def test_the_predictor_takes_every_input_and_rejects_bad_ones() -> None:
    trained = train_xgboost(synthetic(), ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    predictor = trained.predictor()
    proposal = predictor.predict([400.0, 1.0, 800.0, 1.0, 400.0, 800.0])
    assert len(proposal) == 2
    assert predictor.cycle_s(proposal) == pytest.approx(sum(proposal) + 8.0)
    with pytest.raises(OutputError):
        predictor.predict([400.0] * 5)
    with pytest.raises(OutputError):
        predictor.predict([float("inf")] * 6)


# --- publicar y leer ----------------------------------------------------------------------------


def test_the_published_training_reads_back_and_predicts_the_same(tmp_path: Path) -> None:
    trained = train_xgboost(synthetic(), ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    published = publish_xgboost(tmp_path / "datos", trained, clock=lambda: NOW)
    again = read_xgboost(published.folder)
    assert (again.model, again.record, again.cross_validation) == (
        trained.model,
        trained.record,
        trained.cross_validation,
    )
    features = [400.0, 1.0, 800.0, 1.0, 400.0, 800.0]
    assert again.predictor.predict(features) == trained.predictor().predict(features)


@pytest.mark.parametrize("victim", ["xgb_s1.json", CROSS_VALIDATION_FILE, "modelo.json"])
def test_a_changed_file_is_detected(tmp_path: Path, victim: str) -> None:
    trained = train_xgboost(synthetic(), ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    published = publish_xgboost(tmp_path / "datos", trained, clock=lambda: NOW)
    target = published.folder / victim
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(TrazabilidadError) as caught:
        read_xgboost(published.folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_each_reader_rejects_the_other_algorithm(tmp_path: Path) -> None:
    dataset = synthetic()
    workspace = tmp_path / "datos"
    boosted = publish_xgboost(
        workspace, train_xgboost(dataset, ENVIRONMENT, grid=SMALL_GRID, clock=lambda: NOW)
    )
    median = publish_training(workspace, train_median(dataset, ENVIRONMENT, clock=lambda: NOW))
    with pytest.raises(TrazabilidadError):
        read_training(boosted.folder)
    with pytest.raises(TrazabilidadError):
        read_xgboost(median.folder)


# --- QA15: la prueba no entra al modelo ni a la elección ----------------------------------------


@pytest.mark.parametrize("damage", ["cambiar", "romper", "borrar"])
def test_altering_a_test_label_does_not_change_the_model(tmp_path: Path, damage: str) -> None:
    workspace = tmp_path / "datos"
    scenario_set = read_scenario_set(publish_set(workspace, 10).folder)
    published = publish_split(workspace, scenario_set, PROVISIONAL_POLICY, 7, clock=lambda: NOW)
    stored = read_split(published.folder)
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    labels_for_all(root, stored)

    def trained() -> tuple[str, dict[str, bytes], str]:
        dataset = build_dataset(the_case(), scenario_set, stored, root, PROTOCOL)
        result = train_xgboost(dataset, ENVIRONMENT, clock=lambda: NOW)
        return (
            result.model.model_dump_json(),
            result.boosters,
            result.cross_validation.model_dump_json(),
        )

    before = trained()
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
    assert trained() == before
