"""Seguridad y ensayos de daño del clasificador de planes (ADR13; ADR07, ADR08 y QA20).

Cada carpeta publicada se lee como no confiable:

- un archivo cambiado se nota por su huella (HASH_MISMATCH);
- un modelo cambiado **junto con su manifiesto** también: su identificador es la huella de su
  contenido y el lector la vuelve a calcular;
- un clasificador que no es el JSON nativo de XGBoost (otro formato o un pickle) se rechaza **sin
  cargarlo**: el pickle no se ejecuta;
- un clasificador con otras clases u otras entradas que las del modelo se rechaza antes de
  proponer;
- QA15: alterar una etiqueta que no es de entrenamiento no cambia el modelo.

Datos sintéticos, sin SUMO.
"""

import json
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import xgboost as xgb

from learning_tools import EAST, NORTH, NOW, plan_dataset
from semaforo.aprendizaje.plan_choice import (
    PLAN_BOOSTER_FILE,
    PlanChoiceConfig,
    TrainedPlanChoice,
    publish_plan_choice,
    read_plan_choice,
    train_plan_choice,
)
from semaforo.dominio.errors import ErrorCode
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.store import TrazabilidadError

GRID = [PlanChoiceConfig(config_id="plan-d2-n010", max_depth=2, n_estimators=10)]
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


def trained() -> TrainedPlanChoice:
    return train_plan_choice(plan_dataset(), {"commit": "abc"}, grid=GRID, clock=lambda: NOW)


# --- huellas e identificadores ------------------------------------------------------------------


def test_a_changed_classifier_is_detected(tmp_path: Path) -> None:
    folder = publish_plan_choice(tmp_path, trained(), clock=lambda: NOW).folder
    target = folder / PLAN_BOOSTER_FILE
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(TrazabilidadError) as caught:
        read_plan_choice(folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_a_model_changed_with_its_manifest_is_detected(tmp_path: Path) -> None:
    folder = publish_plan_choice(tmp_path, trained(), clock=lambda: NOW).folder

    def other_plan(content: dict[str, Any]) -> None:
        content["plans"][0] = [21.0, 39.0]

    forge(folder, "modelo.json", edit_json(other_plan))
    with pytest.raises(TrazabilidadError) as caught:
        read_plan_choice(folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_a_classifier_swapped_with_its_manifest_is_detected(tmp_path: Path) -> None:
    two_plans = plan_dataset(label=lambda north, east: NORTH if north > east else EAST)
    other = train_plan_choice(two_plans, {}, grid=GRID, clock=lambda: NOW).booster
    folder = publish_plan_choice(tmp_path, trained(), clock=lambda: NOW).folder
    forge(folder, PLAN_BOOSTER_FILE, lambda _data: other)
    with pytest.raises(TrazabilidadError):
        read_plan_choice(folder)


# --- formato del clasificador (ADR08) -----------------------------------------------------------


def test_a_classifier_in_another_xgboost_format_is_not_loaded() -> None:
    model = trained()
    booster = xgb.Booster(params={"nthread": 1})
    booster.load_model(bytearray(model.booster))  # pyright: ignore[reportUnknownMemberType]
    forged = TrainedPlanChoice(
        model.model, bytes(booster.save_raw("ubj")), model.cross_validation, model.record
    )
    with pytest.raises(TrazabilidadError, match="JSON nativo"):
        forged.predictor()


class _Payload:
    """Un pickle que, si se ejecutara, dejaría un archivo como prueba."""

    def __init__(self, marker: Path) -> None:
        self.marker = marker

    def __reduce__(self) -> tuple[Any, tuple[str, str]]:
        return (Path.write_text, (str(self.marker), "ejecutado"))  # pyright: ignore[reportReturnType]


def test_a_pickle_in_place_of_the_classifier_is_never_executed(tmp_path: Path) -> None:
    marker = tmp_path / "ejecutado.txt"
    model = trained()
    forged = TrainedPlanChoice(
        model.model, pickle.dumps(_Payload(marker)), model.cross_validation, model.record
    )
    with pytest.raises(TrazabilidadError, match="JSON nativo"):
        forged.predictor()
    assert not marker.exists()


def test_a_classifier_with_other_classes_is_refused_before_proposing() -> None:
    model = trained()
    content = json.loads(model.booster)
    content["learner"]["learner_model_param"]["num_class"] = "7"
    forged = TrainedPlanChoice(
        model.model, json.dumps(content).encode(), model.cross_validation, model.record
    )
    with pytest.raises(TrazabilidadError, match="una clase por plan"):
        forged.predictor()


# --- QA15: lo que no es de entrenamiento no entra ------------------------------------------------


def test_a_changed_validation_label_does_not_change_the_classifier() -> None:
    data = plan_dataset()
    rows = [
        row.model_copy(update={"targets": [45.0, 45.0]}) if row.assignment == "validation" else row
        for row in data.rows
    ]
    first = trained()
    second = train_plan_choice(
        data.model_copy(update={"rows": rows}), {"commit": "abc"}, grid=GRID, clock=lambda: NOW
    )
    assert first.booster == second.booster
    assert first.model == second.model
    assert [45.0, 45.0] not in second.model.plans
