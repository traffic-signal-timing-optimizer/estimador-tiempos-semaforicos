"""Unidades de carga del aprendizaje (DEV16 F4; D10 de F0): conjunto, entrenamientos y selección.

Sin base de datos: se arma un ``datos/`` sintético con lo que publica DEV16 (conjunto, mediana,
XGBoost y selección) y se comprueba que cada unidad:

- registra todos los archivos de la carpeta y espera a lo que necesita (partición, etiquetas,
  conjunto, entrenamientos, protocolo);
- da filas solo con columnas que existen en el diseño de la base (``docs/bd/esquema.toml``) y con
  todas las columnas obligatorias;
- traduce el algoritmo al nombre de la base y lleva numerador y denominador en las métricas.

La carga real en PostgreSQL la verifica la conciliación.
"""

import json
from pathlib import Path

import pytest

from learning_tools import NOW, PROTOCOL, SEEDS, labels_for_all, simulate
from scenario_tools import publish_set, the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle
from semaforo.aprendizaje.dataset import build_dataset, publish_dataset, read_dataset
from semaforo.aprendizaje.model_selection import (
    CandidateInfo,
    ModelSelection,
    decide,
    propose,
    publish_selection,
)
from semaforo.aprendizaje.split_store import publish_split, read_split
from semaforo.aprendizaje.splits import PROVISIONAL_POLICY
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.bd import diseno
from semaforo.bd.carga.aprendizaje import (
    bundle_unit,
    dataset_unit,
    selection_unit,
    training_unit,
)
from semaforo.bd.carga.fuentes import discover
from semaforo.bd.carga.modelo import CargaError, Unit
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import DomainError
from semaforo.dominio.feasibility import prepare
from semaforo.trazabilidad.hashing import sha256_bytes

ROOT = Path(__file__).resolve().parents[2]
DESIGN = diseno.load(ROOT / "docs" / "bd" / "esquema.toml")
CASES = {(the_case().case_id, the_case().case_version): the_case()}
GRID = [XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")]


def published(tmp_path: Path) -> tuple[Path, dict[str, str], ModelSelection]:
    """``datos/`` con el conjunto, los dos entrenamientos y la selección publicados."""
    workspace = tmp_path / "datos"
    scenario_set = read_scenario_set(publish_set(workspace, 10).folder)
    split = read_split(
        publish_split(workspace, scenario_set, PROVISIONAL_POLICY, 7, clock=lambda: NOW).folder
    )
    root = workspace / "derivados/referencias/SYNTHETIC_DEMO"
    root.mkdir(parents=True)
    labels_for_all(root, split)
    data = build_dataset(the_case(), scenario_set, split, root, PROTOCOL)
    folders = {"dataset": publish_dataset(workspace, data, clock=lambda: NOW).folder}
    median = train_median(data, {"commit": "abc"}, clock=lambda: NOW)
    folders["median"] = publish_training(workspace, median, clock=lambda: NOW).folder
    boosted = train_xgboost(data, {"commit": "abc"}, grid=GRID, clock=lambda: NOW)
    folders["xgboost"] = publish_xgboost(workspace, boosted, clock=lambda: NOW).folder
    proposals = propose(
        data,
        prepare(the_case()),
        {"median": median.model.predict, "xgboost": boosted.predictor().predict},
        {"s1": 30.0, "s4": 30.0},
    )
    selection = decide(
        data,
        proposals,
        simulate(proposals, lambda p, s: 30.0 + (p.final_s or {}).get("s1", 0.0) + s % 3),
        [
            CandidateInfo(
                name="median", model_id=median.model.model_id, training_id=median.record.training_id
            ),
            CandidateInfo(
                name="xgboost",
                model_id=boosted.model.model_id,
                training_id=boosted.record.training_id,
            ),
            CandidateInfo(name="current_plan", model_id=None, training_id=None),
        ],
        protocol_id=PROTOCOL,
        selection_rule="selection-1.2.0",
        rules_version=prepare(the_case()).rules_version,
        seeds=SEEDS,
    )
    folders["selection"] = publish_selection(workspace, selection, clock=lambda: NOW).folder
    relative = {name: folder.relative_to(workspace).as_posix() for name, folder in folders.items()}
    return workspace, relative, selection


def check_columns(unit: Unit) -> None:
    for table_name, rows in unit.rows.items():
        table = DESIGN.table(table_name)
        assert table is not None, table_name
        names = {column.nombre for column in table.columnas}
        required = {c.nombre for c in table.columnas if not c.nulo} - {"carga_id"}
        for row in rows:
            assert set(row) <= names, (table_name, set(row) - names)
            empty = {name for name in required if row.get(name) is None}
            assert not empty, (table_name, empty)


def test_the_three_kinds_are_discovered_in_order(tmp_path: Path) -> None:
    workspace, folders, _ = published(tmp_path)
    sources = discover(workspace)
    kinds = [item.kind for item in sources.items]
    assert kinds.index("dataset") < kinds.index("training") < kinds.index("selection")
    assert [s.folder for s in sources.of("dataset")] == [folders["dataset"]]
    assert {s.folder for s in sources.of("training")} == {folders["median"], folders["xgboost"]}
    assert [s.folder for s in sources.of("selection")] == [folders["selection"]]


def test_the_dataset_unit(tmp_path: Path) -> None:
    workspace, folders, selection = published(tmp_path)
    unit = dataset_unit(workspace, folders["dataset"], CASES)
    check_columns(unit)
    assert len(unit.files) == 2
    (conjunto,) = unit.rows["aprendizaje.conjuntos"]
    assert conjunto["conjunto_id"] == selection.dataset_id
    labels = unit.rows["aprendizaje.conjunto_etiquetas"]
    assert {row["asignacion"] for row in labels} == {"train", "validation"}
    counts = (conjunto["etiquetas_entrenamiento"], conjunto["etiquetas_validacion"])
    assert len(labels) == sum(int(str(count)) for count in counts)
    needed = {need.table for need in unit.needs}
    assert needed == {"experimento.particiones", "simulacion.etiquetas"}


@pytest.mark.parametrize(
    ("name", "algorithm", "files"), [("median", "median", 3), ("xgboost", "xgboost_per_output", 6)]
)
def test_the_training_units(tmp_path: Path, name: str, algorithm: str, files: int) -> None:
    workspace, folders, _ = published(tmp_path)
    unit = training_unit(workspace, folders[name], CASES)
    check_columns(unit)
    assert len(unit.files) == files
    (training,) = unit.rows["aprendizaje.entrenamientos"]
    assert training["algoritmo"] == algorithm
    assert len(unit.rows["control.entornos"]) == 1
    metrics = unit.rows["aprendizaje.metricas_modelo"]
    assert {row["alcance"] for row in metrics} == {"s1", "s4", "all"}
    assert {(row["asignacion"], row["metrica"]) for row in metrics} == {("train", "mae")}
    assert [need.table for need in unit.needs] == ["aprendizaje.conjuntos"]


def test_the_selection_unit(tmp_path: Path) -> None:
    workspace, folders, selection = published(tmp_path)
    unit = selection_unit(workspace, folders["selection"], CASES)
    check_columns(unit)
    models = unit.rows["aprendizaje.modelos"]
    assert {row["algoritmo"] for row in models} == {"median", "xgboost_per_output"}
    assert {row["estado_manifiesto"] for row in models} == {"draft"}
    (decision,) = unit.rows["aprendizaje.seleccion"]
    assert decision["modelo_ganador_id"] == selection.winner_model_id
    validation = sum(1 for p in selection.proposals if p.candidate == "median")
    errors = unit.rows["aprendizaje.errores_por_escenario"]
    assert len(errors) == 2 * validation * 3  # dos modelos, dos tramos y el ciclo
    metrics = unit.rows["aprendizaje.metricas_modelo"]
    coverage = [row for row in metrics if row["metrica"] == "coverage"]
    assert len(coverage) == 2
    assert all(row["denominador"] == validation for row in coverage)
    assert {row["asignacion"] for row in metrics} == {"validation"}
    assert {need.table for need in unit.needs} == {
        "experimento.protocolos",
        "aprendizaje.entrenamientos",
    }


def test_a_selection_without_a_winner_is_not_loaded(tmp_path: Path) -> None:
    workspace, folders, selection = published(tmp_path)
    content = selection.model_dump(mode="json")
    del content["selection_id"], content["schema_version"]
    content.update(winner=None, winner_model_id=None)
    text = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    empty = ModelSelection.model_validate(
        {"selection_id": f"selection-{sha256_bytes(text.encode('utf-8'))[:16]}", **content}
    )
    stored = publish_selection(workspace, empty)
    folder = stored.folder.relative_to(workspace).as_posix()
    assert folder != folders["selection"]
    with pytest.raises(CargaError, match="no eligió"):
        selection_unit(workspace, folder, CASES)


# --- paquetes (DEV17 F4) -------------------------------------------------------------------------


def with_bundles(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """``datos/`` de ``published`` más el paquete de la mediana y el de XGBoost."""
    workspace, folders, _ = published(tmp_path)
    data = read_dataset(workspace / folders["dataset"]).dataset
    for name in ("median", "xgboost"):
        bundle = build_bundle(the_case(), data, workspace / folders[name])
        stored = publish_bundle(workspace, bundle, {"commit": "abc"}, clock=lambda: NOW)
        folders[f"bundle_{name}"] = stored.folder.relative_to(workspace).as_posix()
    return workspace, folders


def test_bundles_are_discovered_after_the_selection(tmp_path: Path) -> None:
    workspace, folders = with_bundles(tmp_path)
    kinds = [item.kind for item in discover(workspace).items]
    assert kinds.index("selection") < kinds.index("bundle")
    found = {s.folder for s in discover(workspace).of("bundle")}
    assert found == {folders["bundle_median"], folders["bundle_xgboost"]}


@pytest.mark.parametrize(("name", "files"), [("median", 4), ("xgboost", 6)])
def test_the_bundle_unit(tmp_path: Path, name: str, files: int) -> None:
    workspace, folders = with_bundles(tmp_path)
    unit = bundle_unit(workspace, folders[f"bundle_{name}"], CASES)
    check_columns(unit)
    assert len(unit.files) == files  # manifiesto, contrato, dominio y archivos del modelo
    (row,) = unit.rows["aprendizaje.modelos"]
    assert str(row["modelo_id"]).startswith(f"bundle-{name}-")
    assert row["estado_manifiesto"] == "draft"
    assert row["huella_paquete"] is not None
    domain = row["dominio"]
    assert isinstance(domain, dict)
    assert domain["learned_from"] == "train"  # pyright: ignore[reportUnknownMemberType]
    assert [need.table for need in unit.needs] == ["aprendizaje.entrenamientos"]


def test_a_bundle_row_is_new_and_keeps_the_dev16_rows(tmp_path: Path) -> None:
    workspace, folders = with_bundles(tmp_path)
    selection = selection_unit(workspace, folders["selection"], CASES)
    old = {row["modelo_id"] for row in selection.rows["aprendizaje.modelos"]}
    new = {
        bundle_unit(workspace, folders[f"bundle_{n}"], CASES).rows["aprendizaje.modelos"][0][
            "modelo_id"
        ]
        for n in ("median", "xgboost")
    }
    assert old.isdisjoint(new)
    assert all(row["dominio"] is None for row in selection.rows["aprendizaje.modelos"])


def an_order() -> AdjustOrder:
    case = the_case()
    slots = [slot.id for slot in case.slots if slot.kind == "variable"]
    return AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=slots[::-1],
        evidence=["prueba"],
    )


def test_a_bundle_with_the_case_order_is_loaded(tmp_path: Path) -> None:
    """I3 de DEV17: el paquete nuevo se arma con el orden del caso y se carga con él."""
    workspace, folders, _ = published(tmp_path)
    data = read_dataset(workspace / folders["dataset"]).dataset
    order = an_order()
    bundle = build_bundle(the_case(), data, workspace / folders["median"], order)
    folder = publish_bundle(workspace, bundle, {"commit": "abc"}, clock=lambda: NOW).folder
    key = (the_case().case_id, the_case().case_version)
    unit = bundle_unit(workspace, folder.relative_to(workspace).as_posix(), CASES, {key: order})
    assert len(unit.rows["aprendizaje.modelos"]) == 1


def test_a_bundle_without_the_case_order_is_still_registered(tmp_path: Path) -> None:
    """Los paquetes de DEV17 F4 siguen en la base: es el registro de lo publicado."""
    workspace, folders = with_bundles(tmp_path)
    key = (the_case().case_id, the_case().case_version)
    unit = bundle_unit(workspace, folders["bundle_median"], CASES, {key: an_order()})
    assert len(unit.rows["aprendizaje.modelos"]) == 1


def test_an_altered_bundle_is_not_loaded(tmp_path: Path) -> None:
    workspace, folders = with_bundles(tmp_path)
    domain = workspace / folders["bundle_median"] / "dominio.json"
    domain.chmod(0o644)
    domain.write_bytes(domain.read_bytes() + b" ")
    with pytest.raises(DomainError):
        bundle_unit(workspace, folders["bundle_median"], CASES)
