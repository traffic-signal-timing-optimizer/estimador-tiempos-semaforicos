"""El modelo activo y la vuelta atrás (DEV21 F3; D5 de F0; QA31), sin SUMO.

- Activar verifica el paquete contra el caso vigente antes de cambiar el puntero; uno alterado,
  incompatible o fuera de ``derivados/paquetes/<caso>`` no se activa y el puntero no cambia.
- Volver atrás regresa al anterior; dos veces, al de antes. Si el anterior ya no es compatible, se
  detiene y el puntero queda como estaba.
- Cada cambio queda en el historial, que solo crece.
- La consulta usa el modelo activo cuando no se le pide otro; sin modelo activo, la mediana más
  reciente compatible, y lo dice. Un paquete activo que cambió detiene la consulta.
- Nada de esto toca los paquetes, las consultas ni las métricas publicadas.
"""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from learning_tools import case_dataset, demand_of
from scenario_tools import the_case
from semaforo.app.model_commands import activate_model, rollback_model, show_active
from semaforo.app.plan_commands import estimate_plan
from semaforo.aprendizaje.active_model import ACTIVE, HISTORY_FILE, POINTER_FILE, read_active
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.cli.main import main
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import DomainError, ErrorCode

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 21, 12, 0, 0, tzinfo=UTC)
BY = {"commit": "abc"}


def order_of(reverse: bool) -> AdjustOrder:
    case = the_case()
    variable = [slot.id for slot in case.slots if slot.kind == "variable"]
    return AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=variable[::-1] if reverse else variable,
        evidence=["prueba"],
    )


@pytest.fixture
def space(tmp_path: Path) -> dict[str, Any]:
    """``datos/`` con el caso y tres paquetes: dos compatibles y uno de otro orden de ajuste."""
    workspace = tmp_path / "datos"
    case_dir = workspace / "casos" / "demo"
    case_dir.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/case.json", case_dir / "case.json")
    (case_dir / "orden_de_ajuste.json").write_text(order_of(True).model_dump_json(), "utf-8")
    case = the_case()
    data = case_dataset()
    folders: list[Path] = []
    for index, order in enumerate((order_of(True), order_of(True), order_of(False))):
        moment = NOW + timedelta(minutes=index)
        training = publish_training(
            tmp_path / f"e{index}",
            train_median(data, BY, clock=lambda m=moment: m),
            clock=lambda m=moment: m,
        ).folder
        stored = publish_bundle(
            workspace, build_bundle(case, data, training, order), BY, clock=lambda m=moment: m
        )
        folders.append(stored.folder)
    return {"workspace": workspace, "case": case_dir / "case.json", "bundles": folders}


def snapshot(workspace: Path) -> list[tuple[str, int]]:
    """Todo lo publicado fuera del puntero, con su tamaño: no debe cambiar."""
    return sorted(
        (p.relative_to(workspace).as_posix(), p.stat().st_size)
        for p in workspace.rglob("*")
        if p.is_file() and ACTIVE not in p.relative_to(workspace).as_posix()
    )


def test_activate_then_switch_and_roll_back_twice(space: dict[str, Any]) -> None:
    workspace, case, (first, second, _) = space["workspace"], space["case"], space["bundles"]
    before = snapshot(workspace)
    one = activate_model(workspace, first, case)
    assert one.previous_bundle_folder is None and one.action == "activate"
    two = activate_model(workspace, second, case)
    assert two.previous_bundle_folder == one.bundle_folder
    back = rollback_model(workspace, case)
    assert (back.bundle_folder, back.previous_bundle_folder) == (
        one.bundle_folder,
        two.bundle_folder,
    )
    again = rollback_model(workspace, case)
    assert again.bundle_folder == two.bundle_folder
    history = (workspace / ACTIVE / "SYNTHETIC_DEMO" / HISTORY_FILE).read_text("utf-8")
    assert [json.loads(line)["action"] for line in history.splitlines()] == [
        "activate",
        "activate",
        "rollback",
        "rollback",
    ]
    assert snapshot(workspace) == before  # paquetes y lo publicado, intactos


def test_an_incompatible_bundle_is_not_activated_and_the_pointer_stays(
    space: dict[str, Any],
) -> None:
    workspace, case, (first, _, other) = space["workspace"], space["case"], space["bundles"]
    kept = activate_model(workspace, first, case)
    with pytest.raises(DomainError) as caught:
        activate_model(workspace, other, case)
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE
    assert read_active(workspace, the_case()) == kept


def test_an_altered_bundle_is_not_activated(space: dict[str, Any]) -> None:
    workspace, case, (first, _, _) = space["workspace"], space["case"], space["bundles"]
    target = first / "modelo.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(DomainError) as caught:
        activate_model(workspace, first, case)
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    assert read_active(workspace, the_case()) is None


def test_a_bundle_outside_the_published_bundles_is_not_activated(
    space: dict[str, Any], tmp_path: Path
) -> None:
    workspace, case, (first, _, _) = space["workspace"], space["case"], space["bundles"]
    copy = tmp_path / "fuera" / first.name
    shutil.copytree(first, copy)
    with pytest.raises(DomainError) as caught:
        activate_model(workspace, copy, case)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED


def test_a_rollback_to_a_bundle_that_is_no_longer_compatible_stops(
    space: dict[str, Any],
) -> None:
    """El anterior fue alterado: ya no se puede abrir y no se vuelve a él."""
    workspace, case, (first, second, _) = space["workspace"], space["case"], space["bundles"]
    activate_model(workspace, first, case)
    current = activate_model(workspace, second, case)
    previous = workspace / current.previous_bundle_folder  # type: ignore[operator]
    target = previous / "modelo.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")  # el anterior ya no se puede abrir
    with pytest.raises(DomainError) as caught:
        rollback_model(workspace, case)
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    assert read_active(workspace, the_case()) == current


def test_without_a_previous_model_there_is_nothing_to_roll_back_to(space: dict[str, Any]) -> None:
    workspace, case, (first, _, _) = space["workspace"], space["case"], space["bundles"]
    with pytest.raises(DomainError) as caught:
        rollback_model(workspace, case)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA
    activate_model(workspace, first, case)
    with pytest.raises(DomainError):
        rollback_model(workspace, case)


def request_file(tmp_path: Path, request_id: str) -> Path:
    data = json.loads((ROOT / "tests/fixtures/request.json").read_text(encoding="utf-8"))
    data["demand"] = [row.model_dump(mode="json") for row in demand_of(400.0, 775.0)]
    data["request_id"] = request_id
    path = tmp_path / f"{request_id}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_query_uses_the_active_model_and_falls_back_saying_so(
    space: dict[str, Any], tmp_path: Path
) -> None:
    workspace, case, (first, second, _) = space["workspace"], space["case"], space["bundles"]
    fallback = estimate_plan(workspace, request_file(tmp_path, "R1"), case, "active")
    assert fallback.model_source == "más reciente"
    assert fallback.bundle_folder.endswith(second.name)  # la mediana más reciente compatible
    activate_model(workspace, first, case)
    active = estimate_plan(workspace, request_file(tmp_path, "R2"), case, "active")
    assert active.model_source == "activo"
    assert active.bundle_folder.endswith(first.name)


def test_an_active_bundle_that_changed_stops_the_query(
    space: dict[str, Any], tmp_path: Path
) -> None:
    workspace, case, (first, _, _) = space["workspace"], space["case"], space["bundles"]
    activate_model(workspace, first, case)
    target = first / "modelo.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(DomainError) as caught:
        estimate_plan(workspace, request_file(tmp_path, "R3"), case, "active")
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    pointer, problem = show_active(workspace, case)
    assert pointer is not None and problem is not None and "HASH_MISMATCH" in problem


def test_a_damaged_pointer_is_not_trusted(space: dict[str, Any], tmp_path: Path) -> None:
    workspace, case, (first, _, _) = space["workspace"], space["case"], space["bundles"]
    activate_model(workspace, first, case)
    path = workspace / ACTIVE / "SYNTHETIC_DEMO" / POINTER_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["bundle_folder"] = "../../afuera"
    path.write_text(json.dumps(data), encoding="utf-8")
    _, problem = show_active(workspace, case)
    assert problem is not None and "PATH_NOT_ALLOWED" in problem
    with pytest.raises(DomainError) as caught:
        estimate_plan(workspace, request_file(tmp_path, "R4"), case, "active")
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED


def test_cli_activate_active_and_rollback(
    space: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, case, (first, second, _) = space["workspace"], space["case"], space["bundles"]
    args = ["--case", str(case), "--workspace", str(workspace)]
    assert main(["model", "active", *args]) == 0
    assert "No hay modelo activo" in capsys.readouterr().err
    assert main(["model", "activate", "--bundle", str(first), *args]) == 0
    assert "borrador" in capsys.readouterr().err
    assert main(["model", "activate", "--bundle", str(second), *args]) == 0
    assert main(["model", "rollback", *args]) == 0
    capsys.readouterr()
    assert main(["model", "active", *args]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["bundle_folder"].endswith(first.name)
    assert shown["problem"] is None


def test_after_the_case_changes_an_old_model_is_not_brought_back(space: dict[str, Any]) -> None:
    """QA31: si el caso cambió (aquí, su orden de ajuste), volver atrás a un paquete hecho con el
    orden anterior se rechaza y el puntero queda como estaba."""
    workspace, case, (first, second, _) = space["workspace"], space["case"], space["bundles"]
    activate_model(workspace, first, case)
    current = activate_model(workspace, second, case)
    (case.parent / "orden_de_ajuste.json").write_text(order_of(False).model_dump_json(), "utf-8")
    with pytest.raises(DomainError) as caught:
        rollback_model(workspace, case)
    assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE
    assert read_active(workspace, the_case()) == current
    _, problem = show_active(workspace, case)
    assert problem is not None and "MODEL_INCOMPATIBLE" in problem  # el activo tampoco sirve ya
