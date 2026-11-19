"""Ensayos de daño del paquete del modelo (DEV17 F2; QA20 y QA29; ADR08).

QA20: «Bundle con orden/reglas/hash alterados y pickle externo. Cargar cada paquete. Incompatible
bloqueado; no deserialización no confiable». Cada paquete se lee como no confiable:

- un archivo cambiado se nota por su huella;
- un archivo cambiado con **todas** las huellas rehechas (manifiesto, huella del paquete, lista del
  contrato e identificador del paquete) también se nota: el modelo, el dominio y el caso vigente
  tienen que decir lo mismo;
- un orden de entradas o unas reglas cambiados, aunque cuadren las huellas, son incompatibles;
- un regresor que no es el JSON nativo de XGBoost (UBJ o un pickle) no se carga: el pickle no se
  ejecuta;
- un archivo de más o de menos, o una ruta fuera de la carpeta, se rechaza.

Datos sintéticos, sin SUMO.
"""

import json
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import xgboost as xgb

from learning_tools import NOW, case_dataset
from scenario_tools import the_case
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle, read_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.store import TrazabilidadError

GRID = [XGBoostConfig(config_id="d2-n010-vector", max_depth=2, n_estimators=10, inputs="vector")]
MANIFEST = "manifiesto.json"
CONTRACT = "model_manifest.json"
DOMAIN = "dominio.json"
MODEL = "modelo.json"
Rejected = (TrazabilidadError, DomainError)


def _digest(fields: dict[str, Any]) -> str:
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(text.encode("utf-8"))


def bundle_folder(tmp_path: Path, algorithm: str) -> Path:
    data = case_dataset()
    if algorithm == "median":
        trained = train_median(data, {"commit": "abc"}, clock=lambda: NOW)
        training = publish_training(tmp_path / "e", trained, clock=lambda: NOW).folder
    else:
        boosted = train_xgboost(data, {"commit": "abc"}, grid=GRID, clock=lambda: NOW)
        training = publish_xgboost(tmp_path / "e", boosted, clock=lambda: NOW).folder
    bundle = build_bundle(the_case(), data, training)
    folder = publish_bundle(tmp_path / "p", bundle, {"commit": "abc"}).folder
    for path in folder.iterdir():
        path.chmod(0o644)
    return folder


def reforge(folder: Path, changes: dict[str, bytes], *, contract: bool = True) -> None:
    """Escribe ``changes`` y rehace todas las huellas para que cuadren.

    Con ``contract`` también rehace la lista de archivos y el identificador del contrato, como lo
    haría alguien que conoce el formato.
    """
    for name, data in changes.items():
        (folder / name).write_bytes(data)
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    if contract:
        content = json.loads((folder / CONTRACT).read_text(encoding="utf-8"))
        content["artifacts"] = [a for a in content["artifacts"] if (folder / a["path"]).exists()]
        for artifact in content["artifacts"]:
            artifact["sha256"] = sha256_bytes((folder / artifact["path"]).read_bytes())
        fields = {k: v for k, v in content.items() if k not in {"model_id", "schema_version"}}
        prefix = "median" if content["algorithm"] == "median" else "xgboost"
        content["model_id"] = f"bundle-{prefix}-{_digest(fields)[:16]}"
        (folder / CONTRACT).write_text(json.dumps(content, indent=2), encoding="utf-8")
        manifest["bundle_id"] = content["model_id"]
    names = [p.name for p in folder.iterdir() if p.name != MANIFEST]
    manifest["files"] = {n: sha256_bytes((folder / n).read_bytes()) for n in sorted(names)}
    manifest["package_sha256"] = _digest({"files": manifest["files"]})
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def edited(folder: Path, name: str, update: Callable[[dict[str, Any]], None]) -> bytes:
    content = json.loads((folder / name).read_text(encoding="utf-8"))
    update(content)
    return json.dumps(content, indent=2).encode()


def rejected(folder: Path) -> Exception:
    with pytest.raises(Rejected) as caught:
        read_bundle(folder, the_case())
    return caught.value


# --- huellas -------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", [CONTRACT, DOMAIN, MODEL])
def test_a_changed_byte_is_detected(tmp_path: Path, name: str) -> None:
    folder = bundle_folder(tmp_path, "median")
    read_bundle(folder, the_case())
    (folder / name).write_bytes((folder / name).read_bytes() + b" ")
    assert getattr(rejected(folder), "code", None) == ErrorCode.HASH_MISMATCH


def test_a_forged_package_hash_is_detected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    manifest["package_sha256"] = "0" * 64
    (folder / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    assert getattr(rejected(folder), "code", None) == ErrorCode.HASH_MISMATCH


def test_a_domain_changed_without_the_contract_is_detected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")

    def wider(content: dict[str, Any]) -> None:
        content["learned"][0]["max"] = 1e9

    reforge(folder, {DOMAIN: edited(folder, DOMAIN, wider)}, contract=False)
    assert getattr(rejected(folder), "code", None) == ErrorCode.HASH_MISMATCH


def test_a_contract_changed_without_its_id_is_detected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")

    def frozen(content: dict[str, Any]) -> None:
        content["status"] = "frozen"

    reforge(folder, {CONTRACT: edited(folder, CONTRACT, frozen)}, contract=False)
    assert getattr(rejected(folder), "code", None) == ErrorCode.HASH_MISMATCH


@pytest.mark.parametrize("algorithm", ["median", "xgboost"])
def test_a_model_changed_with_every_hash_redone_is_detected(tmp_path: Path, algorithm: str) -> None:
    folder = bundle_folder(tmp_path, algorithm)

    def nudge(content: dict[str, Any]) -> None:
        content["fixed_s"] = content["fixed_s"] + 1.0

    reforge(folder, {MODEL: edited(folder, MODEL, nudge)})
    assert getattr(rejected(folder), "code", None) == ErrorCode.HASH_MISMATCH


# --- orden y reglas (QA20: incompatible bloqueado) ----------------------------------------------


def test_a_reordered_input_list_is_blocked(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")

    def reorder(content: dict[str, Any]) -> None:
        content["feature_order"] = list(reversed(content["feature_order"]))

    reforge(folder, {CONTRACT: edited(folder, CONTRACT, reorder)})
    rejected(folder)


def test_other_rules_are_blocked(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")

    def rules(content: dict[str, Any]) -> None:
        content["rules_version"] = "0" * 64

    reforge(folder, {CONTRACT: edited(folder, CONTRACT, rules)})
    assert getattr(rejected(folder), "code", None) == ErrorCode.MODEL_INCOMPATIBLE


def test_a_domain_of_another_case_is_blocked(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")

    def limits(content: dict[str, Any]) -> None:
        content["case_limits"][0]["max_vph"] = 99999.0

    reforge(folder, {DOMAIN: edited(folder, DOMAIN, limits)})
    assert getattr(rejected(folder), "code", None) == ErrorCode.MODEL_INCOMPATIBLE


# --- formato de los regresores (ADR08) ----------------------------------------------------------


def _ubj(folder: Path) -> bytes:
    booster = xgb.Booster(params={"nthread": 1})
    booster.load_model(bytearray((folder / "xgb_s1.json").read_bytes()))  # pyright: ignore[reportUnknownMemberType]
    return bytes(booster.save_raw("ubj"))


class _Payload:
    """Un pickle que, si se ejecutara, dejaría un archivo como prueba."""

    def __init__(self, marker: Path) -> None:
        self.marker = marker

    def __reduce__(self) -> tuple[Any, tuple[str, str]]:
        return (Path.write_text, (str(self.marker), "ejecutado"))  # pyright: ignore[reportReturnType]


def _swap_booster(folder: Path, data: bytes) -> None:
    """Pone ``data`` como regresor de s1 y rehace también la huella y el id del modelo."""

    def point(content: dict[str, Any]) -> None:
        content["booster_sha256"]["s1"] = sha256_bytes(data)
        fields = {
            k: v for k, v in content.items() if k not in {"model_id", "schema_version", "algorithm"}
        }
        content["model_id"] = f"model-xgboost-{_digest(fields)[:16]}"

    reforge(folder, {"xgb_s1.json": data, MODEL: edited(folder, MODEL, point)})


def test_a_booster_in_another_xgboost_format_is_not_loaded(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "xgboost")
    _swap_booster(folder, _ubj(folder))
    with pytest.raises(TrazabilidadError, match="JSON nativo"):
        read_bundle(folder, the_case())


def test_a_pickle_in_a_bundle_is_never_executed(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "xgboost")
    marker = tmp_path / "ejecutado.txt"
    _swap_booster(folder, pickle.dumps(_Payload(marker)))
    with pytest.raises(TrazabilidadError, match="JSON nativo"):
        read_bundle(folder, the_case())
    assert not marker.exists()


# --- archivos de más o de menos y rutas ----------------------------------------------------------


def test_an_extra_file_is_rejected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")
    (folder / "extra.json").write_text("{}", encoding="utf-8")
    rejected(folder)


def test_an_extra_file_listed_in_the_manifest_is_rejected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")
    (folder / "extra.json").write_text("{}", encoding="utf-8")
    reforge(folder, {})
    rejected(folder)


def test_a_missing_booster_is_rejected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "xgboost")
    (folder / "xgb_s4.json").unlink()
    rejected(folder)
    reforge(folder, {})
    rejected(folder)


def test_a_manifest_naming_a_path_outside_the_folder_is_rejected(tmp_path: Path) -> None:
    folder = bundle_folder(tmp_path, "median")
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    manifest["files"]["../modelo.json"] = manifest["files"][MODEL]
    (folder / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    error = rejected(folder)
    assert getattr(error, "code", None) in {ErrorCode.PATH_NOT_ALLOWED, ErrorCode.INPUT_SCHEMA}
