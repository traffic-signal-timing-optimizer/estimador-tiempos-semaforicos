"""Las vistas de DEV21 F1: Construcción, Consulta y Resultados (D1 de F0; QA30), sin SUMO.

- Consulta: cada estado se dice con símbolo y texto, con su motivo; nunca muestra una demora; todo
  texto se escapa; solo se hace de una consulta publicada, y una alterada no se muestra.
- Construcción: cada fase dice si está hecha, si falta o si tiene problemas; una carpeta alterada
  aparece con su código, no se esconde; los insumos del manifiesto se escapan.
- Resultados: empieza con su estado, trae la cobertura de las consultas (I10) con sus
  denominadores y las limitaciones que salen de los datos.
"""

import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from comparison_tools import INJECTED, NOW, publish_comparison
from semaforo.app.evaluate_commands import read_comparison
from semaforo.app.evaluate_report import query_coverage, render_comparison
from semaforo.app.report_build import collect_build
from semaforo.app.report_build_view import phase_state, render_build
from semaforo.app.report_commands import report_build, report_query
from semaforo.app.report_query_view import NO_DELAY, STATES, render_query
from semaforo.cli.main import main
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.response import PlanResponse
from semaforo.estimacion.store import QueryContext, publish_query, read_query

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures"
CASE_ID = "SYNTHETIC_DEMO"
CONTEXT = QueryContext(
    bundle_id="MODEL_DEMO_NOT_TRAINED",
    bundle_folder="derivados/paquetes/demo/x",
    package_sha256="c" * 64,
    order_source="caso",
    current_program=None,
    keep_rule={"max_slot_change_s": 0.0},
    environment={"commit": "abc"},
)


def response_data(status: str, **changes: object) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "response.json").read_text(encoding="utf-8"))
    data["case_id"] = CASE_ID
    data["status"] = status
    if status in {"rejected", "failed", "invalid_input", "out_of_domain"}:
        data["plan"] = None
    if status in {"invalid_input", "out_of_domain"}:
        data["original_variable_durations_s"] = None
    if status != "accepted":
        data["errors"] = [{"code": "R1", "field": "s1", "message": "no cumple"}]
    data.update(changes)
    return data


def publish(
    workspace: Path, status: str, request_id: str = "REQ_DEMO_001", **changes: object
) -> Path:
    request: dict[str, Any] = json.loads((FIXTURES / "request.json").read_text(encoding="utf-8"))
    request["request_id"] = request_id
    request["case_id"] = CASE_ID
    response = PlanResponse.model_validate(
        response_data(status, request_id=request_id, **changes), strict=False
    )
    return publish_query(workspace, request, response, CONTEXT, clock=lambda: NOW)


# --- Consulta ------------------------------------------------------------------------------------


@pytest.mark.parametrize("state", list(STATES))
def test_each_query_state_is_said_in_words_and_never_shows_a_delay(
    tmp_path: Path, state: str
) -> None:
    html = render_query(read_query(publish(tmp_path, state)), NOW)
    tone, label, meaning = STATES[state]  # type: ignore[index]
    assert f'class="estado {tone}"' in html
    assert label in html
    assert meaning.split(":")[0] in html
    assert NO_DELAY.split(":")[0] in html
    assert "s/veh" not in html
    if state != "accepted":
        assert "no cumple" in html  # el motivo


def test_the_query_page_shows_the_original_and_the_final_plan(tmp_path: Path) -> None:
    folder = publish(
        tmp_path,
        "corrected",
        original_variable_durations_s={"s1": 33.4, "s4": 22.0},
    )
    html = render_query(read_query(folder), NOW)
    assert "33,4" in html and ">30<" in html and "-3,4 s" in html  # s1: propuesta, final, cambio
    assert ">ninguno<" in html  # s4 no cambió
    assert "fijo del cruce" in html  # los ámbares los pone el caso
    assert "Ciclo: 60 s." in html
    assert "genere el informe con --case" in html  # sin el caso, lo dice


def write_names(case_dir: Path, **changes: object) -> None:
    names: dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": CASE_ID,
        "case_version": "1.0.0",
        "intersection": "Calle Norte con Calle Este",
        "local_time": {"label": "hora local", "utc_offset_h": -5},
        "approaches": {"N": "Calle Norte, hacia el sur", "E": "Calle Este, hacia el oeste"},
        "green_groups": {"NS": "Calle Norte", "EW": "Calle Este"},
        "vehicle_classes": {"car": "Autos", "bus": "Buses"},
    }
    names.update(changes)
    (case_dir / "nombres.json").write_text(json.dumps(names), encoding="utf-8")


def test_with_the_case_the_page_says_what_happens_in_each_slot_in_plain_words(
    tmp_path: Path,
) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    write_names(case_path.parent)
    folder = publish(
        workspace, "corrected", errors=[], original_variable_durations_s={"s1": 29.6, "s4": 22.3}
    )
    result = report_query(workspace, folder, NOW, case_path=case_path)
    html = (workspace / result.index).read_text(encoding="utf-8")
    assert "Plan de semáforo sugerido: Calle Norte con Calle Este" in html
    assert "redondearon cada tramo" in html  # el motivo de «Corregida», sin contradecirse
    assert "Sin avisos ni reglas incumplidas" not in html
    assert "Verde para Calle Norte" in html and "Ámbar para Calle Norte" in html
    assert "Todo en rojo" in html
    # Calle Norte: verde 30, ámbar 3 y rojo 60 - 30 - 3 = 27
    assert '<td class="num">30</td><td class="num">3</td><td class="num">27</td>' in html
    assert "Calle Norte, hacia el sur" in html and "Autos (%)" in html
    assert "(hora local)" in html and "UTC" not in html
    assert "Tiempo de cálculo" in html and "Costo" not in html
    assert "s/veh" not in html


def test_a_case_or_names_of_another_case_are_refused(tmp_path: Path) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    folder = publish(workspace, "accepted")
    write_names(case_path.parent, case_id="OTRO")
    with pytest.raises(DomainError) as caught:
        report_query(workspace, folder, NOW, case_path=case_path)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA
    assert not (workspace / "reportes").exists()


def test_hostile_text_in_a_query_is_shown_as_text(tmp_path: Path) -> None:
    folder = publish(
        tmp_path,
        "corrected",
        errors=[{"code": "R1", "field": INJECTED, "message": INJECTED}],
    )
    stored = read_query(folder)
    request: dict[str, object] = {
        "demand": [{"movement_id": INJECTED, "flow_vph": INJECTED, "composition": {}}]
    }
    html = render_query(type(stored)(stored.folder, stored.manifest, request, stored.response), NOW)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_a_request_without_demand_is_still_shown(tmp_path: Path) -> None:
    stored = read_query(publish(tmp_path, "invalid_input"))
    html = render_query(
        type(stored)(stored.folder, stored.manifest, "no es un objeto", stored.response), NOW
    )
    assert "no trae una demanda que se pueda mostrar" in html
    assert "no hay propuesta ni plan" in html.lower()


def test_the_query_view_is_only_of_a_published_query(tmp_path: Path) -> None:
    folder = publish(tmp_path / "otro", "accepted")  # huellas en orden, fuera de datos
    workspace = tmp_path / "datos"
    workspace.mkdir()
    with pytest.raises(DomainError) as caught:
        report_query(workspace, folder, NOW)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED
    assert not (workspace / "reportes").exists()


def test_an_altered_query_is_not_shown(tmp_path: Path) -> None:
    folder = publish(tmp_path, "accepted")
    target = folder / "respuesta.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(DomainError) as caught:
        report_query(tmp_path, folder, NOW)
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    assert not (tmp_path / "reportes").exists()


def test_cli_query_view_publishes_and_reports_its_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = publish(tmp_path, "corrected")
    code = main(["report", "query", "--query", str(folder), "--workspace", str(tmp_path)])
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["kind"] == "consulta"
    assert result["state"] == "Corregida"
    assert (tmp_path / result["index"]).is_file()


def test_cli_query_view_outside_the_queries_exits_with_its_code(tmp_path: Path) -> None:
    folder = publish(tmp_path / "otro", "accepted")
    code = main(["report", "query", "--query", str(folder), "--workspace", str(tmp_path)])
    assert code != 0


# --- Construcción --------------------------------------------------------------------------------


def workspace_with_case(tmp_path: Path) -> tuple[Path, Path]:
    case_dir = tmp_path / "casos" / "demo"
    case_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "case.json", case_dir / "case.json")
    return tmp_path, case_dir / "case.json"


def test_an_empty_build_says_what_is_missing(tmp_path: Path) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    case, phases = collect_build(workspace, case_path)
    assert [phase_state(p)[0] for p in phases] == ["none"] * len(phases)
    html = render_build(case, phases, NOW)
    assert html.count("Todavía no hay nada publicado") == 2 * len(phases)  # resumen y sección


def test_a_published_folder_is_verified_and_an_altered_one_is_shown_with_its_code(
    tmp_path: Path,
) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    good = publish(workspace, "accepted", "REQ-1")
    bad = publish(workspace, "corrected", "REQ-2")
    target = bad / "solicitud.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    case, phases = collect_build(workspace, case_path)
    queries = next(p for p in phases if p.key == "consultas")
    by_name = {f.name: f for f in queries.folders}
    assert by_name[good.name].verified
    assert by_name[good.name].own_status == "accepted"
    assert not by_name[bad.name].verified
    assert by_name[bad.name].problem_code == "HASH_MISMATCH"
    assert phase_state(queries)[0] == "warn"
    html = render_build(case, phases, NOW)
    assert "No verificada (HASH_MISMATCH)" in html
    assert "Verificada" in html


def test_hostile_inputs_in_a_manifest_are_shown_as_text(tmp_path: Path) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    folder = workspace / "derivados/conjuntos/SYNTHETIC_DEMO/20261120T000000Z_x"
    folder.mkdir(parents=True)
    (folder / "manifiesto.json").write_text(
        json.dumps({"created_at": INJECTED, "dataset_id": INJECTED, "files": {}}), "utf-8"
    )
    case, phases = collect_build(workspace, case_path)
    html = render_build(case, phases, NOW)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_a_manifest_that_is_not_json_is_shown_not_hidden(tmp_path: Path) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    folder = workspace / "derivados/paquetes/SYNTHETIC_DEMO/20261120T000000Z_x"
    folder.mkdir(parents=True)
    (folder / "manifiesto.json").write_text("{no es json", "utf-8")
    _, phases = collect_build(workspace, case_path)
    bundles = next(p for p in phases if p.key == "paquete")
    assert [(f.verified, f.problem_code) for f in bundles.folders] == [(False, "INPUT_SCHEMA")]
    assert phase_state(bundles)[0] == "bad"


def test_report_build_publishes_without_touching_the_derived_data(tmp_path: Path) -> None:
    workspace, case_path = workspace_with_case(tmp_path)
    publish(workspace, "accepted", "REQ-1")
    before = sorted(p.as_posix() for p in (workspace / "derivados").rglob("*"))
    result = report_build(workspace, case_path, NOW)
    assert result.kind == "construccion"
    assert "Consultas" not in result.state.split("sin terminar:")[-1].split(";")[0]
    assert (workspace / result.index).is_file()
    assert sorted(p.as_posix() for p in (workspace / "derivados").rglob("*")) == before


# --- Resultados ----------------------------------------------------------------------------------


def test_results_start_with_their_state_and_show_coverage_and_limitations(tmp_path: Path) -> None:
    stored = read_comparison(publish_comparison(tmp_path))
    coverage = query_coverage(tmp_path, stored)
    assert coverage == {"model": {"unreadable": 1}}  # la consulta de la prueba no existe: se cuenta
    html = render_comparison(stored, NOW, coverage)
    assert "Comparación de desarrollo (no es la prueba final)" in html
    assert "1 corrida(s) fallida(s) o faltante(s)" in html
    assert "Cobertura de las consultas (I10)" in html
    assert "No se pudieron leer" in html
    assert "No es la prueba final y no responde la pregunta de la tesis" in html
    assert "Webster no aplica en 1 de 1 escenario(s)" in html
    assert "Los datos son sintéticos" in html


def test_coverage_counts_each_state_with_its_denominators(tmp_path: Path) -> None:
    stored = read_comparison(publish_comparison(tmp_path))
    coverage = {
        "model": Counter({"accepted": 7, "corrected": 1, "rejected": 1, "out_of_domain": 1})
    }
    html = render_comparison(stored, NOW, coverage)
    assert "7 de 9" in html  # factibles tal como salieron: aceptadas / producidas
    assert "8 de 9" in html  # válidas después de corregir / producidas; y cobertura 8 de 9
