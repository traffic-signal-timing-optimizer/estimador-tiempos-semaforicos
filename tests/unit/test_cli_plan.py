"""El comando ``plan estimate`` (DEV18 F3; D3, D4 y D6 de F0; QA21), con datos sintéticos.

- La salida estándar es la respuesta (contrato ``response`` v1.0.0) y la consulta queda publicada
  con su solicitud, su respuesta y su manifiesto.
- ``--model median`` (por defecto) usa el paquete más reciente **compatible**: se salta el armado
  sin el orden de ajuste (I3 de DEV17) y se detiene ante uno alterado.
- Un rechazo de dominio sale con 0 y se publica; una solicitud fuera de contrato sale con 2 y no se
  publica; un ``request_id`` repetido sale con 5; sin paquete compatible, 3.
- QA21: con SUMO inaccesible y un espía en lugar de procesos y simulaciones, la consulta válida y
  la fuera de dominio funcionan y el espía no recibe ninguna llamada.
"""

import json
import shutil
import subprocess
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from learning_tools import NOW, case_dataset, demand_of
from prepared_inputs import request_for
from scenario_tools import the_case
from semaforo.app.plan_commands import QUERIES, read_query
from semaforo.aprendizaje.boosting import XGBoostConfig, publish_xgboost, train_xgboost
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.cli.main import main
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.estimacion.response import PlanResponse
from semaforo.simulacion import runner
from semaforo.trazabilidad.fs import remove_tree

ROOT = Path(__file__).resolve().parents[2]
GRID = [XGBoostConfig(config_id="d2-n020-vector", max_depth=2, n_estimators=20, inputs="vector")]
BY = {"commit": "abc"}


def order_data() -> dict[str, Any]:
    case = the_case()
    slots = [slot.id for slot in case.slots if slot.kind == "variable"]
    order = AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=slots[::-1],
        evidence=["prueba"],
    )
    return order.model_dump(mode="json")


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """``datos/`` con el caso y su orden, un paquete de cada algoritmo y uno sin el orden (I3)."""
    folder = tmp_path / "datos"
    case_dir = folder / "casos" / "demo"
    case_dir.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/case.json", case_dir / "case.json")
    order = AdjustOrder.model_validate(order_data())
    (case_dir / "orden_de_ajuste.json").write_text(json.dumps(order_data()), encoding="utf-8")
    data = case_dataset()
    median = publish_training(
        tmp_path / "e", train_median(data, BY, clock=lambda: NOW), clock=lambda: NOW
    ).folder
    boosted = publish_xgboost(
        tmp_path / "e", train_xgboost(data, BY, grid=GRID, clock=lambda: NOW), clock=lambda: NOW
    ).folder
    case = the_case()
    publish_bundle(folder, build_bundle(case, data, median, order), BY, clock=lambda: NOW)
    publish_bundle(folder, build_bundle(case, data, boosted, order), BY, clock=lambda: NOW)
    later = NOW + timedelta(hours=1)  # el más reciente es el que no tiene el orden
    publish_bundle(folder, build_bundle(case, data, median), BY, clock=lambda: later)
    return folder


def request_file(tmp_path: Path, name: str = "solicitud.json", **change: object) -> Path:
    data = json.loads((ROOT / "tests/fixtures/request.json").read_text(encoding="utf-8"))
    data["demand"] = [row.model_dump(mode="json") for row in demand_of(400.0, 775.0)]
    path = tmp_path / name
    path.write_text(json.dumps({**data, **change}), encoding="utf-8")
    return path


def estimate(
    capsys: pytest.CaptureFixture[str], workspace: Path, request: Path, *extra: str
) -> tuple[int, dict[str, Any]]:
    code = main(
        [
            "plan",
            "estimate",
            "--request",
            str(request),
            "--case",
            str(workspace / "casos/demo/case.json"),
            *extra,
            "--workspace",
            str(workspace),
        ]
    )
    return code, json.loads(capsys.readouterr().out)


def queries(workspace: Path) -> list[Path]:
    root = workspace / QUERIES / "SYNTHETIC_DEMO"
    return sorted(root.iterdir()) if root.exists() else []


def bundle_folders(workspace: Path) -> list[Path]:
    return sorted((workspace / "derivados/paquetes/SYNTHETIC_DEMO").iterdir())


# --- consulta y publicación ----------------------------------------------------------------------


def test_a_query_answers_and_is_published(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    code, data = estimate(capsys, workspace, request_file(tmp_path))
    assert code == 0
    response = PlanResponse.model_validate(data)
    assert response.status in ("accepted", "corrected")
    assert response.model_id is not None
    assert response.model_id.startswith("bundle-median-")
    (folder,) = queries(workspace)
    stored = read_query(folder)
    assert stored.response == response
    assert stored.manifest.request_id == "REQ_DEMO_001"
    assert stored.manifest.order_source == "declared"
    assert stored.manifest.current_program is None
    assert {"python", "os"} <= set(stored.manifest.environment)
    assert sorted(p.name for p in folder.iterdir()) == [
        "manifiesto.json",
        "respuesta.json",
        "solicitud.json",
    ]


def test_the_default_skips_the_bundle_without_the_case_order(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    newest = bundle_folders(workspace)[-1]
    _, data = estimate(capsys, workspace, request_file(tmp_path))
    stored = read_query(queries(workspace)[0])
    assert stored.manifest.bundle_folder != newest.relative_to(workspace).as_posix()
    assert data["model_id"] == stored.manifest.bundle_id


def test_xgboost_by_name_and_a_bundle_by_folder(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    code, data = estimate(capsys, workspace, request_file(tmp_path), "--model", "xgboost")
    assert code == 0
    assert data["model_id"].startswith("bundle-xgboost-")
    folder = read_query(queries(workspace)[0]).manifest.bundle_folder
    second = request_file(tmp_path, "otra.json", request_id="REQ_DEMO_002")
    code, again = estimate(capsys, workspace, second, "--model", str(workspace / folder))
    assert code == 0
    assert again["model_id"] == data["model_id"]


def test_the_bundle_without_the_order_is_refused_by_folder(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    newest = bundle_folders(workspace)[-1]
    code, data = estimate(capsys, workspace, request_file(tmp_path), "--model", str(newest))
    assert code == 3
    assert data["code"] == "MODEL_INCOMPATIBLE"
    assert queries(workspace) == []


def test_without_a_compatible_bundle_the_exit_is_3(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    for folder in bundle_folders(workspace)[:-1]:
        remove_tree(folder)
    code, data = estimate(capsys, workspace, request_file(tmp_path))
    assert code == 3
    assert data["code"] == "MODEL_INCOMPATIBLE"


def test_an_altered_bundle_is_not_skipped(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    median = next(
        folder
        for folder in bundle_folders(workspace)[:-1]
        if json.loads((folder / "manifiesto.json").read_text(encoding="utf-8"))["algorithm"]
        == "median"
    )
    target = median / "dominio.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    code, data = estimate(capsys, workspace, request_file(tmp_path))
    assert code == 5
    assert data["code"] == "HASH_MISMATCH"


# --- estados y códigos de salida -----------------------------------------------------------------


def test_an_out_of_domain_demand_exits_0_and_is_published(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    data = json.loads(request_file(tmp_path).read_text(encoding="utf-8"))
    data["demand"][0]["flow_vph"] = 5000
    path = tmp_path / "fuera.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    code, response = estimate(capsys, workspace, path)
    assert code == 0
    assert response["status"] == "out_of_domain"
    assert read_query(queries(workspace)[0]).manifest.status == "out_of_domain"


def test_a_request_outside_its_contract_exits_2_and_is_not_published(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    code, response = estimate(capsys, workspace, request_file(tmp_path, origin="otro"))
    assert code == 2
    assert response["status"] == "invalid_input"
    assert queries(workspace) == []


def test_a_repeated_request_id_exits_5(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    path = request_file(tmp_path)
    assert estimate(capsys, workspace, path)[0] == 0
    code, data = estimate(capsys, workspace, path)
    assert code == 5
    assert data["code"] == "RUN_EXISTS"
    assert len(queries(workspace)) == 1


def test_an_altered_published_query_stops_the_next_one(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    assert estimate(capsys, workspace, request_file(tmp_path))[0] == 0
    response = queries(workspace)[0] / "respuesta.json"
    response.chmod(0o644)
    response.write_bytes(response.read_bytes() + b" ")
    second = request_file(tmp_path, "otra.json", request_id="REQ_DEMO_002")
    code, data = estimate(capsys, workspace, second)
    assert code == 5
    assert data["code"] == "HASH_MISMATCH"


def test_an_unreadable_request_exits_2(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    path = tmp_path / "rota.json"
    path.write_text("{no es json", encoding="utf-8")
    code, data = estimate(capsys, workspace, path)
    assert code == 2
    assert data["code"] == "INPUT_SCHEMA"


# --- plan vigente (D2) ---------------------------------------------------------------------------


def program_folder(tmp_path: Path) -> Path:
    request_for(tmp_path)
    (folder,) = (tmp_path / "programas" / "SYNTHETIC_DEMO").iterdir()
    return folder


def test_the_current_program_is_compared_and_recorded(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    program = program_folder(tmp_path)
    code, data = estimate(
        capsys,
        workspace,
        request_file(tmp_path),
        "--current-program",
        str(program),
        "--max-slot-change-s",
        "100",
        "--max-cycle-change-s",
        "100",
    )
    assert code == 0
    assert "MANTENER_PLAN_ACTUAL" in [error["code"] for error in data["errors"]]
    manifest = read_query(queries(workspace)[0]).manifest
    assert manifest.current_program == program.as_posix()
    assert manifest.keep_rule == {"max_slot_change_s": 100.0, "max_cycle_change_s": 100.0}


def test_an_altered_current_program_is_refused(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    program = program_folder(tmp_path)
    slots = program / "tramos.json"
    slots.chmod(0o644)
    slots.write_bytes(slots.read_bytes() + b" ")
    code, _ = estimate(capsys, workspace, request_file(tmp_path), "--current-program", str(program))
    assert code == 5


@pytest.mark.parametrize("value", ["-1", "nan", "inf", "x"])
def test_the_keep_limits_must_be_finite_and_non_negative(
    workspace: Path, tmp_path: Path, value: str
) -> None:
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "plan",
                "estimate",
                "--request",
                str(request_file(tmp_path)),
                "--case",
                str(workspace / "casos/demo/case.json"),
                "--max-slot-change-s",
                value,
            ]
        )
    assert caught.value.code == 2


# --- QA21: sin SUMO ------------------------------------------------------------------------------


@pytest.fixture
def no_sumo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[list[str]]:
    """SUMO inaccesible y un espía en lugar de procesos y simulaciones."""
    calls: list[str] = []

    def spy(name: str) -> object:
        def called(*args: object, **kwargs: object) -> object:
            del args, kwargs
            calls.append(name)
            raise AssertionError(f"la consulta llamó a {name}")

        return called

    monkeypatch.setenv("SUMO_HOME", str(tmp_path / "no-existe"))
    monkeypatch.setenv("PATH", str(tmp_path / "vacio"))
    monkeypatch.setattr(subprocess, "Popen", spy("subprocess.Popen"))
    monkeypatch.setattr(subprocess, "run", spy("subprocess.run"))
    monkeypatch.setattr(runner, "run_simulation", spy("run_simulation"))
    monkeypatch.setattr(runner, "find_sumo", spy("find_sumo"))
    monkeypatch.setattr(runner, "sumo_version", spy("sumo_version"))
    yield calls


def test_qa21_the_query_works_without_sumo(
    capsys: pytest.CaptureFixture[str],
    workspace: Path,
    tmp_path: Path,
    no_sumo: list[str],
) -> None:
    code, data = estimate(capsys, workspace, request_file(tmp_path))
    assert code == 0
    assert data["status"] in ("accepted", "corrected")
    data_out = json.loads(request_file(tmp_path, "fuera.json").read_text(encoding="utf-8"))
    data_out["request_id"] = "REQ_FUERA"
    data_out["demand"][1]["flow_vph"] = 5000
    path = tmp_path / "fuera.json"
    path.write_text(json.dumps(data_out), encoding="utf-8")
    code, typed = estimate(capsys, workspace, path, "--model", "xgboost")
    assert code == 0
    assert typed["status"] == "out_of_domain"
    assert typed["errors"][0]["code"] == "OUT_OF_DOMAIN"
    assert no_sumo == []
    assert len(queries(workspace)) == 2
