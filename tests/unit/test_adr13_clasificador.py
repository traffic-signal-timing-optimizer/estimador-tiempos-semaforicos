"""El clasificador que elige un plan completo (ADR13; acta 2026-11-29-dev25-m1-opcion-a-plan).

Con datos sintéticos sobre el caso de ejemplo, sin SUMO:

- A3: las clases son los planes distintos de las etiquetas de **entrenamiento**, en orden; con un
  solo plan no se entrena; un bloque que ve un solo plan lo propone;
- A4 y A6: las 4 configuraciones, elegidas solo con entrenamiento; a 0,5 s gana la más simple;
- A5: entrenar dos veces da los mismos archivos, byte a byte; el clasificador va en JSON nativo;
- A7: propone solo planes de entrenamiento, con la misma interfaz que los otros candidatos;
- A8: la selección con tres candidatos (y la de dos, igual que siempre);
- A10: el paquete usa el contrato 1.1.0 y propone lo mismo que su entrenamiento;
- A11: la carga a la base lo admite desde el esquema 1.5.0-candidato, con el nombre
  ``xgboost_plan_choice``; un algoritmo desconocido se sigue rechazando con su motivo.

Las etiquetas son sintéticas: tres planes según qué calle carga más.
"""

import json
import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from learning_tools import (
    EAST,
    EVEN,
    NORTH,
    NOW,
    PROTOCOL,
    SEEDS,
    demand_of,
    label_of,
    plan_dataset,
    simulate,
)
from scenario_tools import the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle, read_bundle
from semaforo.aprendizaje.dataset import Dataset, publish_dataset
from semaforo.aprendizaje.features import demand_inputs
from semaforo.aprendizaje.model_selection import (
    CandidateInfo,
    ModelSelection,
    Proposal,
    SelectionError,
    decide,
    propose,
    publish_selection,
)
from semaforo.aprendizaje.plan_choice import (
    PLAN_BOOSTER_FILE,
    PlanChoiceConfig,
    PlanConfigScore,
    choose_plan_configuration,
    cross_validate_plans,
    plan_configuration_grid,
    publish_plan_choice,
    read_plan_choice,
    train_plan_choice,
    training_plans,
)
from semaforo.aprendizaje.train import OutputError, publish_training, train_median
from semaforo.aprendizaje.trainings import read_any_training, training_predictor
from semaforo.bd import diseno
from semaforo.bd.carga import aprendizaje as carga
from semaforo.bd.carga.aprendizaje import bundle_unit, selection_unit, training_unit
from semaforo.bd.carga.modelo import CargaError, Unit
from semaforo.cli.main import main
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import ErrorCode
from semaforo.dominio.feasibility import prepare
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY
from semaforo.trazabilidad.store import TrazabilidadError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SMALL = [PlanChoiceConfig(config_id="plan-d2-n020", max_depth=2, n_estimators=20)]
BOOST_GRID = [
    XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")
]
ENV = {"commit": "abc"}
# Distinto de todos los planes de las pruebas: la simulación falsa no los confunde.
CURRENT = {"s1": 33.0, "s4": 27.0}
INFOS = [
    CandidateInfo(name="median", model_id="model-median-x", training_id="training-m"),
    CandidateInfo(name="xgboost", model_id="model-xgboost-x", training_id="training-x"),
    CandidateInfo(name="xgboost_plan", model_id="model-xgboost-plan-x", training_id="training-p"),
    CandidateInfo(name="current_plan", model_id=None, training_id=None),
]
Predictor = Callable[[Sequence[float]], Sequence[float]]


# --- ayudas -------------------------------------------------------------------------------------


def folder_bytes(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(folder.iterdir())}


def score(config_id: str, depth: int, rounds: int, mae: float) -> PlanConfigScore:
    return PlanConfigScore(
        config=PlanChoiceConfig(config_id=config_id, max_depth=depth, n_estimators=rounds),
        folds=[],
        hits=0,
        rows=1,
        cv_mae_s={"all": mae},
    )


# --- A3, A4 y A6: clases, configuraciones y elección ---------------------------------------------


def test_the_grid_has_the_four_configurations_of_a4() -> None:
    grid = plan_configuration_grid()
    assert [c.config_id for c in grid] == [
        "plan-d2-n050",
        "plan-d2-n150",
        "plan-d3-n050",
        "plan-d3-n150",
    ]
    for config in grid:
        assert (config.learning_rate, config.min_child_weight) == (0.1, 2.0)
        assert (config.subsample, config.colsample_bytree, config.reg_lambda) == (1.0, 1.0, 1.0)
        assert (config.objective, config.tree_method) == ("multi:softprob", "hist")
        params = config.params(16, 3)
        assert (params["nthread"], params["device"], params["seed"]) == (1, "cpu", 16)
        assert params["num_class"] == 3


def test_the_classes_are_the_distinct_training_plans_in_order() -> None:
    data = plan_dataset()
    assert training_plans(data.rows_of("train")) == [EAST, EVEN, NORTH]
    cross = cross_validate_plans(data, SMALL)
    assert cross.plans == [EAST, EVEN, NORTH]
    assert cross.used_inputs == ["s1.served_flow_vph", "s4.served_flow_vph"]


def test_the_simplest_configuration_wins_within_half_a_second() -> None:
    chosen, reason = choose_plan_configuration(
        [score("d3-n050", 3, 50, 4.0), score("d2-n150", 2, 150, 4.4), score("d2-n050", 2, 50, 4.6)]
    )
    assert chosen.config.config_id == "d2-n150"
    assert "más simple" in reason
    lone, _ = choose_plan_configuration([score("d3", 3, 50, 4.0), score("d2", 2, 50, 4.6)])
    assert lone.config.config_id == "d3"


def test_the_choice_uses_only_the_training_rows() -> None:
    """Cambiar las etiquetas de validación no cambia la validación cruzada ni el modelo."""
    data = plan_dataset()
    rows = [
        row.model_copy(update={"targets": NORTH}) if row.assignment == "validation" else row
        for row in data.rows
    ]
    other = data.model_copy(update={"rows": rows})
    first = train_plan_choice(data, ENV, grid=SMALL, clock=lambda: NOW)
    second = train_plan_choice(other, ENV, grid=SMALL, clock=lambda: NOW)
    assert first.cross_validation == second.cross_validation
    assert first.booster == second.booster
    assert first.model.model_dump(exclude={"model_id"}) == second.model.model_dump(
        exclude={"model_id"}
    )


def test_a_single_plan_is_not_trained() -> None:
    with pytest.raises(OutputError, match="un solo plan"):
        train_plan_choice(plan_dataset(label=lambda _n, _e: EVEN), ENV, grid=SMALL)


def test_without_the_summary_it_is_not_trained() -> None:
    data = plan_dataset()
    width = data.vector_inputs
    rows = [row.model_copy(update={"features": row.features[:width]}) for row in data.rows]
    vector_only = data.model_copy(
        update={"rows": rows, "input_order": data.input_order[:width], "summary_inputs": 0}
    )
    with pytest.raises(OutputError, match="resumen"):
        train_plan_choice(vector_only, ENV, grid=SMALL)


def test_a_block_that_sees_a_single_plan_proposes_it() -> None:
    """Si un plan solo aparece en una familia, el bloque que la mide no lo vio al ajustar."""

    def label(north: float, east: float) -> list[float]:
        return NORTH if (north, east) == (200.0, 350.0) else EAST

    cross = cross_validate_plans(plan_dataset(label=label), SMALL)
    lone = [fold for fold in cross.scores[0].folds if fold.classes == 1]
    assert lone, "algún bloque debía ajustar con un solo plan"
    assert all(fold.hits == len(fold.held_out) - 1 for fold in lone)


# --- A5 y A7: entrenar, proponer y publicar ------------------------------------------------------


def test_it_learns_the_rule_and_proposes_only_training_plans() -> None:
    data = plan_dataset()
    trained = train_plan_choice(data, ENV, clock=lambda: NOW)
    predictor = trained.predictor()
    hits = sum(predictor.predict(row.features) == row.targets for row in data.rows_of("train"))
    assert hits >= 34
    for row in data.rows:
        assert predictor.predict(row.features) in [EAST, EVEN, NORTH]
    assert trained.record.algorithm == "xgboost_plan"
    assert trained.model.used_inputs == ["s1.served_flow_vph", "s4.served_flow_vph"]
    assert trained.model.model_id.startswith("model-xgboost-plan-")
    assert predictor.cycle_s(NORTH) == 68.0


def test_the_predictor_refuses_a_bad_demand() -> None:
    predictor = train_plan_choice(plan_dataset(), ENV, grid=SMALL).predictor()
    with pytest.raises(OutputError):
        predictor.predict([1.0, 2.0])
    with pytest.raises(OutputError):
        predictor.predict([float("nan")] * len(predictor.model.input_order))


def test_training_twice_gives_the_same_files(tmp_path: Path) -> None:
    data = plan_dataset()
    folders = [
        publish_plan_choice(
            tmp_path / name,
            train_plan_choice(data, ENV, clock=lambda: NOW, timer=lambda: 0.0),
            clock=lambda: NOW,
        ).folder
        for name in ("uno", "dos")
    ]
    assert folder_bytes(folders[0]) == folder_bytes(folders[1])
    assert set(folder_bytes(folders[0])) == {
        "manifiesto.json",
        "modelo.json",
        "entrenamiento.json",
        "validacion_cruzada.json",
        PLAN_BOOSTER_FILE,
    }
    booster = json.loads((folders[0] / PLAN_BOOSTER_FILE).read_text(encoding="utf-8"))
    assert {"learner", "version"} <= set(booster)


def test_publish_and_read_back_with_the_common_reader(tmp_path: Path) -> None:
    data = plan_dataset()
    trained = train_plan_choice(data, ENV, grid=SMALL, clock=lambda: NOW)
    folder = publish_plan_choice(tmp_path, trained, clock=lambda: NOW).folder
    stored = read_plan_choice(folder)
    assert stored.model == trained.model
    assert stored.cross_validation == trained.cross_validation
    common = read_any_training(folder)
    propose_with = training_predictor(common)
    for row in data.rows:
        assert propose_with(row.features) == trained.predictor().predict(row.features)


# --- A8: la selección con tres candidatos --------------------------------------------------------


def follows(features: Sequence[float]) -> list[float]:
    """Acierta la etiqueta de ``plan_dataset`` (las entradas 0 y 3 son los flujos)."""
    return label_of(features[0], features[3])


def constant(features: Sequence[float]) -> list[float]:
    del features
    return [25.0, 25.0]


def other_constant(features: Sequence[float]) -> list[float]:
    del features
    return [27.0, 23.0]


def proposals_for(
    data: Dataset,
    *,
    median: Predictor = constant,
    xgboost: Predictor = other_constant,
    plan: Predictor = follows,
) -> list[Proposal]:
    return propose(
        data,
        prepare(the_case()),
        {"median": median, "xgboost": xgboost, "xgboost_plan": plan},
        CURRENT,
    )


def choose(
    data: Dataset, proposals: Sequence[Proposal], delays: Mapping[str, float | None]
) -> ModelSelection:
    def delay(proposal: Proposal, seed: int) -> float | None:
        value = delays[proposal.candidate]
        return None if value is None else value + (seed - 2000) * 0.1

    return decide(
        data,
        proposals,
        simulate(proposals, delay),
        INFOS,
        protocol_id=PROTOCOL,
        selection_rule="selection-1.2.0",
        rules_version="reglas",
        seeds=SEEDS,
    )


def test_the_three_candidates_propose_for_each_validation_scenario() -> None:
    data = plan_dataset()
    proposals = proposals_for(data)
    assert len(proposals) == 6 * 4
    assert [p.candidate for p in proposals[:4]] == [
        "median",
        "xgboost",
        "xgboost_plan",
        "current_plan",
    ]


def test_only_known_candidates_compete() -> None:
    data = plan_dataset()
    with pytest.raises(SelectionError):
        propose(data, prepare(the_case()), {"median": constant, "xgboost_plan": follows}, CURRENT)
    with pytest.raises(SelectionError):
        propose(
            data,
            prepare(the_case()),
            {"median": constant, "xgboost": constant, "otro": follows},
            CURRENT,
        )


def test_more_than_two_seconds_of_delay_decides_among_three() -> None:
    data = plan_dataset()
    result = choose(
        data,
        proposals_for(data),
        {"median": 40.0, "xgboost": 41.0, "xgboost_plan": 37.0, "current_plan": 60.0},
    )
    assert result.winner == "xgboost_plan"
    assert result.winner_model_id == "model-xgboost-plan-x"
    assert result.results[2].decided
    assert "que el siguiente" in result.results[2].note


def test_within_two_seconds_precision_decides_among_three() -> None:
    data = plan_dataset()
    result = choose(
        data,
        proposals_for(data),
        {"median": 40.0, "xgboost": 39.0, "xgboost_plan": 38.5, "current_plan": 60.0},
    )
    assert not result.results[2].decided
    assert result.results[2].remaining_after == ["median", "xgboost", "xgboost_plan"]
    assert result.results[3].decided
    assert result.winner == "xgboost_plan"  # acierta la etiqueta; los otros dos no


def test_one_falls_out_on_delay_and_two_go_on() -> None:
    data = plan_dataset()
    result = choose(
        data,
        proposals_for(data, xgboost=follows),
        {"median": 43.0, "xgboost": 40.0, "xgboost_plan": 40.5, "current_plan": 60.0},
    )
    third = result.results[2]
    assert third.remaining_after == ["xgboost", "xgboost_plan"]
    assert "salen" in third.note
    assert not third.decided
    # Empatan en precisión (los dos aciertan): por costo, XGBoost de regresión antes que el
    # clasificador agregado tarde (A8).
    assert result.winner == "xgboost"
    assert result.results[4].decided
    assert "orden de costo" in result.reason


def test_the_median_still_wins_a_full_tie() -> None:
    data = plan_dataset()
    result = choose(
        data,
        proposals_for(data, median=follows, xgboost=follows),
        {"median": 40.0, "xgboost": 40.0, "xgboost_plan": 40.0, "current_plan": 60.0},
    )
    assert result.winner == "median"
    assert "más barata" in result.reason


def test_the_intervals_add_the_classifier_pairs() -> None:
    data = plan_dataset()
    result = choose(
        data,
        proposals_for(data),
        {"median": 40.0, "xgboost": 41.0, "xgboost_plan": 37.0, "current_plan": 60.0},
    )
    assert [(i.first, i.second) for i in result.intervals] == [
        ("xgboost", "median"),
        ("xgboost", "current_plan"),
        ("median", "current_plan"),
        ("xgboost_plan", "median"),
        ("xgboost_plan", "xgboost"),
        ("xgboost_plan", "current_plan"),
    ]
    plan = next(c for c in result.candidates if c.name == "xgboost_plan")
    assert plan.competes


def test_the_classifier_needs_its_info_in_the_selection() -> None:
    data = plan_dataset()
    proposals = proposals_for(data)
    with pytest.raises(SelectionError, match="no está en la selección"):
        decide(
            data,
            proposals,
            simulate(proposals, lambda _p, _s: 40.0),
            [INFOS[0], INFOS[1], INFOS[3]],
            protocol_id=PROTOCOL,
            selection_rule="selection-1.2.0",
            rules_version="reglas",
            seeds=SEEDS,
        )


# --- A10: el paquete -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def trainings(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Dataset, dict[str, Path]]:
    workspace = tmp_path_factory.mktemp("datos")
    data = plan_dataset()
    median = train_median(data, ENV, clock=lambda: NOW)
    boosted = train_xgboost(data, ENV, grid=BOOST_GRID, clock=lambda: NOW)
    chooser = train_plan_choice(data, ENV, grid=SMALL, clock=lambda: NOW)
    publish_dataset(workspace, data, clock=lambda: NOW)  # la carga de la selección lo busca
    return (
        workspace,
        data,
        {
            "median": publish_training(workspace, median, clock=lambda: NOW).folder,
            "xgboost": publish_xgboost(workspace, boosted, clock=lambda: NOW).folder,
            "xgboost_plan": publish_plan_choice(workspace, chooser, clock=lambda: NOW).folder,
        },
    )


def test_the_classifier_bundle_uses_the_contract_1_1_0(
    trainings: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, data, folders = trainings
    bundle = build_bundle(the_case(), data, folders["xgboost_plan"])
    published = publish_bundle(tmp_path, bundle, ENV)
    stored = read_bundle(published.folder, the_case())
    manifest = stored.bundle.manifest
    assert (manifest.schema_version, manifest.algorithm) == ("1.1.0", "xgboost_plan_choice")
    assert manifest.model_id.startswith("bundle-xgboost-plan-")
    assert manifest.environment["xgboost"]
    assert set(stored.manifest.files) == {
        "model_manifest.json",
        "dominio.json",
        "modelo.json",
        PLAN_BOOSTER_FILE,
    }
    chooser = read_plan_choice(folders["xgboost_plan"]).predictor
    for row in data.rows:
        assert stored.predict(row.features) == chooser.predict(row.features)
    again = build_bundle(the_case(), data, folders["xgboost_plan"])
    assert again.contents() == bundle.contents()


def test_the_other_bundles_keep_the_contract_1_0_0(
    trainings: tuple[Path, Dataset, dict[str, Path]],
) -> None:
    _, data, folders = trainings
    for name in ("median", "xgboost"):
        assert build_bundle(the_case(), data, folders[name]).manifest.schema_version == "1.0.0"


def test_an_altered_classifier_bundle_is_refused(
    trainings: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, data, folders = trainings
    folder = publish_bundle(
        tmp_path, build_bundle(the_case(), data, folders["xgboost_plan"]), ENV
    ).folder
    target = folder / PLAN_BOOSTER_FILE
    target.chmod(0o644)
    target.write_bytes(target.read_bytes().replace(b"learner", b"learnex", 1))
    with pytest.raises(TrazabilidadError) as error:
        read_bundle(folder, the_case())
    assert error.value.code == ErrorCode.HASH_MISMATCH


# --- A11: la base lo admite desde el esquema 1.5.0-candidato --------------------------------------


DESIGN = diseno.load(Path(__file__).resolve().parents[2] / "docs" / "bd" / "esquema.toml")


def check_columns(unit: Unit) -> None:
    """Solo columnas del diseño, todas las obligatorias y el algoritmo dentro de su regla."""
    for table_name, rows in unit.rows.items():
        table = DESIGN.table(table_name)
        assert table is not None, table_name
        names = {column.nombre for column in table.columnas}
        required = {c.nombre for c in table.columnas if not c.nulo} - {"carga_id"}
        for row in rows:
            assert set(row) <= names, (table_name, set(row) - names)
            assert not {name for name in required if row.get(name) is None}, table_name
            if "algoritmo" in row:
                rule = next(c.regla for c in table.columnas if c.nombre == "algoritmo")
                assert f"'{row['algoritmo']}'" in str(rule), (table_name, row["algoritmo"])


def test_the_database_load_admits_the_classifier(
    trainings: tuple[Path, Dataset, dict[str, Path]],
) -> None:
    workspace, data, folders = trainings
    cases = {(the_case().case_id, the_case().case_version): the_case()}
    relative = folders["xgboost_plan"].relative_to(workspace).as_posix()
    unit = training_unit(workspace, relative, cases)
    check_columns(unit)
    (training,) = unit.rows["aprendizaje.entrenamientos"]
    assert training["algoritmo"] == "xgboost_plan_choice"
    assert len(unit.files) == 5  # manifiesto, registro, modelo, validación cruzada y clasificador
    bundle = publish_bundle(workspace, build_bundle(the_case(), data, folders["xgboost_plan"]), ENV)
    unit = bundle_unit(workspace, bundle.folder.relative_to(workspace).as_posix(), cases)
    check_columns(unit)
    (row,) = unit.rows["aprendizaje.modelos"]
    assert row["algoritmo"] == "xgboost_plan_choice"
    assert str(row["modelo_id"]).startswith("bundle-xgboost-plan-")


def test_an_algorithm_outside_the_schema_is_still_refused(
    trainings: tuple[Path, Dataset, dict[str, Path]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si el esquema no admitiera el clasificador, la unidad se rechaza con su motivo."""
    workspace, _, folders = trainings
    cases = {(the_case().case_id, the_case().case_version): the_case()}
    known = {k: v for k, v in carga.ALGORITHMS.items() if k != "xgboost_plan"}
    monkeypatch.setattr(carga, "ALGORITHMS", known)
    relative = folders["xgboost_plan"].relative_to(workspace).as_posix()
    with pytest.raises(CargaError, match="no admite el algoritmo «xgboost_plan»"):
        training_unit(workspace, relative, cases)


def test_a_selection_where_the_classifier_competes_is_loaded(
    trainings: tuple[Path, Dataset, dict[str, Path]],
) -> None:
    workspace, data, folders = trainings
    stored = {name: read_any_training(folder) for name, folder in folders.items()}
    proposals = propose(
        data,
        prepare(the_case()),
        {name: training_predictor(item) for name, item in stored.items()},
        CURRENT,
    )
    infos = [
        CandidateInfo(name=name, model_id=item.model.model_id, training_id=item.record.training_id)
        for name, item in stored.items()
    ]
    selection = decide(
        data,
        proposals,
        simulate(proposals, lambda _p, _s: 40.0),
        [*infos, CandidateInfo(name="current_plan", model_id=None, training_id=None)],
        protocol_id=PROTOCOL,
        selection_rule="selection-1.2.0",
        rules_version="reglas",
        seeds=SEEDS,
    )
    folder = publish_selection(workspace, selection, clock=lambda: NOW).folder
    cases = {(the_case().case_id, the_case().case_version): the_case()}
    unit = selection_unit(workspace, folder.relative_to(workspace).as_posix(), cases)
    check_columns(unit)
    models = unit.rows["aprendizaje.modelos"]
    assert {row["algoritmo"] for row in models} == {
        "median",
        "xgboost_per_output",
        "xgboost_plan_choice",
    }
    validation = sum(1 for p in selection.proposals if p.candidate == "xgboost_plan")
    errors = unit.rows["aprendizaje.errores_por_escenario"]
    outputs = len(data.output_order) + 1  # los tramos y el ciclo
    assert len(errors) == 3 * validation * outputs
    coverage = [
        row for row in unit.rows["aprendizaje.metricas_modelo"] if row["metrica"] == "coverage"
    ]
    assert len(coverage) == 3


# --- la CLI --------------------------------------------------------------------------------------


def run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, dict[str, Any]]:
    code = main(list(arguments))
    return code, json.loads(capsys.readouterr().out)


def test_the_cli_trains_selects_and_packages_the_classifier(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "datos"
    dataset = publish_dataset(workspace, plan_dataset(), clock=lambda: NOW).folder
    shutil.copy(FIXTURES / "case.json", tmp_path / "case.json")
    grid = tmp_path / "grid.json"
    grid.write_text(json.dumps([SMALL[0].model_dump(mode="json")]), encoding="utf-8")
    boost_grid = tmp_path / "boost.json"
    boost_grid.write_text(json.dumps([BOOST_GRID[0].model_dump(mode="json")]), encoding="utf-8")
    base = ["model", "train", "--dataset", str(dataset)]
    folders: dict[str, str] = {}
    for name, extra in (
        ("median", []),
        ("xgboost", ["--config", str(boost_grid)]),
        ("xgboost_plan", ["--config", str(grid)]),
    ):
        code, data = run(capsys, *base, "--algorithm", name, *extra, "--workspace", str(workspace))
        assert code == 0, data
        assert data["algorithm"] == name
        folders[name] = data["folder"]
    assert folders["xgboost_plan"]
    config = tmp_path / "seleccion.json"
    config.write_text(
        json.dumps(
            {
                "case_dir": str(tmp_path),
                "protocol": str(FIXTURES / "protocol.json"),
                "scenarios": "escenarios",
                "routes": "rutas.json",
                "vehicle_types": "tipos.json",
                "current_program": str(tmp_path / "programa"),
                "sumo_options": {},
                "selection_rule": DEV16_DEVELOPMENT_POLICY.rule_id,
                "candidates": folders,
                "journal": "evidencia/bitacora.jsonl",
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "programa").mkdir()
    (tmp_path / "programa" / "tramos.json").write_text(
        json.dumps({"slots": [{"id": "s1", "duration_s": 30}, {"id": "s4", "duration_s": 30}]}),
        encoding="utf-8",
    )
    select = ["model", "select", "--dataset", str(dataset), "--config", str(config)]
    code, proposals = run(capsys, *select, "--proposals-only", "--workspace", str(workspace))
    assert (code, proposals["proposals"]) == (0, 6 * 4), proposals

    def fake(_setup: object, items: list[Proposal], *_a: object, **_k: object) -> object:
        return simulate(items, lambda p, s: 40.0 + (p.final_s or {}).get("s1", 0.0) + s % 3)

    setup = SimpleNamespace(
        protocol=SimpleNamespace(protocol_id=PROTOCOL, seeds=SimpleNamespace(finalists=SEEDS)),
        policy=DEV16_DEVELOPMENT_POLICY,
        sumo=Path("sumo"),
    )

    def fake_setup(*_arguments: object) -> object:
        return setup

    def fake_version(_binary: object) -> str:
        return "prueba"

    monkeypatch.setattr("semaforo.app.model_commands._setup", fake_setup)
    monkeypatch.setattr("semaforo.app.model_commands.simulate_proposals", fake)
    monkeypatch.setattr("semaforo.app.model_commands.sumo_version", fake_version)
    code, selected = run(capsys, *select, "--workers", "1", "--workspace", str(workspace))
    assert code == 0, selected
    assert selected["winner"] in {"median", "xgboost", "xgboost_plan"}
    code, packaged = run(
        capsys,
        "model",
        "package",
        "--dataset",
        str(dataset),
        "--training",
        str(workspace / folders["xgboost_plan"]),
        "--case",
        str(tmp_path / "case.json"),
        "--workspace",
        str(workspace),
    )
    assert code == 0, packaged
    assert packaged["algorithm"] == "xgboost_plan_choice"


def test_a_candidate_must_point_to_its_own_algorithm(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    workspace = tmp_path / "datos"
    data = plan_dataset()
    dataset = publish_dataset(workspace, data, clock=lambda: NOW).folder
    median = publish_training(workspace, train_median(data, ENV, clock=lambda: NOW)).folder
    config = tmp_path / "seleccion.json"
    config.write_text(
        json.dumps(
            {
                "case_dir": str(FIXTURES),
                "protocol": str(FIXTURES / "protocol.json"),
                "scenarios": "escenarios",
                "routes": "rutas.json",
                "vehicle_types": "tipos.json",
                "current_program": str(tmp_path / "programa"),
                "sumo_options": {},
                "selection_rule": DEV16_DEVELOPMENT_POLICY.rule_id,
                "candidates": {"median": str(median), "xgboost": str(median)},
                "journal": "evidencia/bitacora.jsonl",
            }
        ),
        encoding="utf-8",
    )
    code, answer = run(
        capsys,
        "model",
        "select",
        "--dataset",
        str(dataset),
        "--config",
        str(config),
        "--proposals-only",
        "--workspace",
        str(workspace),
    )
    assert code != 0
    assert answer["code"] == "MODEL_INCOMPATIBLE"
    assert "apunta a un entrenamiento de median" in answer["message"]


def test_plan_estimate_uses_the_newest_classifier_bundle_by_name(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """``plan estimate --model xgboost_plan`` (D3 de DEV18): el paquete más reciente compatible."""
    workspace = tmp_path / "datos"
    case_dir = workspace / "casos" / "demo"
    case_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "case.json", case_dir / "case.json")
    case = the_case()
    slots = [slot.id for slot in case.slots if slot.kind == "variable"]
    order = AdjustOrder(
        case_id=case.case_id, case_version=case.case_version, cut_order=slots, evidence=["prueba"]
    )
    (case_dir / "orden_de_ajuste.json").write_text(order.model_dump_json(), encoding="utf-8")
    data = plan_dataset()
    chooser = train_plan_choice(data, ENV, grid=SMALL, clock=lambda: NOW)
    training = publish_plan_choice(tmp_path / "e", chooser, clock=lambda: NOW).folder
    bundle = publish_bundle(workspace, build_bundle(case, data, training, order), ENV)
    request = json.loads((FIXTURES / "request.json").read_text(encoding="utf-8"))
    request["demand"] = [row.model_dump(mode="json") for row in demand_of(700.0, 250.0)]
    path = tmp_path / "solicitud.json"
    path.write_text(json.dumps(request), encoding="utf-8")
    code, answer = run(
        capsys,
        "plan",
        "estimate",
        "--request",
        str(path),
        "--case",
        str(case_dir / "case.json"),
        "--model",
        "xgboost_plan",
        "--workspace",
        str(workspace),
    )
    assert code == 0, answer
    assert answer["model_id"] == bundle.manifest.bundle_id
    assert answer["model_id"].startswith("bundle-xgboost-plan-")
    assert answer["status"] == "accepted"
    chosen = chooser.predictor().predict(demand_inputs(case, demand_of(700.0, 250.0)))
    assert chosen in [EAST, EVEN, NORTH]
    durations = answer["plan"]["slot_durations_s"]
    assert [durations[slot] for slot in data.output_order] == chosen
    assert answer["original_variable_durations_s"] == dict(
        zip(data.output_order, chosen, strict=True)
    )
