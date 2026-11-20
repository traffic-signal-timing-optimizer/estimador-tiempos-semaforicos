"""La carga de las consultas publicadas en la base (DEV18 F4; D4 de F0), sin base de datos.

- Las consultas se descubren después de los paquetes.
- Una consulta con plan da su fila, una por tramo, una por aviso o error, y el plan final.
- Una consulta fuera de dominio da su fila sin plan, con el error en ``consulta_reglas``.
- Cada fila tiene exactamente las columnas del diseño; la consulta espera a su paquete.
- Una consulta alterada o de un caso que falta no se carga.
"""

from pathlib import Path
from typing import Any

import pytest

from learning_tools import NOW, case_dataset, demand_of
from scenario_tools import the_case
from semaforo.aprendizaje.bundle import build_bundle, publish_bundle, read_bundle
from semaforo.aprendizaje.train import publish_training, train_median
from semaforo.bd import diseno
from semaforo.bd.carga.consultas import query_unit
from semaforo.bd.carga.fuentes import KINDS, discover
from semaforo.bd.carga.modelo import CargaError, Unit
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import DomainError
from semaforo.dominio.feasibility import prepare
from semaforo.estimacion.service import estimate
from semaforo.estimacion.store import QueryContext, publish_query

ROOT = Path(__file__).resolve().parents[2]
DESIGN = diseno.load(ROOT / "docs/bd/esquema.toml")
CASES = {(the_case().case_id, the_case().case_version): the_case()}


def an_order() -> AdjustOrder:
    case = the_case()
    slots = [slot.id for slot in case.slots if slot.kind == "variable"]
    return AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=slots[::-1],
        evidence=["prueba"],
    )


def request(request_id: str, north: float = 400.0, east: float = 775.0) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "case_id": "SYNTHETIC_DEMO",
        "case_version": "1.0.0",
        "origin": "synthetic",
        "observation_start": "2026-10-18T08:00:00-05:00",
        "observation_end": "2026-10-18T08:15:00-05:00",
        "source_ids": ["SYNTHETIC_FIXTURE"],
        "demand": [row.model_dump(mode="json") for row in demand_of(north, east)],
    }


def published(tmp_path: Path, data: dict[str, Any]) -> tuple[Path, str]:
    """``datos/`` con un paquete de la mediana y la consulta ``data`` publicada."""
    workspace = tmp_path / "datos"
    order = an_order()
    trained = train_median(case_dataset(), {"commit": "abc"}, clock=lambda: NOW)
    training = publish_training(tmp_path / "e", trained, clock=lambda: NOW).folder
    bundle = build_bundle(the_case(), case_dataset(), training, order)
    folder = publish_bundle(workspace, bundle, {"commit": "abc"}, clock=lambda: NOW).folder
    stored = read_bundle(folder, the_case(), order)
    prepared = prepare(the_case(), order)
    result = estimate(data, stored, prepared)
    context = QueryContext(
        bundle_id=stored.bundle.manifest.model_id,
        bundle_folder=folder.relative_to(workspace).as_posix(),
        package_sha256=stored.manifest.package_sha256,
        order_source=prepared.order_source,
        current_program=None,
        keep_rule={"max_slot_change_s": 5.0, "max_cycle_change_s": 10.0},
        environment={"python": "3.12.0", "os": "Prueba"},
    )
    query = publish_query(workspace, data, result.response, context, clock=lambda: NOW)
    return workspace, query.relative_to(workspace).as_posix()


def check_columns(unit: Unit) -> None:
    for table_name, rows in unit.rows.items():
        table = DESIGN.table(table_name)
        assert table is not None, table_name
        names = {column.nombre for column in table.columnas}
        for row in rows:
            assert set(row) == names - {"carga_id"}, (table_name, set(row) ^ names)


def test_queries_are_discovered_after_the_bundles(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, request("REQ-1"))
    sources = discover(workspace)
    (query,) = sources.of("query")
    assert query.folder == folder
    assert KINDS.index("query") == KINDS.index("bundle") + 1


def test_a_query_with_a_plan(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, request("REQ-1"))
    unit = query_unit(workspace, folder, CASES)
    check_columns(unit)
    assert len(unit.files) == 3
    (row,) = unit.rows["aprendizaje.consultas"]
    assert row["request_id"] == "REQ-1"
    assert row["estado"] in ("accepted", "corrected")
    assert str(row["modelo_id"]).startswith("bundle-median-")
    assert row["origen"] == "synthetic"
    greens = row["verdes_s"]
    times = row["tiempos_ms"]
    assert isinstance(greens, dict)
    assert isinstance(times, dict)
    assert set(greens) == {"NS", "EW"}  # pyright: ignore[reportUnknownArgumentType]
    assert set(times) >= {"request", "domain", "predict", "correct", "total"}  # pyright: ignore[reportUnknownArgumentType]
    (plan,) = unit.rows["simulacion.planes"]
    assert row["plan_id"] == plan["plan_id"]
    assert len(unit.rows["simulacion.plan_tramos"]) == 6
    slots = {r["tramo_id"]: r for r in unit.rows["aprendizaje.consulta_tramos"]}
    assert set(slots) == {"s1", "s2", "s3", "s4", "s5", "s6"}
    assert slots["s2"]["duracion_original_s"] is None
    assert slots["s1"]["duracion_original_s"] is not None
    assert all(r["duracion_final_s"] is not None for r in slots.values())
    assert [need.table for need in unit.needs] == ["aprendizaje.modelos"]
    assert "aprendizaje.consulta_reglas" not in unit.rows


def test_an_out_of_domain_query_has_no_plan(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, request("REQ-2", north=5000.0))
    unit = query_unit(workspace, folder, CASES)
    check_columns(unit)
    (row,) = unit.rows["aprendizaje.consultas"]
    assert (row["estado"], row["plan_id"], row["verdes_s"]) == ("out_of_domain", None, None)
    assert "simulacion.planes" not in unit.rows
    assert all(
        r["duracion_original_s"] is None and r["duracion_final_s"] is None
        for r in unit.rows["aprendizaje.consulta_tramos"]
    )
    (rule,) = unit.rows["aprendizaje.consulta_reglas"]
    assert (rule["orden"], rule["codigo"]) == (0, "OUT_OF_DOMAIN")


def test_a_warning_is_a_rule_row(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, request("REQ-3", north=20.0, east=10.0))
    unit = query_unit(workspace, folder, CASES)
    (rule,) = unit.rows["aprendizaje.consulta_reglas"]
    assert (rule["codigo"], rule["campo"]) == ("FUERA_DE_LO_APRENDIDO", "demand")


def test_a_request_of_another_case_version_is_recorded_as_invalid_input(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, {**request("REQ-4"), "case_version": "9.9.9"})
    unit = query_unit(workspace, folder, CASES)
    check_columns(unit)
    (row,) = unit.rows["aprendizaje.consultas"]
    assert (row["estado"], row["caso_version"], row["plan_id"]) == ("invalid_input", "1.0.0", None)
    (rule,) = unit.rows["aprendizaje.consulta_reglas"]
    assert (rule["codigo"], rule["campo"]) == ("INPUT_SCHEMA", "case_id")


def test_an_altered_query_is_not_loaded(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, request("REQ-1"))
    target = workspace / folder / "respuesta.json"
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(DomainError):
        query_unit(workspace, folder, CASES)


def test_a_query_of_a_missing_case_is_not_loaded(tmp_path: Path) -> None:
    workspace, folder = published(tmp_path, request("REQ-1"))
    with pytest.raises(CargaError):
        query_unit(workspace, folder, {})
