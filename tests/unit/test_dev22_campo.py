"""DEV22: control, días, plan observado, medidas y trazabilidad, sin datos reales.

Todo con números inventados y la réplica del caso. Comprueba las propuestas por defecto que el PO
pidió usar mientras no haya videos (10 % de control con mínimo 2, 1 de cada 3 días a
comprobación por tipo de día) y el candado que impide usar un día en ajuste y en comprobación.
"""

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from tests.dev22_tools import copy_case, pair_rows, write_pairs

from semaforo.app.data_commands import prepare_data
from semaforo.app.field_commands import (
    draw_control_periods,
    freeze_days,
    measure_report,
    observed_plan_report,
    propose_day_split,
    read_day_assignment,
)
from semaforo.app.video_commands import inventory_videos
from semaforo.cli.main import main
from semaforo.datos.field_design import (
    assignment_issues,
    draw_control,
    propose_days,
    require_group,
)
from semaforo.datos.importer import CountImportError
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.store import TrazabilidadError

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
MON, TUE, WED, THU, FRI = (date(2026, 11, d) for d in (2, 3, 4, 5, 6))
SAT, SUN = date(2026, 11, 7), date(2026, 11, 8)


# --- control (D5) --------------------------------------------------------------------------------


def test_control_draw_is_repeatable_and_has_its_minimum() -> None:
    periods = [f"P{i:02d}" for i in range(40)]
    first = draw_control(periods, seed=7)
    assert first == draw_control(list(reversed(periods)), seed=7)  # el orden de entrada no importa
    assert len(first) == 4  # 10 % de 40
    assert len(draw_control(periods[:5], seed=7)) == 2  # mínimo 2
    assert len(draw_control(periods[:1], seed=7)) == 1  # sin pasar de N
    assert draw_control([], seed=7) == ()
    assert draw_control(periods, seed=8) != first
    with pytest.raises(DomainError):
        draw_control(periods, seed=1, fraction=0)


# --- días (D8) -----------------------------------------------------------------------------------


def test_day_proposal_keeps_weekday_and_weekend_in_both_groups() -> None:
    days = {d: 900.0 for d in (MON, TUE, WED, THU, FRI, SAT, SUN)}
    proposal = propose_days(days, seed=3)
    groups = {p.day: p.group for p in proposal.days}
    weekdays = [groups[d] for d in (MON, TUE, WED, THU, FRI)]
    weekend = [groups[d] for d in (SAT, SUN)]
    assert weekdays.count("comprobacion") == 2  # round(5/3)
    assert sorted(weekend) == ["ajuste", "comprobacion"]
    assert proposal.warnings == ()
    assert propose_days(days, seed=3) == proposal


def test_a_single_day_of_a_kind_goes_to_calibration_with_a_warning() -> None:
    proposal = propose_days({MON: 900.0, TUE: 900.0, SAT: 600.0}, seed=1)
    groups = {p.day: p.group for p in proposal.days}
    assert groups[SAT] == "ajuste"
    assert sorted([groups[MON], groups[TUE]]) == ["ajuste", "comprobacion"]
    assert any("fin de semana" in w for w in proposal.warnings)
    only = propose_days({MON: 900.0}, seed=1)
    assert any("ningún día va a comprobación" in w for w in only.warnings)


def test_the_lock_rejects_a_day_in_both_groups() -> None:
    issues = assignment_issues(
        [MON, TUE, WED],
        [(MON, "ajuste"), (TUE, "comprobacion"), (MON, "comprobacion"), (THU, "ajuste")],
    )
    text = " | ".join(issues)
    assert "2026-11-02 aparece dos veces" in text
    assert "2026-11-05 no está en el inventario" in text
    assert "2026-11-04 está en el inventario y no tiene grupo" in text
    assert assignment_issues([MON, TUE], [(MON, "ajuste"), (TUE, "ajuste")]) == [
        "ningún día va a comprobacion"
    ]
    assert any("no es «ajuste»" in i for i in assignment_issues([MON], [(MON, "prueba")]))


def test_require_group_is_the_lock_for_calibration() -> None:
    groups = {MON: "ajuste", TUE: "comprobacion"}
    require_group(groups, [MON], "ajuste")
    with pytest.raises(DomainError) as caught:
        require_group(groups, [MON, TUE, WED], "ajuste")
    assert caught.value.code is ErrorCode.SPLIT_LEAKAGE
    assert "2026-11-03, 2026-11-04" in caught.value.message


# --- inventario de prueba ------------------------------------------------------------------------

INVENTORY_HEADER = (
    "video_id;archivo;fecha;hora_inicio;hora_fin;Javier Prado de este a oeste;"
    "Javier Prado de oeste a este;Los Frutales de norte a sur;Los Frutales de sur a norte;"
    "semáforo visible"
)


def _published_inventory(tmp_path: Path, case: Path, days: list[date]) -> Path:
    videos = tmp_path / "fuera" / "videos"
    videos.mkdir(parents=True)
    rows = [INVENTORY_HEADER]
    for index, day in enumerate(days, start=1):
        (videos / f"v{index}.mp4").write_bytes(f"video {index}".encode())
        rows.append(f"V{index:02d};v{index}.mp4;{day.isoformat()};07:30:00;08:30:00;sí;sí;sí;sí;sí")
    sheet = tmp_path / "inventario.csv"
    sheet.write_text("\n".join(rows) + "\n", encoding="utf-8-sig")
    result = inventory_videos(tmp_path / "ws", case, sheet, videos, NOW)
    return tmp_path / "ws" / result.folder


def test_days_are_proposed_frozen_and_read_back(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    inventory = _published_inventory(tmp_path, case, [MON, TUE, WED, SAT, SUN])
    workspace = tmp_path / "ws"
    proposal = propose_day_split(workspace, inventory, seed=11, now=NOW)
    assert proposal.kind == "dias_propuesta"
    frozen = freeze_days(
        workspace,
        inventory,
        approved_by="PO",
        proposal_folder=workspace / proposal.folder,
        now=datetime(2026, 11, 21, 12, 1, tzinfo=UTC),
    )
    groups = read_day_assignment(workspace / frozen.folder)
    assert set(groups) == {MON, TUE, WED, SAT, SUN}
    assert frozen.summary == proposal.summary
    with pytest.raises(DomainError) as caught:
        require_group(groups, [d for d, g in groups.items() if g == "comprobacion"], "ajuste")
    assert caught.value.code is ErrorCode.SPLIT_LEAKAGE
    with pytest.raises(DomainError):
        read_day_assignment(workspace / proposal.folder)  # una propuesta no es un reparto


def test_a_corrected_csv_can_be_frozen_but_not_with_a_day_twice(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    inventory = _published_inventory(tmp_path, case, [MON, TUE, WED])
    workspace = tmp_path / "ws"
    good = tmp_path / "reparto.csv"
    good.write_text("fecha;grupo\n2026-11-02;ajuste\n2026-11-03;ajuste\n2026-11-04;comprobacion\n")
    frozen = freeze_days(workspace, inventory, approved_by="PO", assignment_csv=good, now=NOW)
    assert read_day_assignment(workspace / frozen.folder)[WED] == "comprobacion"
    bad = tmp_path / "malo.csv"
    bad.write_text(
        "fecha,grupo\n2026-11-02,ajuste\n2026-11-02,comprobacion\n2026-11-03,ajuste\n2026-11-04,ajuste\n"
    )
    with pytest.raises(DomainError) as caught:
        freeze_days(workspace, inventory, approved_by="PO", assignment_csv=bad, now=NOW)
    assert "aparece dos veces" in caught.value.message
    with pytest.raises(DomainError):
        freeze_days(workspace, inventory, approved_by=" ", assignment_csv=good, now=NOW)
    with pytest.raises(DomainError):
        freeze_days(workspace, inventory, approved_by="PO", now=NOW)


def test_a_tampered_proposal_is_not_frozen(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    inventory = _published_inventory(tmp_path, case, [MON, TUE, WED])
    workspace = tmp_path / "ws"
    proposal = workspace / propose_day_split(workspace, inventory, seed=1, now=NOW).folder
    target = proposal / "propuesta.json"
    target.chmod(0o644)
    target.write_text(
        target.read_text(encoding="utf-8").replace("ajuste", "comprobacion"), encoding="utf-8"
    )
    with pytest.raises(TrazabilidadError) as caught:
        freeze_days(workspace, inventory, approved_by="PO", proposal_folder=proposal, now=NOW)
    assert caught.value.code is ErrorCode.HASH_MISMATCH


# --- control publicado y trazabilidad ------------------------------------------------------------


def test_control_is_drawn_from_published_counts(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    windows = [
        (f"2026-11-02T{h:02d}:{m:02d}:00-05:00", f"2026-11-02T{h2:02d}:{m2:02d}:00-05:00")
        for h, m, h2, m2 in [(7, 30, 7, 45), (7, 45, 8, 0), (8, 0, 8, 15), (8, 15, 8, 30)]
    ]
    rows = [row for i, w in enumerate(windows) for row in pair_rows(f"V01-{i}", "V01", w)]
    counts = write_pairs(tmp_path / "aforos.csv", rows)
    published = prepare_data(tmp_path / "ws", case, counts, NOW, counted_by="Cristian Rojas")
    folder = tmp_path / "ws" / published.folder
    manifest = json.loads((folder / "manifiesto.json").read_text(encoding="utf-8"))
    assert manifest["counted_by"] == "Cristian Rojas"
    result = draw_control_periods(tmp_path / "ws", folder, seed=5, now=NOW)
    assert result.summary["candidates"] == 4
    assert len(result.summary["chosen"]) == 2  # type: ignore[arg-type]
    again = draw_control_periods(tmp_path / "ws2", folder, seed=5, now=NOW)
    assert again.summary == result.summary


@pytest.mark.parametrize("who", ["=cmd", "", "1abc", "x" * 90])
def test_counted_by_must_be_a_plain_name(tmp_path: Path, who: str) -> None:
    case = copy_case(tmp_path / "caso")
    counts = write_pairs(
        tmp_path / "a.csv",
        pair_rows("P1", "V01", ("2026-11-02T07:30:00-05:00", "2026-11-02T07:45:00-05:00")),
    )
    with pytest.raises(DomainError) as caught:
        prepare_data(tmp_path / "ws", case, counts, NOW, counted_by=who)
    assert caught.value.field == "counted_by"


def test_counts_must_match_the_inventory(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    inventory = _published_inventory(tmp_path, case, [MON])  # V01 de 07:30 a 08:30
    inside = ("2026-11-02T07:45:00-05:00", "2026-11-02T08:00:00-05:00")
    outside = ("2026-11-02T08:20:00-05:00", "2026-11-02T08:35:00-05:00")
    ok = write_pairs(tmp_path / "ok.csv", pair_rows("P1", "V01", inside))
    result = prepare_data(tmp_path / "ws", case, ok, NOW, inventory_folder=inventory)
    manifest = json.loads(
        (tmp_path / "ws" / result.folder / "manifiesto.json").read_text(encoding="utf-8")
    )
    assert manifest["inventory"]["videos"] == {"V01": hashlib.sha256(b"video 1").hexdigest()}
    bad = write_pairs(
        tmp_path / "bad.csv", pair_rows("P1", "V09", inside) + pair_rows("P2", "V01", outside)
    )
    with pytest.raises(DomainError) as caught:
        prepare_data(tmp_path / "ws3", case, bad, NOW, inventory_folder=inventory)
    assert "P1: el video V09 no está en el inventario" in caught.value.message
    assert "P2: el periodo cae fuera de las horas del video V01" in caught.value.message
    assert not (tmp_path / "ws3").exists()


# --- plan observado (D7) -------------------------------------------------------------------------

PLAN_HEADER = (
    "video_id;ciclo n.º;grupo de verde;inicio del verde (hh:mm:ss del video);"
    "fin del verde (hh:mm:ss del video);verde (s);notas"
)


def _program(folder: Path, case: Path) -> Path:
    """Un programa vigente publicado de prueba: ciclo 206 s, como el de DEV03."""
    from semaforo.caso.case_validation import read_case  # noqa: PLC0415
    from semaforo.dominio.case import canonical_sha256  # noqa: PLC0415

    replica = read_case(case)
    durations = {
        "t1": 82,
        "t2": 5,
        "t3": 45,
        "t4": 5,
        "t5": 45,
        "t6": 5,
        "t7": 10,
        "t8": 5,
        "t9": 4,
    }
    slots = json.dumps(
        {
            "schema_version": "1.0.0",
            "cycle_s": 206.0,
            "slots": [{"id": k, "duration_s": float(v)} for k, v in durations.items()],
        }
    ).encode()
    xml = b"<tlLogic/>"
    folder.mkdir(parents=True)
    (folder / "tramos.json").write_bytes(slots)
    (folder / "programa.tll.xml").write_bytes(xml)
    manifest = {
        "schema_version": "1.0.0",
        "created_at": NOW.isoformat(),
        "case_id": replica.case_id,
        "case_version": replica.case_version,
        "case_sha256": canonical_sha256(replica),
        "network_sha256": None,
        "program_id": "derived",
        "tls_id": "tls",
        "files": {
            "programa.tll.xml": hashlib.sha256(xml).hexdigest(),
            "tramos.json": hashlib.sha256(slots).hexdigest(),
        },
    }
    (folder / "manifiesto.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def clock(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _plan_rows(cycles: int, *, start: int = 100, cycle_s: int = 210, green: int = 80) -> list[str]:
    rows: list[str] = []
    for n in range(1, cycles + 1):
        begin = start + (n - 1) * cycle_s
        end = begin + green
        rows.append(f"V01;{n};jp_este_oeste;{clock(begin)};{clock(end)};;nota privada")
    return rows


def test_observed_plan_is_compared_with_the_program(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    program = _program(tmp_path / "programa", case)
    sheet = tmp_path / "plan.csv"
    sheet.write_text("\n".join([PLAN_HEADER, *_plan_rows(5)]) + "\n", encoding="utf-8-sig")
    result = observed_plan_report(tmp_path / "ws", case, sheet, program, NOW)
    data = json.loads(
        (tmp_path / "ws" / result.folder / "plan_observado.json").read_text(encoding="utf-8")
    )
    assert data["program"]["cycle_s"] == 206.0
    assert data["observed"]["cycle_s"]["mean"] == 210
    assert data["observed"]["greens_s"]["jp_este_oeste"]["mean"] == 80
    assert data["difference_mean_s"] == {"cycle": 4.0, "greens": {"jp_este_oeste": -2.0}}
    assert data["short_videos"] == []
    assert any("grupos sin medir" in w for w in result.warnings)
    assert "nota privada" not in json.dumps(data, ensure_ascii=False)


def test_short_or_out_of_bounds_measures_are_warned(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    program = _program(tmp_path / "programa", case)
    sheet = tmp_path / "plan.csv"
    sheet.write_text(
        "\n".join([PLAN_HEADER, *_plan_rows(3, cycle_s=250, green=120)]) + "\n", encoding="utf-8"
    )
    result = observed_plan_report(tmp_path / "ws", case, sheet, program, NOW)
    text = " | ".join(result.warnings)
    assert "jp_este_oeste: un verde de 120 s está fuera de 30 a 110 s" in text
    assert "ciclo: una medida de 250 s está fuera de 120 a 240 s" in text
    assert "menos de 5 ciclos seguidos" in text


def test_bad_plan_rows_are_all_listed(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    rows = [
        "V01;1;peatones;00:01:00;00:02:00;;",
        "V01;1;jp_este_oeste;00:03:00;00:02:00;;",
        "V01;x;jp_este_oeste;00:01:00;00:02:00;;",
        "V01;2;jp_este_oeste;00:05:00;00:06:00;;",
        "V01;2;jp_este_oeste;00:08:00;00:09:00;;",
    ]
    sheet = tmp_path / "plan.csv"
    sheet.write_text("\n".join([PLAN_HEADER, *rows]) + "\n", encoding="utf-8")
    with pytest.raises(CountImportError) as caught:
        observed_plan_report(tmp_path / "ws", case, sheet, tmp_path / "nada", NOW)
    found = {(i.line, i.field) for i in caught.value.issues}
    assert {
        (2, "grupo de verde"),
        (3, "fin del verde"),
        (4, "ciclo n.º"),
        (6, "grupo de verde"),
    } <= found
    assert "el plan observado no es válido" in caught.value.message


# --- medidas (D6) --------------------------------------------------------------------------------


def test_measures_are_recorded_with_their_difference(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    measures = {
        "schema_version": "1.0.0",
        "case_id": "replica-dev22",
        "case_version": "1.0.0",
        "measures": [
            {
                "id": "jp",
                "description": "tramo de prueba",
                "observed_m": 800,
                "network_m": 471,
                "source": "prueba",
                "measured_on": None,
                "status": "por_confirmar",
            }
        ],
    }
    (case.parent / "medidas_de_campo.json").write_text(json.dumps(measures), encoding="utf-8")
    result = measure_report(tmp_path / "ws", case, NOW)
    data = json.loads(
        (tmp_path / "ws" / result.folder / "medidas.json").read_text(encoding="utf-8")
    )
    assert data["measures"][0]["difference_m"] == 329
    assert result.warnings == ["por confirmar: jp"]
    measures["case_id"] = "otro"
    (case.parent / "medidas_de_campo.json").write_text(json.dumps(measures), encoding="utf-8")
    with pytest.raises(DomainError):
        measure_report(tmp_path / "ws2", case, NOW)


def test_measures_file_is_required(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    with pytest.raises(DomainError):
        measure_report(tmp_path / "ws", case, NOW)


# --- CLI -----------------------------------------------------------------------------------------


def test_cli_days_propose_and_freeze(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    case = copy_case(tmp_path / "caso")
    inventory = _published_inventory(tmp_path, case, [MON, TUE, WED])
    workspace = str(tmp_path / "ws")
    code = main(
        [
            "data",
            "days-propose",
            "--inventory",
            str(inventory),
            "--seed",
            "4",
            "--workspace",
            workspace,
        ]
    )
    proposal = json.loads(capsys.readouterr().out)
    assert code == 0
    assert proposal["kind"] == "dias_propuesta"
    code = main(
        [
            "data",
            "days-freeze",
            "--inventory",
            str(inventory),
            "--approved-by",
            "PO",
            "--proposal",
            str(tmp_path / "ws" / proposal["folder"]),
            "--workspace",
            workspace,
        ]
    )
    assert code == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "dias_congelados"
