"""El alcance declarado de la base (ADR12, enmienda B1; acta 2026-11-29-bd-alcance-m1).

Sin base de datos. Con un ``datos/`` sintético (caso, conjunto de escenarios con su partición,
etiquetas, conjunto de aprendizaje, dos entrenamientos, selección y paquetes) se comprueba que:

- sin archivo de alcance, todo está en el alcance (como antes);
- con el protocolo de los datos, entra toda la cadena;
- con otro protocolo, la cadena queda fuera y el caso sigue dentro;
- un alcance roto se rechaza: nunca se carga «todo» por error;
- lo que no se puede leer queda en el alcance, para que el cargador diga por qué no entra.
"""

import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import pytest

from learning_tools import NOW, PROTOCOL, SEEDS, labels_for_all, simulate
from scenario_tools import publish_set, the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle
from semaforo.aprendizaje.dataset import build_dataset, publish_dataset
from semaforo.aprendizaje.model_selection import CandidateInfo, decide, propose, publish_selection
from semaforo.aprendizaje.split_store import publish_split, read_split
from semaforo.aprendizaje.splits import PROVISIONAL_POLICY
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.bd.carga.alcance import SCOPE_FILE, read_scope, scoped_sources
from semaforo.bd.carga.fuentes import Source, discover
from semaforo.bd.carga.modelo import CargaError
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.feasibility import prepare

GRID = [XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")]
CHAIN = {"search", "dataset", "training", "selection", "bundle", "split", "scenario_set"}


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """``datos/`` con toda la cadena de aprendizaje del protocolo de prueba."""
    root = tmp_path_factory.mktemp("alcance") / "datos"
    scenario_set = read_scenario_set(publish_set(root, 10).folder)
    split = read_split(
        publish_split(root, scenario_set, PROVISIONAL_POLICY, 7, clock=lambda: NOW).folder
    )
    labels = root / "derivados/referencias/SYNTHETIC_DEMO"
    labels.mkdir(parents=True)
    labels_for_all(labels, split)
    data = build_dataset(the_case(), scenario_set, split, labels, PROTOCOL)
    publish_dataset(root, data, clock=lambda: NOW)
    median = train_median(data, {"commit": "abc"}, clock=lambda: NOW)
    folders = {"median": publish_training(root, median, clock=lambda: NOW).folder}
    boosted = train_xgboost(data, {"commit": "abc"}, grid=GRID, clock=lambda: NOW)
    folders["xgboost"] = publish_xgboost(root, boosted, clock=lambda: NOW).folder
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
    publish_selection(root, selection, clock=lambda: NOW)
    for folder in folders.values():
        publish_bundle(root, build_bundle(the_case(), data, folder), {"commit": "abc"})
    case_dir = root / "casos" / the_case().case_id
    case_dir.mkdir(parents=True)
    (case_dir / "case.json").write_text(the_case().model_dump_json(), encoding="utf-8")
    return root


def repository(workspace: Path, protocols: list[str]) -> Path:
    """El repositorio de ``workspace`` (su carpeta madre) con un alcance de ``protocols``."""
    root = workspace.parent
    path = root / SCOPE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    scope = {
        "schema_version": "1.0.0",
        "scope_id": "alcance-prueba",
        "protocols": protocols,
        "reason": "prueba",
        "acta": "docs/actas/prueba.md",
    }
    path.write_text(json.dumps(scope), encoding="utf-8")
    return root


def kinds(items: Iterable[Source]) -> Counter[str]:
    return Counter(source.kind for source in items)


def test_without_a_scope_file_everything_is_in(workspace: Path, tmp_path: Path) -> None:
    assert read_scope(tmp_path) is None
    assert read_scope(None) is None
    sources, scoped = scoped_sources(workspace, tmp_path)
    assert scoped is None
    assert sources == discover(workspace)


def test_a_scope_of_another_repository_does_not_apply(workspace: Path, tmp_path: Path) -> None:
    """El alcance del repositorio no filtra un datos/ de otra carpeta (por ejemplo, una prueba)."""
    path = tmp_path / SCOPE_FILE
    path.parent.mkdir(parents=True)
    path.write_text('{"scope_id": "x", "protocols": ["OTRO"], "reason": "r", "acta": "a"}')
    sources, scoped = scoped_sources(workspace, tmp_path)
    assert scoped is None
    assert sources == discover(workspace)


def test_the_scope_of_the_protocol_keeps_the_whole_chain(workspace: Path, tmp_path: Path) -> None:
    sources, scoped = scoped_sources(workspace, repository(workspace, [PROTOCOL]))
    assert scoped is not None
    found = kinds(sources.items)
    assert set(found) >= CHAIN | {"case"}
    assert (found["training"], found["selection"], found["bundle"]) == (2, 1, 2)
    assert kinds(scoped.outside) == Counter()
    assert scoped.identity()["fuera"] == 0


def test_another_protocol_leaves_the_chain_outside(workspace: Path, tmp_path: Path) -> None:
    sources, scoped = scoped_sources(workspace, repository(workspace, ["OTRO_PROTOCOLO"]))
    assert scoped is not None
    assert set(kinds(sources.items)) == {"case"}
    outside = kinds(scoped.outside)
    assert set(outside) >= CHAIN
    assert len(sources.items) + len(scoped.outside) == len(discover(workspace).items)


@pytest.mark.parametrize(
    "content", ['{"schema_version": "1.0.0"}', "no es json", '{"protocols": []}']
)
def test_a_broken_scope_is_refused(tmp_path: Path, content: str) -> None:
    path = tmp_path / SCOPE_FILE
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    with pytest.raises(CargaError, match="alcance no es válido"):
        read_scope(tmp_path)


def test_what_cannot_be_read_stays_in_the_scope(workspace: Path, tmp_path: Path) -> None:
    broken = workspace / "derivados/conjuntos/SYNTHETIC_DEMO/20990101T000000Z_roto"
    broken.mkdir(parents=True)
    (broken / "manifiesto.json").write_text("{", encoding="utf-8")
    try:
        sources, _ = scoped_sources(workspace, repository(workspace, ["OTRO_PROTOCOLO"]))
        assert any(source.folder.endswith("_roto") for source in sources.of("dataset"))
    finally:
        (broken / "manifiesto.json").unlink()
        broken.rmdir()
