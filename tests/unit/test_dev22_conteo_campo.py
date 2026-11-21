"""DEV22 F1: conteo de campo por pares de líneas, reparto entre carriles y publicación.

Comprueba las decisiones del PO del 2026-11-21 (acta DEV22 F0, secciones 9 y 10): las líneas L1 a
L8, el reparto en partes iguales con el sobrante desde la derecha (D11), que otro par es un error
de conteo y que las calles laterales no se cuentan.
"""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.dev22_tools import (
    CASE_FOLDER,
    CASE_ID,
    CLASSES,
    PAIR_HEADER,
    PAIRS,
    W1,
    W2,
    copy_case,
    field_count_data,
    pair_rows,
    write_pairs,
)

from semaforo.app.data_commands import prepare_data, quality_data
from semaforo.app.report_commands import report_data
from semaforo.caso.case_validation import read_case
from semaforo.caso.field_count_file import read_case_field_count
from semaforo.cli.main import main
from semaforo.datos.importer import CountImportError, read_counts
from semaforo.datos.normalizer import normalize
from semaforo.datos.pair_counts import PAIR_HEADER as FORMAT_HEADER
from semaforo.datos.pair_counts import read_pair_counts
from semaforo.datos.quality_report import read_quality_data
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.field_count import (
    FieldCount,
    FieldCountInvalidError,
    count_pairs,
    field_count_issues,
    parse_field_count,
    split_equally,
)

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
NOT_COUNTED = ("M10", "M18", "M19")


@pytest.fixture
def case_path(tmp_path: Path) -> Path:
    return copy_case(tmp_path / "caso")


def _loaded(case_path: Path) -> tuple[Case, FieldCount]:
    case = read_case(case_path)
    field_count = read_case_field_count(case_path)
    assert field_count is not None
    return case, field_count


# --- Reparto (D11) -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("total", "parts", "expected"),
    [(10, 3, (4, 3, 3)), (400, 4, (100, 100, 100, 100)), (0, 3, (0, 0, 0)), (5, 1, (5,))],
)
def test_split_equally_examples(total: int, parts: int, expected: tuple[int, ...]) -> None:
    assert split_equally(total, parts) == expected


def test_split_equally_always_adds_up_and_differs_at_most_by_one() -> None:
    for total in range(60):
        for parts in range(1, 6):
            shares = split_equally(total, parts)
            assert sum(shares) == total
            assert max(shares) - min(shares) <= 1
            assert list(shares) == sorted(shares, reverse=True)  # el sobrante, desde la derecha


# --- Conteo de campo del caso --------------------------------------------------------------------


def test_pairs_are_the_eleven_confirmed_by_the_po(case_path: Path) -> None:
    case, field_count = _loaded(case_path)
    pairs = count_pairs(case, field_count)
    assert [(p.entry, p.exit) for p in pairs] == list(PAIRS)
    lanes = {(p.entry, p.exit): p.movements for p in pairs}
    assert lanes["L7", "L8"] == ("M02", "M03", "M04", "M05")
    assert lanes["L5", "L6"] == ("M12", "M13", "M15")
    assert lanes["L5", "L2"] == ("M14", "M16", "M17")
    assert lanes["L3", "L4"] == ("M21", "M22")
    counted = {m for p in pairs for m in p.movements}
    assert counted | set(NOT_COUNTED) == {m.id for m in case.movements}
    assert not counted & set(NOT_COUNTED)


def test_field_count_of_another_case_or_version_is_rejected(case_path: Path) -> None:
    case, _ = _loaded(case_path)
    data = field_count_data() | {"case_id": "otro", "case_version": "9.0.0"}
    issues = field_count_issues(case, parse_field_count(data))
    assert {issue.rule_id for issue in issues} == {"COUNT-C01"}
    assert len(issues) == 2


def test_lines_must_point_to_known_approaches_and_exits(case_path: Path) -> None:
    case, _ = _loaded(case_path)
    data = field_count_data()
    lines = list(data["lines"])
    lines[0] = lines[0] | {"target": "no-existe"}
    lines.append(lines[1] | {"id": "L1"})  # nombre repetido y salida repetida
    issues = field_count_issues(case, parse_field_count(data | {"lines": lines}))
    messages = " | ".join(issue.message for issue in issues)
    assert {issue.rule_id for issue in issues} == {"COUNT-C02"}
    assert "que el caso no tiene" in messages
    assert "se repite" in messages
    assert "ya tiene otra línea" in messages


def test_every_movement_is_counted_or_declared_not_counted(case_path: Path) -> None:
    case, _ = _loaded(case_path)
    data = field_count_data()
    without = data | {"not_counted": list(data["not_counted"])[:2]}
    issues = field_count_issues(case, parse_field_count(without))
    assert [issue.rule_id for issue in issues] == ["COUNT-C03"]
    assert "M19" in issues[0].message
    both = data | {
        "not_counted": [*data["not_counted"], {"movement_id": "M01", "reason": "prueba"}]
    }
    issues = field_count_issues(case, parse_field_count(both))
    assert any("también está entre los no contados" in issue.message for issue in issues)


def test_malformed_field_count_is_rejected_with_its_rule() -> None:
    with pytest.raises(FieldCountInvalidError) as caught:
        parse_field_count(field_count_data() | {"split_rule": "a ojo", "extra": 1})
    assert all(issue.rule_id.startswith("COUNT-S") for issue in caught.value.issues)


# --- Lectura por pares --------------------------------------------------------------------------


def test_pair_file_is_split_into_lane_movements(case_path: Path, tmp_path: Path) -> None:
    case, field_count = _loaded(case_path)
    counts = {("L5", "L6", "passenger"): 10, ("L7", "L8", "bus"): 7}
    path = write_pairs(tmp_path / "pares.csv", pair_rows("V01-0745", "V01", W1, counts))
    result = read_pair_counts(path, case, field_count)
    by_key = {(r.movement_id, r.vehicle_class): r.count for r in result.counts.rows}
    assert (by_key["M12", "passenger"], by_key["M13", "passenger"]) == (4, 3)
    assert by_key["M15", "passenger"] == 3
    assert [by_key[m, "bus"] for m in ("M02", "M03", "M04", "M05")] == [2, 2, 2, 1]
    assert len(result.counts.rows) == 20 * 4
    assert sum(r.count for r in result.counts.rows) == 17
    assert result.split_rule == "partes-iguales-derecha-primero-1.0.0"
    prepared = normalize(result.counts, case, frozenset(NOT_COUNTED))
    assert [p.status for p in prepared.periods] == ["complete"]
    assert prepared.not_counted == NOT_COUNTED
    assert {f.movement_id for f in prepared.periods[0].movements}.isdisjoint(NOT_COUNTED)


@pytest.mark.parametrize(
    ("entry", "exit_"),
    [("L7", "L4"), ("L5", "L8"), ("L1", "L4"), ("L2", "L6")],
    ids=["giro-prohibido", "vuelta-en-U", "vuelta-en-U-frutales", "salida-como-entrada"],
)
def test_a_pair_the_case_does_not_have_is_a_counting_error(
    case_path: Path, tmp_path: Path, entry: str, exit_: str
) -> None:
    case, field_count = _loaded(case_path)
    bad = f"{CASE_ID},V01-0745,V01,{W1[0]},{W1[1]},{entry},{exit_},passenger,3"
    path = write_pairs(tmp_path / "pares.csv", [*pair_rows("V01-0745", "V01", W1), bad])
    with pytest.raises(CountImportError) as caught:
        read_pair_counts(path, case, field_count)
    assert caught.value.issues[0].line == 46
    assert "es un error de conteo" in caught.value.issues[0].message


def test_one_bad_row_rejects_the_whole_file_and_lists_every_problem(
    case_path: Path, tmp_path: Path
) -> None:
    case, field_count = _loaded(case_path)
    rows = pair_rows("V01-0745", "V01", W1)
    rows[0] = rows[0].rsplit(",", 1)[0] + ","  # conteo vacío: no es cero
    rows[1] = rows[1].replace(",motorcycle,", ",mototaxi,")
    rows[10] = rows[10].replace("08:00:00-05:00", "08:05:00-05:00")  # otro fin en el mismo periodo
    rows.append(rows[5])  # duplicado
    rows[6] = rows[6].rsplit(",", 1)[0] + ",-1"
    path = write_pairs(tmp_path / "pares.csv", rows)
    with pytest.raises(CountImportError) as caught:
        read_pair_counts(path, case, field_count)
    found = {(issue.line, issue.field) for issue in caught.value.issues}
    assert {(2, "count"), (3, "vehicle_class"), (12, "start"), (8, "count")} <= found
    assert (46, "observation_id") in found


def test_a_missing_pair_leaves_the_period_incomplete_never_zero(
    case_path: Path, tmp_path: Path
) -> None:
    case, field_count = _loaded(case_path)
    skip = frozenset({("L5", "L6", "truck")})
    rows = pair_rows("V01-0745", "V01", W1, skip=skip) + pair_rows("V01-0800", "V01", W2)
    result = read_pair_counts(write_pairs(tmp_path / "p.csv", rows), case, field_count)
    first, second = normalize(result.counts, case, frozenset(NOT_COUNTED)).periods
    assert first.status == "incomplete"
    assert set(first.missing) == {("M12", "truck"), ("M13", "truck"), ("M15", "truck")}
    assert second.status == "complete"


def test_movement_format_still_works_and_respects_not_counted(
    case_path: Path, tmp_path: Path
) -> None:
    case, field_count = _loaded(case_path)
    pairs = read_pair_counts(
        write_pairs(tmp_path / "p.csv", pair_rows("V01-0745", "V01", W1, 9)), case, field_count
    )
    published = prepare_data(tmp_path / "ws", case_path, tmp_path / "p.csv", NOW)
    table = tmp_path / "ws" / published.folder / "aforos_por_movimiento.csv"
    again = read_counts(table, case)  # la tabla publicada vuelve a entrar por DEV04
    assert [(r.movement_id, r.vehicle_class, r.count) for r in again.rows] == [
        (r.movement_id, r.vehicle_class, r.count) for r in pairs.counts.rows
    ]
    prepared = normalize(again, case, frozenset(NOT_COUNTED))
    assert prepared.periods[0].status == "complete"
    second = prepare_data(tmp_path / "ws2", case_path, table, NOW)
    assert (second.file_format, second.periods_complete) == ("movimientos", 1)


# --- data prepare --------------------------------------------------------------------------------


def test_prepare_publishes_table_periods_and_manifest(case_path: Path, tmp_path: Path) -> None:
    source = write_pairs(tmp_path / "aforos.csv", pair_rows("V01-0745", "V01", W1, 12))
    result = prepare_data(tmp_path / "ws", case_path, source, NOW)
    folder = tmp_path / "ws" / result.folder
    assert result.folder.startswith("derivados/aforos/replica-dev22/20261121T120000Z_")
    assert (result.file_format, result.periods_complete, result.periods_incomplete) == (
        "pares",
        1,
        0,
    )
    assert result.not_counted == list(NOT_COUNTED)
    manifest = json.loads((folder / "manifiesto.json").read_text(encoding="utf-8"))
    assert manifest["source"]["name"] == "aforos.csv"
    assert manifest["split_rule"] == "partes-iguales-derecha-primero-1.0.0"
    assert manifest["field_count_sha256"]
    assert sorted(path.name for path in folder.iterdir()) == [
        "aforos_por_movimiento.csv",
        "manifiesto.json",
        "periodos.json",
    ]
    periods = json.loads((folder / "periodos.json").read_text(encoding="utf-8"))
    flows = {m["movement_id"]: m["flow_vph"] for m in periods["periods"][0]["movements"]}
    assert flows["M01"] == 12 * 4 * 4  # 12 por clase, 4 clases, 15 minutos
    assert flows["M02"] == 4 * 3 * 4  # 12 en 4 carriles = 3 por carril
    with pytest.raises(DomainError) as caught:
        prepare_data(tmp_path / "ws", case_path, source, NOW)
    assert caught.value.code is ErrorCode.RUN_EXISTS


def test_pair_file_needs_the_field_count_of_the_case(tmp_path: Path) -> None:
    bare = copy_case(tmp_path / "sin", field_count=False)
    source = write_pairs(tmp_path / "aforos.csv", pair_rows("V01-0745", "V01", W1))
    with pytest.raises(DomainError) as caught:
        prepare_data(tmp_path / "ws", bare, source, NOW)
    assert caught.value.code is ErrorCode.INPUT_SCHEMA
    assert "conteo_de_campo.json" in caught.value.message


@pytest.mark.parametrize("code", ["=HYPERLINK(1)", "+1", "-1", "@SUM", "V 01"])
def test_codes_that_a_spreadsheet_could_run_are_rejected(
    case_path: Path, tmp_path: Path, code: str
) -> None:
    source = write_pairs(tmp_path / "aforos.csv", pair_rows("P1", code, W1))
    with pytest.raises(DomainError) as caught:
        prepare_data(tmp_path / "ws", case_path, source, NOW)
    assert caught.value.field == "source_id"
    assert not (tmp_path / "ws").exists()


# --- data quality --------------------------------------------------------------------------------


def test_quality_with_pairs_names_the_not_counted_movements(
    case_path: Path, tmp_path: Path
) -> None:
    observed = write_pairs(tmp_path / "o.csv", pair_rows("V01-0745", "V01", W1, 10))
    control = write_pairs(tmp_path / "c.csv", pair_rows("C01-0745", "CONTROL-MANUAL", W1, 9))
    result = quality_data(tmp_path / "ws", case_path, observed, control, now=NOW)
    assert (result.windows_comparable, result.windows_not_comparable) == (1, 0)
    data = read_quality_data(tmp_path / "ws" / result.folder)
    assert data.summary.not_counted == list(NOT_COUNTED)
    assert {row.movement_id for row in data.rows}.isdisjoint(NOT_COUNTED)
    assert {m.movement_id for m in data.summary.per_movement}.isdisjoint(NOT_COUNTED)
    with pytest.raises(DomainError) as caught:
        quality_data(tmp_path / "ws", case_path, observed, control, window_start=NOW, now=NOW)
    assert caught.value.field == "window"


# --- CLI -----------------------------------------------------------------------------------------


def test_cli_prepare_lists_every_bad_row(
    case_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = pair_rows("V01-0745", "V01", W1)
    rows[3] = rows[3].replace(",L2,", ",L4,", 1)  # L7 a L4: prohibido
    rows[9] = rows[9].rsplit(",", 1)[0] + ","
    source = write_pairs(tmp_path / "aforos.csv", rows)
    code = main(
        [
            "data",
            "prepare",
            "--case",
            str(case_path),
            "--counts",
            str(source),
            "--workspace",
            str(tmp_path / "ws"),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "- línea 5 linea_salida:" in captured.err
    assert "- línea 11 count: campo obligatorio vacío" in captured.err
    assert json.loads(captured.out)["code"] == "INPUT_SCHEMA"


def test_cli_prepare_publishes(
    case_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_pairs(tmp_path / "aforos.csv", pair_rows("V01-0745", "V01", W1))
    code = main(
        [
            "data",
            "prepare",
            "--case",
            str(case_path),
            "--counts",
            str(source),
            "--workspace",
            str(tmp_path / "ws"),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["periods_complete"] == 1
    assert "No se cuentan en campo: M10, M18, M19" in captured.err


def test_tools_header_is_the_pair_format() -> None:
    """El encabezado de las pruebas es el del formato, el mismo de la planilla del PO."""
    assert tuple(next(csv.reader([PAIR_HEADER]))) == FORMAT_HEADER
    assert set(CLASSES) == set(read_case(CASE_FOLDER / "case.json").vehicle_classes)


def test_data_view_shows_the_not_counted_movements(case_path: Path, tmp_path: Path) -> None:
    observed = write_pairs(tmp_path / "o.csv", pair_rows("V01-0745", "V01", W1, 10))
    control = write_pairs(tmp_path / "c.csv", pair_rows("C01-0745", "CONTROL-MANUAL", W1, 9))
    workspace = tmp_path / "ws"
    quality = quality_data(workspace, case_path, observed, control, now=NOW)
    view = report_data(workspace, case_path, workspace / quality.folder, NOW)
    html = (workspace / view.index).read_text(encoding="utf-8")
    assert "No se cuentan en campo" in html
    assert "M10, M18, M19" in html


def test_semicolon_csv_as_saved_by_spanish_excel_is_read(case_path: Path, tmp_path: Path) -> None:
    """Excel en español guarda el «CSV UTF-8» con punto y coma, BOM y CRLF (hallazgo de F1)."""
    rows = [PAIR_HEADER, *pair_rows("V01-0745", "V01", W1, 5)]
    path = tmp_path / "excel.csv"
    text = "\r\n".join(row.replace(",", ";") for row in rows) + "\r\n"
    path.write_bytes(text.encode("utf-8-sig"))
    result = prepare_data(tmp_path / "ws", case_path, path, NOW)
    assert (result.file_format, result.periods_complete) == ("pares", 1)
    table = tmp_path / "ws" / result.folder / "aforos_por_movimiento.csv"
    movement_text = table.read_text(encoding="utf-8").replace(",", ";")
    semicolons = tmp_path / "movimientos.csv"
    semicolons.write_text(movement_text, encoding="utf-8")
    assert len(read_counts(semicolons, read_case(case_path)).rows) == 80


REAL_CASE = Path(__file__).resolve().parents[2] / "datos" / "casos" / "caso-001" / "case.json"


@pytest.mark.skipif(not REAL_CASE.is_file(), reason="datos/ no está en esta copia del proyecto")
def test_the_real_case_field_count_gives_the_same_pairs_as_the_replica() -> None:
    """El archivo real (fuera de git) sigue siendo el que confirmó el PO."""
    case = read_case(REAL_CASE)
    field_count = read_case_field_count(REAL_CASE)
    assert field_count is not None
    replica = read_case(CASE_FOLDER / "case.json")
    replica_count = read_case_field_count(CASE_FOLDER / "case.json")
    assert replica_count is not None
    assert count_pairs(case, field_count) == count_pairs(replica, replica_count)
    assert [i.movement_id for i in field_count.not_counted] == list(NOT_COUNTED)
