"""DEV23 F1: reglas de la calibración, colas observadas y medidas simuladas, sin SUMO.

Con datos inventados y la réplica del caso de DEV22. Cubre QA11 (ajuste y comprobación con
registros disjuntos, mismas unidades) y QA12 (la puerta ENT2 se bloquea con la causa).
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError
from tests.dev22_tools import CASE_FOLDER

from semaforo.caso.calibration_file import calibration_issues, read_calibration
from semaforo.caso.case_validation import read_case
from semaforo.datos.importer import CountImportError
from semaforo.datos.queue_observations import aggregate_queues, read_queue_cycles
from semaforo.dominio.calibration import (
    CalibrationConfig,
    Criteria,
    ParameterSpec,
    ScoreWeights,
    ent2_issues,
    geh,
    queue_summary,
    sample_candidates,
    score,
    volume_summary,
)
from semaforo.dominio.timing import reconstruct
from semaforo.evaluacion.calibration_metrics import (
    count_crossings,
    green_starts,
    queue_at_greens,
)
from semaforo.evaluacion.metrics import QueueSeries
from semaforo.simulacion.calibration_types import apply_candidate
from semaforo.simulacion.demand_inputs import VehicleTypes

LIMA = timezone(timedelta(hours=-5))
MON, TUE, WED = date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4)
REAL_CONFIG = (
    Path(__file__).resolve().parents[2] / "datos" / "casos" / "caso-001" / "calibracion.json"
)


def _config(**changes: object) -> CalibrationConfig:
    data = {
        "case_id": "replica-dev22",
        "case_version": "1.0.0",
        "parameters": [
            {
                "vehicle_class": "passenger",
                "attribute": "tau",
                "min": 0.8,
                "max": 1.5,
                "initial": 1.0,
                "source": "prueba",
            },
            {
                "vehicle_class": "passenger",
                "attribute": "sigma",
                "min": 0.2,
                "max": 0.8,
                "initial": 0.5,
                "source": "prueba",
            },
        ],
        "queue_points": [
            {"entry_line": "L7", "approach_id": "279893869#6", "green_group": "jp_este_oeste"}
        ],
        "weights": {"volume": 1, "queue": 1},
        "candidates": 11,
        "sumo_seeds": [1, 2],
        "sample_seed": 5,
        "evidence": ["prueba"],
    } | changes
    return CalibrationConfig.model_validate(data, strict=False)


# --- candidatos (D3) -----------------------------------------------------------------------------


def test_candidates_start_with_the_initial_values_and_cover_each_range_evenly() -> None:
    config = _config()
    candidates = sample_candidates(config)
    assert len(candidates) == 11
    assert candidates[0] == {("passenger", "tau"): 1.0, ("passenger", "sigma"): 0.5}
    for spec in config.parameters:
        key = (spec.vehicle_class, spec.attribute)
        width = (spec.max - spec.min) / 10
        # el redondeo a 3 decimales puede dejar un valor justo en el borde de su tramo
        strata = sorted(min(9, int((c[key] - spec.min) / width + 1e-6)) for c in candidates[1:])
        assert strata == list(range(10))  # un candidato por tramo: hipercubo latino
    assert sample_candidates(config) == candidates
    assert sample_candidates(_config(sample_seed=6)) != candidates


def test_parameter_and_config_rules() -> None:
    with pytest.raises(ValidationError):
        ParameterSpec(
            vehicle_class="passenger", attribute="tau", min=1, max=1, initial=1, source="x"
        )
    with pytest.raises(ValidationError):
        ParameterSpec(
            vehicle_class="passenger", attribute="tau", min=1, max=2, initial=3, source="x"
        )
    with pytest.raises(ValidationError):
        _config(sumo_seeds=[1, 1])
    with pytest.raises(ValidationError):
        _config(weights={"volume": 0, "queue": 0})


def test_config_must_fit_the_case() -> None:
    case = read_case(CASE_FOLDER / "case.json")
    bad = _config(
        case_id="otro",
        queue_points=[{"entry_line": "L7", "approach_id": "no", "green_group": "nada"}],
    )
    issues = calibration_issues(case, bad)
    assert "la calibración es de otro caso o versión" in issues
    assert "el grupo 'nada' no existe en el caso" in issues
    assert "el acceso 'no' no existe en el caso" in issues
    assert calibration_issues(case, _config()) == []


@pytest.mark.skipif(not REAL_CONFIG.is_file(), reason="datos/ no está en esta copia")
def test_the_real_calibration_config_fits_the_real_case() -> None:
    real = REAL_CONFIG.parent / "case.json"
    config = read_calibration(real)
    assert calibration_issues(read_case(real), config) == []
    # P1 (aprobada tras el ensayo de F3): solo tres parámetros de los autos.
    assert {(p.vehicle_class, p.attribute) for p in config.parameters} == {
        ("passenger", "tau"),
        ("passenger", "minGap"),
        ("passenger", "accel"),
    }


def test_a_candidate_changes_only_its_attributes() -> None:
    base = VehicleTypes.model_validate(
        {
            "types": {
                "passenger": {"vclass": "passenger"},
                "truck": {"vclass": "truck", "attributes": {"length": 6.5}},
            }
        }
    )
    changed = apply_candidate(base, {("passenger", "tau"): 1.2})
    assert changed.types["passenger"].attributes == {"tau": 1.2}
    assert changed.types["truck"] == base.types["truck"]
    assert base.types["passenger"].attributes == {}


# --- errores (D4) --------------------------------------------------------------------------------


def test_geh_and_volume_summary() -> None:
    assert geh(0, 0) == 0
    assert geh(100, 100) == 0
    assert round(geh(400, 300), 3) == round((2 * 100**2 / 700) ** 0.5, 3)
    observed = {("P1", "M01"): 100, ("P1", "M02"): 0, ("P1", "M03"): 50}
    simulated = {("P1", "M01"): 90.0, ("P1", "M02"): 5.0}
    summary = volume_summary(observed, simulated, {"P1": 0.25})
    assert summary.items == 3
    assert summary.zero_observed == 1
    assert summary.mean_relative_error == pytest.approx((0.1 + 1.0) / 2)  # M03 sin simular = 0


def test_queue_summary_and_score() -> None:
    queues = queue_summary({("P1", "L7"): 8.0, ("P1", "L5"): 4.0}, {("P1", "L7"): 6.0})
    assert queues.mean_abs_error_veh == 2.0
    assert queues.missing_simulated == ("P1/L5",)
    volumes = volume_summary({("P1", "M01"): 100}, {("P1", "M01"): 80.0}, {"P1": 0.25})
    weights = ScoreWeights(volume=1, queue=1)
    assert score(volumes, queues, weights) == pytest.approx((0.2 + 2 / 10) / 2)
    empty = queue_summary({}, {})
    assert score(volumes, empty, weights) is None  # sin cola no hay puntuación
    assert score(volumes, empty, ScoreWeights(volume=1, queue=0)) == pytest.approx(0.2)


# --- puerta ENT2 (QA12) --------------------------------------------------------------------------

CRITERIA = Criteria(
    max_volume_weighted_error=0.15,
    max_mean_queue_abs_error_veh=3,
    approved_by="PO",
    approved_on="2026-11-21",
    evidence="prueba",
)


def test_ent2_opens_with_disjoint_days_queue_and_criteria() -> None:
    groups = {MON: "ajuste", TUE: "ajuste", WED: "comprobacion"}
    assert (
        ent2_issues(
            groups=groups,
            calibration_days=[MON, TUE],
            validation_days=[WED],
            validation_queue_items=4,
            validation_volume_items=20,
            criteria=CRITERIA,
        )
        == []
    )


def test_ent2_is_blocked_with_its_cause() -> None:
    groups = {MON: "ajuste", WED: "comprobacion"}
    issues = ent2_issues(
        groups=groups,
        calibration_days=[MON, WED],
        validation_days=[WED],
        validation_queue_items=0,
        validation_volume_items=0,
        criteria=None,
    )
    text = " | ".join(issues)
    assert "se ajustó con días que no son de ajuste: 2026-11-04" in text
    assert "un mismo día está en el ajuste y en la comprobación: 2026-11-04" in text
    assert "no tiene una medida de desempeño (cola)" in text
    assert "no tiene volúmenes" in text
    assert "no hay criterios congelados" in text


# --- colas observadas ----------------------------------------------------------------------------

QUEUE_HEADER = (
    "video_id;ciclo n.º;línea de entrada;fin del rojo (hh:mm:ss del video);vehículos detenidos;"
    "la cola sale de la imagen;notas"
)


def test_queue_cycles_are_assigned_to_count_periods(tmp_path: Path) -> None:
    rows = [
        "V01;1;L7;00:02:00;8;no;nota",
        "V01;2;L7;00:05:30;10;no;",
        "V01;3;L7;00:09:00;30;sí;se sale",
        "V01;4;L7;00:20:00;5;no;",  # cae en el segundo periodo
        "V02;1;L7;00:01:00;5;no;",  # video sin inventario
    ]
    sheet = tmp_path / "colas.csv"
    sheet.write_text("\n".join([QUEUE_HEADER, *rows]) + "\n", encoding="utf-8-sig")
    _, cycles = read_queue_cycles(sheet, {"L1", "L3", "L5", "L7"})
    start = datetime(2026, 11, 2, 7, 30, tzinfo=LIMA)
    periods = {
        "P1": (start, start + timedelta(minutes=15)),
        "P2": (start + timedelta(minutes=15), start + timedelta(minutes=30)),
    }
    result = aggregate_queues(cycles, {"V01": start}, periods)
    assert result.means == {("P1", "L7"): 9.0, ("P2", "L7"): 5.0}
    assert result.beyond_view == {("P1", "L7"): 1}
    assert result.unassigned == ("línea 6: el video V02 no está en el inventario",)


def test_bad_queue_rows_are_all_listed(tmp_path: Path) -> None:
    rows = ["V01;1;L2;00:02:00;8;no;", "V01;0;L7;2:00;-1;tal vez;", "V01;1;L2;00:02:00;8;no;"]
    sheet = tmp_path / "colas.csv"
    sheet.write_text("\n".join([QUEUE_HEADER, *rows]) + "\n", encoding="utf-8")
    with pytest.raises(CountImportError) as caught:
        read_queue_cycles(sheet, {"L1", "L3", "L5", "L7"})
    found = {(i.line, i.field) for i in caught.value.issues}
    assert {
        (2, "línea de entrada"),
        (3, "ciclo n.º"),
        (3, "fin del rojo"),
        (3, "vehículos detenidos"),
        (3, "la cola sale de la imagen"),
    } <= found
    assert caught.value.message.startswith("las colas observadas no es válido")


# --- medidas simuladas ---------------------------------------------------------------------------


def test_green_starts_follow_the_program() -> None:
    case = read_case(CASE_FOLDER / "case.json")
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
    timing = reconstruct(case, {k: float(v) for k, v in durations.items()})
    assert timing.cycle_s == 206
    assert green_starts(timing, "jp_este_oeste", 300, 900) == [412.0, 618.0, 824.0]
    t5 = 82 + 5 + 45 + 5
    assert green_starts(timing, "frutales_sur", 0, 206) == [float(t5)]


def test_queue_at_greens_reads_the_series() -> None:
    series = QueueSeries(
        times_s=[0.0, 1.0, 2.0, 3.0],
        in_window=[True, True, True, True],
        vehicles_by_access={"A": [0, 3, 5, 7]},
    )
    assert queue_at_greens(series, "A", [1.0, 2.5]) == 5.0  # 3 en t=1 y 7 en t=3
    assert queue_at_greens(series, "B", [1.0]) == 0.0
    assert queue_at_greens(series, "A", [9.0]) is None


def test_crossings_count_vehicles_leaving_their_entry_lane(tmp_path: Path) -> None:
    case = read_case(CASE_FOLDER / "case.json")
    m01 = next(m for m in case.movements if m.id == "M01")
    lane = m01.incoming_lanes[0]
    steps = {
        0: [("a", lane), ("b", lane)],
        1: [("a", lane), ("b", lane), ("c", lane)],
        2: [("b", ":junction_0"), ("c", lane)],  # a sale de la zona, b entra al cruce
        3: [("c", lane)],  # c no cruza nunca
    }
    body = "".join(
        f'<timestep time="{t}">'
        + "".join(f'<vehicle id="{v}" lane="{lane_id}" speed="1"/>' for v, lane_id in vehicles)
        + "</timestep>"
        for t, vehicles in steps.items()
    )
    fcd = tmp_path / "fcd.xml"
    fcd.write_text(f"<fcd-export>{body}</fcd-export>", encoding="utf-8")
    movement_of = {"a": "M01", "b": "M01", "c": "M01"}
    counts = count_crossings(fcd, case, movement_of, (0.0, 3.0))
    assert counts["M01"] == 2
    assert count_crossings(fcd, case, movement_of, (0.0, 2.0))["M01"] == 0


def test_criteria_need_who_approved() -> None:
    with pytest.raises(ValidationError):
        Criteria.model_validate(json.loads(CRITERIA.model_dump_json()) | {"approved_by": ""})
