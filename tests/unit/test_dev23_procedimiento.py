"""DEV23 F2: el procedimiento de calibración sin SUMO (lo que se simula se prueba en F3).

- el escenario de cada periodo observado;
- la puntuación de un candidato con simulaciones inventadas, y que una semilla fallida lo deja
  fuera (sin reemplazo);
- que no se ajusta con observaciones de comprobación (QA12);
- que las observaciones se arman solo con los días del grupo pedido, a partir de las
  publicaciones de DEV22;
- P1 a P4 (aprobadas tras F3): error de volumen ponderado, empate dentro del ruido con el más
  cercano a los valores iniciales, y el margen de ruido con una semilla como
  «observación». P1 (tres parámetros de autos) se prueba con el caso real en
  ``test_dev23_calibracion.py``.
"""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from tests.dev22_tools import CASE_FOLDER, copy_case, pair_rows, write_pairs

from semaforo.app.calibration_commands import (
    PeriodOutcome,
    build_observations,
    candidate_result,
    noise_band,
    period_scenario,
    read_observations,
    run_calibration,
)
from semaforo.app.data_commands import prepare_data
from semaforo.app.field_commands import freeze_days
from semaforo.app.video_commands import inventory_videos
from semaforo.caso.case_validation import read_case
from semaforo.dominio.calibration import (
    CalibrationConfig,
    CalibrationObservations,
    CalibrationPeriod,
    DemandFlow,
    ScoreWeights,
    choose,
    distance_to_initial,
    parameter_ranges,
    queue_summary,
    score,
    volume_summary,
)
from semaforo.dominio.errors import DomainError, ErrorCode

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def _observations(purpose: str = "ajuste") -> CalibrationObservations:
    return CalibrationObservations(
        case_id="replica-dev22",
        case_version="1.0.0",
        origin="synthetic_truth",
        purpose=purpose,  # type: ignore[arg-type]
        volume_units={"L7-L2": ["M01"]},
        periods=[
            CalibrationPeriod(
                period_id="P1",
                day="2026-11-02",
                start="2026-11-02T07:30:00-05:00",
                end="2026-11-02T07:45:00-05:00",
                demand=[
                    DemandFlow(
                        movement_id="M01",
                        flow_vph=200,
                        composition={"passenger": 1.0, "motorcycle": 0.0, "bus": 0.0, "truck": 0.0},
                    ),
                ],
                volumes={"L7-L2": 50},
                queues={"L7": 8.0},
            )
        ],
        sources={"prueba": "sí"},
    )


def _config() -> CalibrationConfig:
    return CalibrationConfig.model_validate(
        {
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
                }
            ],
            "queue_points": [
                {"entry_line": "L7", "approach_id": "279893869#6", "green_group": "jp_este_oeste"}
            ],
            "weights": {"volume": 1, "queue": 1},
            "candidates": 2,
            "sumo_seeds": [1, 2],
            "sample_seed": 1,
            "evidence": ["prueba"],
        },
        strict=False,
    )


def _outcome(volume: int, queue: float | None, status: str = "succeeded") -> PeriodOutcome:
    return PeriodOutcome(
        status=status,  # type: ignore[arg-type]
        reason=None if status == "succeeded" else "SUMO falló",
        run_id="r",
        volumes={"M01": volume},
        queues={"L7": queue},
        teleports=0,
        wall_s=1.0,
    )


def test_each_period_becomes_a_scenario_with_its_demand() -> None:
    case = read_case(CASE_FOLDER / "case.json")
    observations = _observations()
    scenario = period_scenario(case, observations, observations.periods[0])
    flows = {row.movement_id: row.flow_vph for row in scenario.request.demand}
    assert flows["M01"] == 200
    assert flows["M10"] == 0  # no contado: sin demanda
    assert len(flows) == len(case.movements)
    assert (scenario.warmup_s, scenario.measure_s) == (300, 900)
    assert scenario.origin == "synthetic"


def test_a_candidate_is_scored_over_its_seeds() -> None:
    done = {(0, "P1", 1): _outcome(48, 7.0), (0, "P1", 2): _outcome(52, 9.0)}
    result = candidate_result(0, {("passenger", "tau"): 1.0}, _observations(), _config(), done)
    assert result.eligible
    assert result.volume_mean_relative_error == 0.0  # media 50 frente a 50
    assert result.queue_mean_abs_error_veh == 0.0  # media 8 frente a 8
    assert result.score == 0.0
    assert result.values == {"passenger.tau": 1.0}


def test_a_failed_seed_leaves_the_candidate_out() -> None:
    done = {(1, "P1", 1): _outcome(50, 8.0), (1, "P1", 2): _outcome(0, None, "failed")}
    result = candidate_result(1, {("passenger", "tau"): 1.2}, _observations(), _config(), done)
    assert not result.eligible
    assert result.failed == 1
    assert "SUMO falló" in result.reasons
    missing = candidate_result(1, {("passenger", "tau"): 1.2}, _observations(), _config(), {})
    assert "faltan 2 simulaciones" in missing.reasons


def test_calibration_refuses_validation_observations(tmp_path: Path) -> None:
    path = tmp_path / "observaciones.json"
    path.write_text(_observations("comprobacion").model_dump_json(), encoding="utf-8")
    with pytest.raises(DomainError) as caught:
        run_calibration(
            tmp_path / "ws",
            CASE_FOLDER / "case.json",
            path,
            program_folder=tmp_path / "nada",
            protocol_path=tmp_path / "nada.json",
        )
    assert caught.value.code is ErrorCode.SPLIT_LEAKAGE
    assert read_observations(path).purpose == "comprobacion"


QUEUE_HEADER = (
    "video_id;ciclo n.º;línea de entrada;fin del rojo (hh:mm:ss del video);vehículos detenidos;"
    "la cola sale de la imagen;notas"
)
INVENTORY_HEADER = (
    "video_id;archivo;fecha;hora_inicio;hora_fin;Javier Prado de este a oeste;"
    "Javier Prado de oeste a este;Los Frutales de norte a sur;Los Frutales de sur a norte;"
    "semáforo visible"
)


def test_observations_use_only_the_days_of_their_group(tmp_path: Path) -> None:
    case = copy_case(tmp_path / "caso")
    workspace = tmp_path / "ws"
    videos = tmp_path / "fuera" / "videos"
    videos.mkdir(parents=True)
    sheet_rows = [INVENTORY_HEADER]
    for index, day in enumerate(["2026-11-02", "2026-11-03"], start=1):
        (videos / f"v{index}.mp4").write_bytes(f"video {index}".encode())
        sheet_rows.append(f"V0{index};v{index}.mp4;{day};07:30:00;08:00:00;sí;sí;sí;sí;sí")
    sheet = tmp_path / "inventario.csv"
    sheet.write_text("\n".join(sheet_rows) + "\n", encoding="utf-8")
    inventory = workspace / inventory_videos(workspace, case, sheet, videos, NOW).folder
    counts_rows = pair_rows(
        "V01-0730", "V01", ("2026-11-02T07:30:00-05:00", "2026-11-02T07:45:00-05:00"), 12
    ) + pair_rows("V02-0730", "V02", ("2026-11-03T07:30:00-05:00", "2026-11-03T07:45:00-05:00"), 8)
    counts = (
        workspace
        / prepare_data(
            workspace, case, write_pairs(tmp_path / "aforos.csv", counts_rows), NOW
        ).folder
    )
    days_csv = tmp_path / "dias.csv"
    days_csv.write_text(
        "fecha;grupo\n2026-11-02;ajuste\n2026-11-03;comprobacion\n", encoding="utf-8"
    )
    days = (
        workspace
        / freeze_days(
            workspace, inventory, approved_by="PO", assignment_csv=days_csv, now=NOW
        ).folder
    )
    queues = tmp_path / "colas.csv"
    queues.write_text(
        "\n".join(
            [
                QUEUE_HEADER,
                "V01;1;L7;00:02:00;6;no;",
                "V01;2;L7;00:05:30;10;no;",
                "V02;1;L7;00:02:00;3;no;",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    folder = build_observations(
        workspace,
        case,
        counts_folder=counts,
        queue_csv=queues,
        inventory_folder=inventory,
        days_folder=days,
        purpose="ajuste",
        now=NOW,
    )
    built = read_observations(folder / "observaciones.json")
    assert [p.period_id for p in built.periods] == ["V01-0730"]
    period = built.periods[0]
    assert period.queues == {"L7": 8.0}
    assert period.volumes["L7-L2"] == 12 * 4  # el par, como lo cuenta el software
    assert period.volumes["L7-L8"] == 12 * 4  # aunque se reparta en 4 carriles
    assert len(period.volumes) == 11
    assert built.volume_units["L7-L8"] == ["M02", "M03", "M04", "M05"]
    assert "M10" not in {m for members in built.volume_units.values() for m in members}
    held = build_observations(
        workspace,
        case,
        counts_folder=counts,
        queue_csv=queues,
        inventory_folder=inventory,
        days_folder=days,
        purpose="comprobacion",
        now=datetime(2026, 11, 21, 12, 1, tzinfo=UTC),
    )
    assert [p.day for p in read_observations(held / "observaciones.json").periods] == [
        date(2026, 11, 3).isoformat()
    ]


# --- P1 a P4, aprobadas por el PO tras el ensayo de F3 -------------------------------------------


def test_volume_error_is_weighted_by_the_observed_count() -> None:
    """P2: un par de 5 vehículos con 100 % de error no pesa como uno de 300."""
    observed = {("P1", "L7-L8"): 300, ("P1", "L1-L8"): 5}
    simulated = {("P1", "L7-L8"): 300.0, ("P1", "L1-L8"): 10.0}
    summary = volume_summary(observed, simulated, {"P1": 0.25})
    assert summary.weighted_error == pytest.approx(5 / 305)
    assert summary.mean_relative_error == pytest.approx(0.5)  # se informa aparte
    assert score(summary, queue_summary({}, {}), ScoreWeights(volume=1, queue=0)) == (
        pytest.approx(5 / 305)
    )
    nothing = volume_summary({("P1", "L1-L8"): 0}, {("P1", "L1-L8"): 3.0}, {"P1": 0.25})
    assert nothing.weighted_error is None


def test_candidates_within_the_noise_are_equivalent_and_the_nearest_wins() -> None:
    """P3: dentro del margen gana el más cercano a los valores iniciales."""
    scores = {0: 0.30, 1: 0.20, 2: 0.24, 3: 0.50}
    distances = {0: 0.0, 1: 0.9, 2: 0.4, 3: 0.1}
    tight = choose(scores, distances, 0.0)
    assert tight is not None
    assert (tight.lowest, tight.equivalents, tight.chosen) == (1, (1,), 1)
    loose = choose(scores, distances, 0.05)
    assert loose is not None
    assert (loose.equivalents, loose.chosen) == ((1, 2), 2)
    wide = choose(scores, distances, 0.1)
    assert wide is not None
    assert wide.chosen == 0  # los datos no justifican moverse de los valores iniciales
    assert choose({}, {}, 0.1) is None


def test_distance_to_initial_uses_each_range() -> None:
    config = _config()
    assert distance_to_initial({("passenger", "tau"): 1.0}, config.parameters) == 0.0
    assert distance_to_initial({("passenger", "tau"): 1.5}, config.parameters) == (
        pytest.approx(0.5 / 0.7)
    )


def test_noise_band_holds_out_each_seed_as_the_observation() -> None:
    config = _config().model_copy(update={"sumo_seeds": [1, 2, 3, 4]})
    observations = _observations()
    same = {(0, "P1", s): _outcome(50, 8.0) for s in (1, 2, 3, 4)}
    assert noise_band(0, observations, config, same) == 0.0
    spread = {(0, "P1", s): _outcome(40 + 5 * s, 6.0 + s) for s in (1, 2, 3, 4)}
    band = noise_band(0, observations, config, spread)
    assert band is not None
    assert band > 0
    few = {(0, "P1", s): _outcome(50, 8.0) for s in (1, 2)}
    assert noise_band(0, observations, config, few) is None


def test_each_parameter_is_reported_as_the_range_of_the_equivalents() -> None:
    """Acordado tras el ensayo sin saturar: rango, e identificado solo si es angosto."""
    config = _config()  # tau de 0.8 a 1.5
    narrow = parameter_ranges(
        [{("passenger", "tau"): 1.28}, {("passenger", "tau"): 1.49}], config.parameters
    )
    assert (narrow[0].low, narrow[0].high, narrow[0].identified) == (1.28, 1.49, True)
    wide = parameter_ranges(
        [{("passenger", "tau"): 0.85}, {("passenger", "tau"): 1.45}], config.parameters
    )
    assert not wide[0].identified
    assert parameter_ranges([], config.parameters) == []
