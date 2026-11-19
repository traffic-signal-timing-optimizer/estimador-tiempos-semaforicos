"""Seguridad y ensayos de daño del aprendizaje (DEV16 F5; ADR07, ADR08, QA15 y QA20 en lo que toca).

Cada carpeta publicada por DEV16 (conjunto, entrenamientos y selección) se lee como no confiable:

- un archivo cambiado se nota por su huella (HASH_MISMATCH);
- un archivo cambiado **junto con su manifiesto** también se nota: cada identificador es la huella
  de su propio contenido y el lector la vuelve a calcular;
- un regresor que no es el JSON nativo de XGBoost (otro formato de XGBoost o un pickle) se rechaza
  **sin cargarlo**: el pickle no se ejecuta;
- un manifiesto que nombra una ruta fuera de la carpeta se rechaza;
- la bitácora de la validación no puede apuntar fuera de su raíz ni ser de otra validación.

Datos sintéticos, sin SUMO.
"""

import json
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import xgboost as xgb

from learning_tools import NOW, synthetic_dataset
from semaforo.aprendizaje.boosting import (
    TrainedXGBoost,
    XGBoostConfig,
    publish_xgboost,
    read_xgboost,
    train_xgboost,
)
from semaforo.aprendizaje.dataset import publish_dataset, read_dataset
from semaforo.aprendizaje.train import publish_training, read_training, train_median
from semaforo.aprendizaje.validation_runs import open_journal as load_journal
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.store import TrazabilidadError

GRID = [XGBoostConfig(config_id="d2-n010-vector", max_depth=2, n_estimators=10, inputs="vector")]
MANIFEST = "manifiesto.json"


def forge(folder: Path, name: str, change: Callable[[bytes], bytes]) -> None:
    """Cambia ``name`` con ``change`` y rehace el manifiesto para que las huellas coincidan."""
    for path in folder.iterdir():
        path.chmod(0o644)
    target = folder / name
    data = change(target.read_bytes())
    target.write_bytes(data)
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    manifest["files"][name] = sha256_bytes(data)
    (folder / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")


def edit_json(update: Callable[[dict[str, Any]], None]) -> Callable[[bytes], bytes]:
    def change(data: bytes) -> bytes:
        content = json.loads(data)
        update(content)
        return json.dumps(content, indent=2).encode()

    return change


def trained() -> TrainedXGBoost:
    return train_xgboost(synthetic_dataset(), {"commit": "abc"}, grid=GRID, clock=lambda: NOW)


# --- identificadores que se vuelven a calcular --------------------------------------------------


def test_a_dataset_changed_with_its_manifest_is_detected(tmp_path: Path) -> None:
    published = publish_dataset(tmp_path, synthetic_dataset(), clock=lambda: NOW)
    read_dataset(published.folder)

    def nudge(content: dict[str, Any]) -> None:
        content["rows"][0]["targets"][0] += 5.0

    forge(published.folder, "conjunto.json", edit_json(nudge))
    with pytest.raises(TrazabilidadError) as caught:
        read_dataset(published.folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_a_median_changed_with_its_manifest_is_detected(tmp_path: Path) -> None:
    median = train_median(synthetic_dataset(), {}, clock=lambda: NOW)
    published = publish_training(tmp_path, median, clock=lambda: NOW)

    def nudge(content: dict[str, Any]) -> None:
        content["medians_s"][0] = 49.0

    forge(published.folder, "modelo.json", edit_json(nudge))
    with pytest.raises(TrazabilidadError) as caught:
        read_training(published.folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_an_xgboost_model_changed_with_its_manifest_is_detected(tmp_path: Path) -> None:
    published = publish_xgboost(tmp_path, trained(), clock=lambda: NOW)

    def more_inputs(content: dict[str, Any]) -> None:
        content["used_inputs"] = content["input_order"]

    forge(published.folder, "modelo.json", edit_json(more_inputs))
    with pytest.raises(TrazabilidadError) as caught:
        read_xgboost(published.folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_a_booster_swapped_with_its_manifest_is_detected(tmp_path: Path) -> None:
    other = train_xgboost(synthetic_dataset(train=8), {}, grid=GRID, clock=lambda: NOW).boosters[
        "xgb_s1.json"
    ]
    published = publish_xgboost(tmp_path, trained(), clock=lambda: NOW)
    forge(published.folder, "xgb_s1.json", lambda _data: other)
    with pytest.raises(TrazabilidadError):
        read_xgboost(published.folder)


# --- formato de los regresores (ADR08) ----------------------------------------------------------


def test_a_booster_in_another_xgboost_format_is_not_loaded() -> None:
    model = trained()
    booster = xgb.Booster(params={"nthread": 1})
    booster.load_model(bytearray(model.boosters["xgb_s1.json"]))  # pyright: ignore[reportUnknownMemberType]
    binary = bytes(booster.save_raw("ubj"))
    forged = TrainedXGBoost(
        model.model, {**model.boosters, "xgb_s1.json": binary}, model.cross_validation, model.record
    )
    with pytest.raises(TrazabilidadError, match="JSON nativo"):
        forged.predictor()


class _Payload:
    """Un pickle que, si se ejecutara, dejaría un archivo como prueba."""

    def __init__(self, marker: Path) -> None:
        self.marker = marker

    def __reduce__(self) -> tuple[Any, tuple[str, str]]:
        return (Path.write_text, (str(self.marker), "ejecutado"))  # pyright: ignore[reportReturnType]


def test_a_pickle_in_place_of_a_booster_is_never_executed(tmp_path: Path) -> None:
    marker = tmp_path / "ejecutado.txt"
    payload = pickle.dumps(_Payload(marker))
    model = trained()
    forged = TrainedXGBoost(
        model.model,
        {**model.boosters, "xgb_s1.json": payload},
        model.cross_validation,
        model.record,
    )
    with pytest.raises(TrazabilidadError, match="JSON nativo"):
        forged.predictor()
    assert not marker.exists()


# --- rutas ----------------------------------------------------------------------------------


def test_a_manifest_naming_a_path_outside_the_folder_is_rejected(tmp_path: Path) -> None:
    published = publish_dataset(tmp_path, synthetic_dataset(), clock=lambda: NOW)
    folder = published.folder
    for path in folder.iterdir():
        path.chmod(0o644)
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    manifest["files"]["../conjunto.json"] = manifest["files"]["conjunto.json"]
    (folder / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(TrazabilidadError) as caught:
        read_dataset(folder)
    assert caught.value.code in {ErrorCode.PATH_NOT_ALLOWED, ErrorCode.INPUT_SCHEMA}


@pytest.mark.parametrize(
    "folder", ["../fuera", "/absoluta", "a/../../b", "C:/otra", "a\\b"], ids=lambda f: f
)
def test_the_journal_cannot_point_outside_the_programs(tmp_path: Path, folder: str) -> None:
    journal = tmp_path / "bitacora.jsonl"
    identity = {"id": 1}
    lines = [
        {"type": "header", "identity": identity},
        {"type": "program", "key": "plan-x", "program_dir": folder},
    ]
    journal.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    with pytest.raises(DomainError, match="sale de su raíz"):
        load_journal(journal, identity)


def test_a_journal_of_another_validation_is_rejected(tmp_path: Path) -> None:
    journal = tmp_path / "bitacora.jsonl"
    load_journal(journal, {"id": 1})
    with pytest.raises(DomainError, match="otra validación"):
        load_journal(journal, {"id": 2})


def test_a_cut_last_line_of_the_journal_is_ignored(tmp_path: Path) -> None:
    journal = tmp_path / "bitacora.jsonl"
    load_journal(journal, {"id": 1})
    with journal.open("a", encoding="utf-8") as stream:
        stream.write('{"type": "seed", "rec')
    programs, records = load_journal(journal, {"id": 1})
    assert (programs, records) == ({}, {})
