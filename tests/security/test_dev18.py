"""Seguridad de la consulta local (DEV18 F5; QA21, QA22 y QA29), con datos sintéticos y sin SUMO.

La solicitud es lo único que llega de afuera. Se lee como no confiable:

- S1: lo que se muestra de una solicitud fuera de contrato (su ``request_id``, los campos y los
  mensajes) no lleva caracteres de control ni invisibles a la consola, ni textos enormes;
- un archivo enorme, anidado sin fin, con constantes que JSON no admite o con claves repetidas
  sale con 2, sin traza y sin publicar;
- una solicitud que dice ser de otro caso, con un caso que parece una ruta, se publica dentro de la
  carpeta del caso vigente;
- un ``request_id`` que parece una ruta no sale de la carpeta de consultas: el nombre de la carpeta
  lo da la huella;
- I1: una respuesta cuyo estado no cuadra con su plan (por ejemplo, rechazada pero con plan) no
  se lee, aunque todas las huellas se hayan rehecho;
- una consulta publicada alterada detiene la siguiente consulta (no se calla).
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from learning_tools import NOW, case_dataset, demand_of
from scenario_tools import the_case
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.caso.json_input import MAX_JSON_BYTES
from semaforo.cli.main import main
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.service import MAX_ECHO_CHARS, UNKNOWN_REQUEST
from semaforo.estimacion.store import QUERIES, QUERY_MANIFEST, RESPONSE_FILE, read_query
from semaforo.trazabilidad.hashing import sha256_bytes

ROOT = Path(__file__).resolve().parents[2]
BY = {"commit": "abc"}
ESC = chr(27)
BELL = chr(7)
RTL_OVERRIDE = chr(0x202E)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """``datos/`` con el caso, su orden de ajuste y un paquete de la mediana."""
    folder = tmp_path / "datos"
    case_dir = folder / "casos" / "demo"
    case_dir.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/case.json", case_dir / "case.json")
    case = the_case()
    order = AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=[slot.id for slot in case.slots if slot.kind == "variable"][::-1],
        evidence=["prueba"],
    )
    (case_dir / "orden_de_ajuste.json").write_text(order.model_dump_json(), encoding="utf-8")
    data = case_dataset()
    training = publish_training(
        tmp_path / "e", train_median(data, BY, clock=lambda: NOW), clock=lambda: NOW
    ).folder
    publish_bundle(folder, build_bundle(case, data, training, order), BY, clock=lambda: NOW)
    return folder


def valid_request(**change: object) -> dict[str, Any]:
    data = json.loads((ROOT / "tests/fixtures/request.json").read_text(encoding="utf-8"))
    data["demand"] = [row.model_dump(mode="json") for row in demand_of(400.0, 775.0)]
    return {**data, **change}


def write(tmp_path: Path, content: str | bytes, name: str = "solicitud.json") -> Path:
    path = tmp_path / name
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)
    return path


def run(
    capsys: pytest.CaptureFixture[str], workspace: Path, request: Path, *extra: str
) -> tuple[int, str, str]:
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
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def queries(workspace: Path) -> list[Path]:
    root = workspace / QUERIES
    return sorted(path for path in root.rglob("*") if path.is_dir()) if root.exists() else []


def no_hidden(text: str) -> bool:
    return not any(character in text for character in (ESC, BELL, RTL_OVERRIDE))


# --- S1: lo que se muestra de una solicitud fuera de contrato ------------------------------------


@pytest.mark.parametrize(
    "request_id",
    [
        f"REQ{ESC}[2J{ESC}[1;1H",
        f"REQ{BELL}",
        f"REQ{RTL_OVERRIDE}txt.exe",
        "R" * (MAX_ECHO_CHARS + 1),
    ],
)
def test_an_unsafe_request_id_is_not_echoed(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path, request_id: str
) -> None:
    data = valid_request(request_id=request_id)
    del data["demand"]
    code, out, err = run(capsys, workspace, write(tmp_path, json.dumps(data)))
    assert code == 2
    assert json.loads(out)["request_id"] == UNKNOWN_REQUEST
    assert no_hidden(out + err)
    assert len(err) < 20 * MAX_ECHO_CHARS
    assert queries(workspace) == []


def test_an_unsafe_field_name_is_shown_escaped(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    data = valid_request(**{f"x{ESC}[31m": 1, "y" * 10_000: 2})
    code, out, err = run(capsys, workspace, write(tmp_path, json.dumps(data)))
    assert code == 2
    fields = [error["field"] for error in json.loads(out)["errors"]]
    assert "x<U+001B>[31m" in fields
    assert all(len(field) <= MAX_ECHO_CHARS + 1 for field in fields)
    assert no_hidden(out + err)
    assert queries(workspace) == []


# --- archivos de solicitud dañinos ---------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        b"[" * 200_000 + b"]" * 200_000,
        b'{"request_id": NaN}',
        b'{"request_id": "a", "request_id": "b"}',
        b"\xff\xfe no es UTF-8",
        b'{"request_id": ' + b"9" * 5_000 + b"}",
        b" " * (MAX_JSON_BYTES + 1),
    ],
    ids=["anidado", "nan", "clave-repetida", "no-utf8", "entero-enorme", "demasiado-grande"],
)
def test_a_harmful_request_file_exits_2_without_publishing(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path, content: bytes
) -> None:
    code, _, err = run(capsys, workspace, write(tmp_path, content))
    assert code == 2
    assert "Traceback" not in err
    assert queries(workspace) == []


# --- rutas ----------------------------------------------------------------------------------------


def test_a_request_id_like_a_path_stays_in_the_queries_folder(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    data = valid_request(request_id="../../../fuera")
    code, _, _ = run(capsys, workspace, write(tmp_path, json.dumps(data)))
    assert code == 0
    (folder,) = [path for path in queries(workspace) if (path / RESPONSE_FILE).exists()]
    assert folder.parent == workspace / QUERIES / the_case().case_id
    assert not (tmp_path / "fuera").exists()


def test_a_request_of_a_case_like_a_path_is_published_under_the_current_case(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    data = valid_request(case_id="../../fuera")
    code, out, _ = run(capsys, workspace, write(tmp_path, json.dumps(data)))
    assert code == 0
    assert json.loads(out)["status"] == "invalid_input"
    (folder,) = [path for path in queries(workspace) if (path / RESPONSE_FILE).exists()]
    assert folder.parent == workspace / QUERIES / the_case().case_id


# --- alteraciones ---------------------------------------------------------------------------------


def reforge(folder: Path, change: dict[str, Any]) -> None:
    """Cambia la respuesta y su manifiesto y rehace las huellas, como un falsificador."""
    response_path, manifest_path = folder / RESPONSE_FILE, folder / QUERY_MANIFEST
    response = {**json.loads(response_path.read_text(encoding="utf-8")), **change}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["status"] = response["status"]
    for path, data in ((response_path, response), (manifest_path, manifest)):
        path.chmod(0o644)
        path.write_text(json.dumps(data), encoding="utf-8")
    manifest["files"][RESPONSE_FILE] = sha256_bytes(response_path.read_bytes())
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize(
    "change",
    [
        {"status": "rejected"},
        {"status": "out_of_domain"},
        {"status": "invalid_input", "plan": None},
        {"status": "accepted", "plan": None},
        {"status": "corrected", "original_variable_durations_s": None},
    ],
    ids=[
        "rechazada-con-plan",
        "fuera-con-plan",
        "invalida-con-propuesta",
        "sin-plan",
        "sin-original",
    ],
)
def test_a_forged_status_that_does_not_match_the_plan_is_not_read(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path, change: dict[str, Any]
) -> None:
    """I1: el estado y el plan se cambian juntos con las huellas rehechas; el lector lo nota."""
    assert run(capsys, workspace, write(tmp_path, json.dumps(valid_request())))[0] == 0
    (folder,) = [path for path in queries(workspace) if (path / RESPONSE_FILE).exists()]
    read_query(folder)
    reforge(folder, change)
    with pytest.raises(DomainError) as caught:
        read_query(folder)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_an_altered_published_query_stops_the_next_one(
    capsys: pytest.CaptureFixture[str], workspace: Path, tmp_path: Path
) -> None:
    assert run(capsys, workspace, write(tmp_path, json.dumps(valid_request())))[0] == 0
    (folder,) = [path for path in queries(workspace) if (path / RESPONSE_FILE).exists()]
    target = folder / RESPONSE_FILE
    target.chmod(0o644)
    target.write_bytes(target.read_bytes().replace(b'"status"', b'"status" ', 1))
    other = write(tmp_path, json.dumps(valid_request(request_id="REQ_OTRA")), "otra.json")
    code, _, err = run(capsys, workspace, other)
    assert code == 5
    assert "Traceback" not in err
    assert len([path for path in queries(workspace) if (path / RESPONSE_FILE).exists()]) == 1
