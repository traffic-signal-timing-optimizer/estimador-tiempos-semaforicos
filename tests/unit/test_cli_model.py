"""El grupo ``model`` de la CLI (DEV17 F3; D7 de F0; pendientes P2 y P3 de DEV16).

Recorre con datos sintéticos, sin SUMO, lo que DEV16 hizo con guiones:

- ``model train`` publica la mediana y XGBoost, con Python y el sistema operativo en el entorno;
- ``model package`` y ``model verify`` publican y abren el paquete;
- ``model freeze`` sale con 6 si el protocolo no está congelado y con 0 si lo está;
- un paquete alterado sale con 5;
- ``model select`` propone y, con la simulación reemplazada por una falsa, elige y publica.

Cada comando escribe un JSON con su ``exit_code`` en la salida estándar.
"""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from learning_tools import NOW, PROTOCOL, SEEDS, case_dataset, simulate
from semaforo.aprendizaje.dataset import publish_dataset
from semaforo.aprendizaje.model_selection import Proposal
from semaforo.cli.main import main
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, dict[str, Any]]:
    code = main(list(arguments))
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "datos"
    publish_dataset(folder, case_dataset(), clock=lambda: NOW)
    shutil.copy(FIXTURES / "case.json", tmp_path / "case.json")
    return folder


def dataset_folder(workspace: Path) -> str:
    (folder,) = (workspace / "derivados/conjuntos/SYNTHETIC_DEMO").iterdir()
    return str(folder)


def grid(tmp_path: Path) -> str:
    path = tmp_path / "grid.json"
    config = {"config_id": "d2-n010-vector", "max_depth": 2, "n_estimators": 10}
    path.write_text(json.dumps([{**config, "inputs": "vector"}]), encoding="utf-8")
    return str(path)


def train(capsys: pytest.CaptureFixture[str], workspace: Path, *extra: str) -> dict[str, Any]:
    code, data = run(
        capsys,
        "model",
        "train",
        "--dataset",
        dataset_folder(workspace),
        *extra,
        "--workspace",
        str(workspace),
    )
    assert code == 0, data
    return data


def package(capsys: pytest.CaptureFixture[str], workspace: Path, training: str) -> dict[str, Any]:
    code, data = run(
        capsys,
        "model",
        "package",
        "--dataset",
        dataset_folder(workspace),
        "--training",
        str(workspace / training),
        "--case",
        str(workspace.parent / "case.json"),
        "--workspace",
        str(workspace),
    )
    assert code == 0, data
    return data


def test_train_publishes_both_models_with_python_and_the_system(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    median = train(capsys, workspace, "--algorithm", "median")
    boosted = train(capsys, workspace, "--algorithm", "xgboost", "--config", grid(tmp_path))
    assert median["model_id"].startswith("model-median-")
    assert boosted["model_id"].startswith("model-xgboost-")
    assert boosted["configuration"]["config_id"] == "d2-n010-vector"
    for data in (median, boosted):
        assert data["status"] == "published"
        assert data["exit_code"] == 0
        assert data["environment"]["python"]
        assert data["environment"]["os"]
        assert (workspace / data["folder"] / "manifiesto.json").is_file()


def test_the_median_takes_no_configuration(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    code, data = run(
        capsys,
        "model",
        "train",
        "--dataset",
        dataset_folder(workspace),
        "--algorithm",
        "median",
        "--config",
        grid(tmp_path),
        "--workspace",
        str(workspace),
    )
    assert (code, data["code"]) == (2, "INPUT_SCHEMA")


def test_package_verify_and_freeze(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    trained = train(capsys, workspace, "--algorithm", "median")
    bundle = package(capsys, workspace, trained["folder"])
    assert bundle["bundle_status"] == "draft"
    assert bundle["model_id"] == trained["model_id"]
    case = str(tmp_path / "case.json")
    code, opened = run(
        capsys,
        "model",
        "verify",
        "--bundle",
        str(workspace / bundle["folder"]),
        "--case",
        case,
        "--workspace",
        str(workspace),
    )
    assert (code, opened["status"], opened["bundle_id"]) == (0, "valid", bundle["bundle_id"])
    protocol = json.loads((FIXTURES / "protocol.json").read_text(encoding="utf-8"))
    for status, expected in (("draft", 6), ("frozen", 0)):
        path = tmp_path / f"protocolo-{status}.json"
        path.write_text(json.dumps({**protocol, "protocol_id": PROTOCOL, "status": status}))
        code, data = run(
            capsys,
            "model",
            "freeze",
            "--bundle",
            str(workspace / bundle["folder"]),
            "--dataset",
            dataset_folder(workspace),
            "--protocol",
            str(path),
            "--case",
            case,
            "--workspace",
            str(workspace),
        )
        assert code == expected, data
    assert data["bundle_status"] == "frozen"
    assert data["bundle_id"] != bundle["bundle_id"]


def test_an_altered_bundle_exits_with_5(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    bundle = package(capsys, workspace, train(capsys, workspace, "--algorithm", "median")["folder"])
    domain = workspace / bundle["folder"] / "dominio.json"
    domain.chmod(0o644)
    domain.write_bytes(domain.read_bytes() + b" ")
    code, data = run(
        capsys,
        "model",
        "verify",
        "--bundle",
        str(workspace / bundle["folder"]),
        "--case",
        str(tmp_path / "case.json"),
        "--workspace",
        str(workspace),
    )
    assert (code, data["code"]) == (5, "HASH_MISMATCH")


# --- select ------------------------------------------------------------------------------------


def selection_config(tmp_path: Path, workspace: Path, trainings: dict[str, str]) -> str:
    case_dir = tmp_path / "caso"
    case_dir.mkdir()
    shutil.copy(FIXTURES / "case.json", case_dir / "case.json")
    program = tmp_path / "programa"
    program.mkdir()
    slots = {"slots": [{"id": "s1", "duration_s": 30.0}, {"id": "s4", "duration_s": 30.0}]}
    (program / "tramos.json").write_text(json.dumps(slots), encoding="utf-8")
    protocol = json.loads((FIXTURES / "protocol.json").read_text(encoding="utf-8"))
    (tmp_path / "protocolo.json").write_text(
        json.dumps({**protocol, "protocol_id": PROTOCOL}), encoding="utf-8"
    )
    config = {
        "case_dir": str(case_dir),
        "protocol": str(tmp_path / "protocolo.json"),
        "scenarios": str(tmp_path / "escenarios"),
        "routes": str(tmp_path / "rutas.json"),
        "vehicle_types": str(tmp_path / "tipos.json"),
        "current_program": str(program),
        "sumo_options": {"lateral-resolution": 0.8},
        "selection_rule": "selection-1.2.0",
        "candidates": {name: str(workspace / folder) for name, folder in trainings.items()},
        "journal": str(tmp_path / "bitacora.jsonl"),
    }
    path = tmp_path / "seleccion.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return str(path)


def test_select_proposes_and_then_publishes_with_fake_simulations(
    capsys: pytest.CaptureFixture[str],
    workspace: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trainings = {
        "median": train(capsys, workspace, "--algorithm", "median")["folder"],
        "xgboost": train(capsys, workspace, "--algorithm", "xgboost", "--config", grid(tmp_path))[
            "folder"
        ],
    }
    config = selection_config(tmp_path, workspace, trainings)
    base = ["model", "select", "--dataset", dataset_folder(workspace), "--config", config]
    code, proposals = run(capsys, *base, "--proposals-only", "--workspace", str(workspace))
    assert (code, proposals["status"], proposals["simulations"]) == (0, "proposals", 0)
    assert proposals["proposals"] == 4 * 3  # 4 escenarios de validación y 3 candidatos

    def fake(_setup: object, proposals: list[Proposal], *_a: object, **_k: object) -> object:
        return simulate(proposals, lambda p, s: 40.0 + (p.final_s or {}).get("s1", 0.0) + s % 3)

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
    code, selected = run(capsys, *base, "--workers", "1", "--workspace", str(workspace))
    assert code == 0, selected
    assert selected["status"] == "published"
    assert selected["winner"] in {"median", "xgboost"}
    assert (workspace / selected["folder"] / "seleccion.json").is_file()


def test_select_rejects_an_unknown_rule(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    trained = train(capsys, workspace, "--algorithm", "median")["folder"]
    path = Path(selection_config(tmp_path, workspace, {"median": trained}))
    config = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**config, "selection_rule": "inventada"}), encoding="utf-8")
    code, data = run(
        capsys,
        "model",
        "select",
        "--dataset",
        dataset_folder(workspace),
        "--config",
        str(path),
        "--workspace",
        str(workspace),
    )
    assert (code, data["code"], data["field"]) == (2, "INPUT_SCHEMA", "selection_rule")


@pytest.mark.parametrize("workers", ["0", "5", "x"])
def test_select_takes_one_to_four_workers(workers: str) -> None:
    with pytest.raises(SystemExit):
        main(["model", "select", "--dataset", "d", "--config", "c", "--workers", workers])
