"""Armar, publicar, abrir y congelar el paquete del modelo (DEV17 F2; D2, D3 y D4 de F0; QA20).

Con datos sintéticos sobre el caso de ejemplo, sin SUMO:

- el paquete de la mediana y el de XGBoost se abren y proponen lo mismo que su entrenamiento;
- armar dos veces da los mismos bytes (todo menos ``manifiesto.json``, que lleva la fecha);
- el contrato del paquete es el de ``schemas/model_manifest.schema.json``;
- un paquete de otro caso, otras reglas u otro conjunto es incompatible;
- congelar exige el protocolo del conjunto congelado (ADR07).
"""

import json
from pathlib import Path

import pytest

from learning_tools import NOW, PROTOCOL, case_dataset, demand_of
from scenario_tools import the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import (
    DOMAIN_FILE,
    MODEL_MANIFEST_FILE,
    ModelManifest,
    PublishedBundle,
    build_bundle,
    freeze_bundle,
    publish_bundle,
    read_bundle,
)
from semaforo.aprendizaje.dataset import Dataset
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.protocol import Protocol

ROOT = Path(__file__).resolve().parents[2]
GRID = [XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")]
BY = {"commit": "abc", "python": "3.12.0", "os": "Prueba"}


def trainings(workspace: Path, data: Dataset) -> dict[str, Path]:
    median = train_median(data, {"commit": "abc"}, clock=lambda: NOW)
    boosted = train_xgboost(data, {"commit": "abc"}, grid=GRID, clock=lambda: NOW)
    return {
        "median": publish_training(workspace, median, clock=lambda: NOW).folder,
        "xgboost": publish_xgboost(workspace, boosted, clock=lambda: NOW).folder,
    }


@pytest.fixture(scope="module")
def setup(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Dataset, dict[str, Path]]:
    workspace = tmp_path_factory.mktemp("datos")
    data = case_dataset()
    return workspace, data, trainings(workspace, data)


def published(
    setup: tuple[Path, Dataset, dict[str, Path]], name: str, tmp_path: Path
) -> PublishedBundle:
    _, data, folders = setup
    return publish_bundle(tmp_path, build_bundle(the_case(), data, folders[name]), BY)


def protocol(status: str, protocol_id: str = PROTOCOL) -> Protocol:
    data = json.loads((ROOT / "tests/fixtures/protocol.json").read_text(encoding="utf-8"))
    return Protocol.model_validate({**data, "protocol_id": protocol_id, "status": status})


def other_case(**change: object) -> Case:
    return the_case().model_copy(update=change)


# --- armar y abrir ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "algorithm", "files"),
    [("median", "median", 3), ("xgboost", "xgboost_per_output", 5)],  # contrato, dominio, modelo
)
def test_a_bundle_opens_and_proposes_like_its_training(
    setup: tuple[Path, Dataset, dict[str, Path]],
    tmp_path: Path,
    name: str,
    algorithm: str,
    files: int,
) -> None:
    _, data, _ = setup
    bundle = published(setup, name, tmp_path)
    stored = read_bundle(bundle.folder, the_case())
    manifest = stored.bundle.manifest
    assert manifest.algorithm == algorithm
    assert manifest.status == "draft"
    assert manifest.model_id.startswith(f"bundle-{name}-")
    assert len(stored.manifest.files) == files
    assert manifest.feature_order == data.input_order
    assert manifest.training_partitions == ["train"]
    reference = published(setup, name, tmp_path / "otra").bundle
    for row in data.rows:
        assert stored.predict(row.features) == pytest.approx(stored.predictor.predict(row.features))
    assert stored.bundle.contents() == reference.contents()


def test_the_xgboost_bundle_proposes_exactly_what_its_training_proposed(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, data, _ = setup
    boosted = train_xgboost(data, {"commit": "abc"}, grid=GRID, clock=lambda: NOW).predictor()
    stored = read_bundle(published(setup, "xgboost", tmp_path).folder, the_case())
    for row in data.rows:
        assert stored.predict(row.features) == boosted.predict(row.features)


def test_building_twice_gives_the_same_bytes(
    setup: tuple[Path, Dataset, dict[str, Path]],
) -> None:
    _, data, folders = setup
    for folder in folders.values():
        first = build_bundle(the_case(), data, folder).contents()
        second = build_bundle(the_case(), data, folder).contents()
        assert first == second


def test_the_model_files_are_copied_byte_for_byte(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, _, folders = setup
    bundle = published(setup, "xgboost", tmp_path)
    for name, data in bundle.bundle.model_files.items():
        assert data == (folders["xgboost"] / name).read_bytes()


def test_the_contract_file_follows_the_schema(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    folder = published(setup, "median", tmp_path).folder
    content = json.loads((folder / MODEL_MANIFEST_FILE).read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "schemas/model_manifest.schema.json").read_text(encoding="utf-8"))
    assert set(content) == set(schema["properties"])
    assert ModelManifest.model_validate(content).model_id == content["model_id"]
    assert {a["path"] for a in content["artifacts"]} == {DOMAIN_FILE, "modelo.json"}


def test_the_environment_is_the_training_one(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    stored = read_bundle(published(setup, "xgboost", tmp_path).folder, the_case())
    assert stored.bundle.manifest.environment["commit"] == "abc"
    assert stored.bundle.manifest.environment["xgboost"]
    assert stored.manifest.packaged_by == BY


def test_the_bundle_checks_a_demand_and_warns(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    stored = read_bundle(published(setup, "median", tmp_path).folder, the_case())
    assert stored.check(the_case(), demand_of(300.0, 800.0)).learned
    low = stored.check(the_case(), demand_of(5.0, 5.0))
    assert not low.learned
    assert low.warning() is not None


# --- incompatibles (MODEL_INCOMPATIBLE) ---------------------------------------------------------


def test_a_training_of_another_dataset_is_incompatible(
    setup: tuple[Path, Dataset, dict[str, Path]],
) -> None:
    _, _, folders = setup
    with pytest.raises(DomainError) as caught:
        build_bundle(the_case(), case_dataset(train=8), folders["median"])
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE


@pytest.mark.parametrize(
    "change",
    [
        {"case_version": "9.9.9"},
        {"cycle_s": None},  # otras reglas de tiempos
    ],
    ids=["version-del-caso", "reglas"],
)
def test_a_bundle_does_not_open_for_another_case(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path, change: dict[str, object]
) -> None:
    folder = published(setup, "median", tmp_path).folder
    case = the_case()
    if "cycle_s" in change:
        cycle = case.cycle_s.model_copy(update={"max": case.cycle_s.max + 10.0})
        change = {"cycle_s": cycle}
    with pytest.raises(DomainError) as caught:
        read_bundle(folder, other_case(**change))
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE


# --- congelar (D3) ------------------------------------------------------------------------------


def test_freezing_needs_a_frozen_protocol(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, data, _ = setup
    stored = read_bundle(published(setup, "median", tmp_path).folder, the_case())
    with pytest.raises(DomainError) as caught:
        freeze_bundle(stored, data, protocol("draft"))
    assert caught.value.code == ErrorCode.PROTOCOL_NOT_FROZEN
    with pytest.raises(DomainError) as caught:
        freeze_bundle(stored, data, protocol("frozen", "OTRO"))
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE
    with pytest.raises(DomainError) as caught:
        freeze_bundle(stored, case_dataset(train=8), protocol("frozen"))
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE


def test_a_frozen_bundle_is_a_new_bundle_with_the_same_model(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, data, _ = setup
    draft = read_bundle(published(setup, "xgboost", tmp_path).folder, the_case())
    frozen = freeze_bundle(draft, data, protocol("frozen"))
    assert frozen.manifest.status == "frozen"
    assert frozen.manifest.model_id != draft.bundle.manifest.model_id
    assert frozen.model_files == draft.bundle.model_files
    assert frozen.domain == draft.bundle.domain
    opened = read_bundle(publish_bundle(tmp_path, frozen, BY).folder, the_case())
    assert opened.manifest.status == "frozen"
    with pytest.raises(DomainError) as caught:
        freeze_bundle(opened, data, protocol("frozen"))
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_publishing_never_overwrites(
    setup: tuple[Path, Dataset, dict[str, Path]], tmp_path: Path
) -> None:
    _, data, folders = setup
    bundle = build_bundle(the_case(), data, folders["median"])
    publish_bundle(tmp_path, bundle, BY, clock=lambda: NOW)
    with pytest.raises(DomainError) as caught:
        publish_bundle(tmp_path, bundle, BY, clock=lambda: NOW)
    assert caught.value.code == ErrorCode.RUN_EXISTS
