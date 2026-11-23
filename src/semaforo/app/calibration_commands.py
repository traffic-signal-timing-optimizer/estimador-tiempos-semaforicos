"""Calibración de SUMO (DEV23 F2): observaciones, simulación de candidatos y elección.

Piezas, de lo observado a lo elegido:

- ``build_observations``: arma lo observado de un grupo de días (ajuste o comprobación) a partir
  de los aforos publicados, las colas contadas en el video, el inventario y el reparto de días
  congelado. Cada día debe ser del grupo pedido (candado de DEV22).
- ``simulate_period``: simula un periodo con unos tipos de vehículo y una semilla, con las mismas
  piezas de siempre (preparar entradas, correr SUMO, medir), y devuelve los vehículos que cruzaron
  por movimiento y la cola al terminar el rojo por acceso.
- ``run_calibration``: simula cada candidato en cada periodo con cada semilla, anota cada intento
  en una bitácora (si se corta, sigue donde quedó), puntúa y publica todos los candidatos y los
  tipos del elegido. **Un candidato con una semilla fallida no puede ganar** (sin reemplazo, como
  en DEV20): queda registrado con su motivo.
- **Empate dentro del ruido (P3):** el margen es la desviación de la puntuación del candidato de
  menor puntuación cuando cada una de sus semillas hace de «observación» y las demás de
  simulación (``noise_band``). Un periodo de campo es una sola realización, como una semilla.
  Los que quedan dentro del margen son equivalentes y gana el más cercano a los valores iniciales.
- **Muchos periodos (P4):** con menos de ``ADVISED_PERIODS`` periodos de ajuste el resultado lo
  advierte; no se bloquea.

Solo se ajusta con observaciones de ajuste: con las de comprobación el comando se niega (QA12).
"""

import csv
import hashlib
import io
import json
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import fmean, stdev
from typing import Any, Literal

from pydantic import ValidationError

from semaforo.app.plan_commands import read_current_program
from semaforo.app.video_commands import read_inventory_spans
from semaforo.caso.calibration_file import calibration_issues, read_calibration
from semaforo.caso.case_validation import read_case
from semaforo.caso.field_count_file import read_case_field_count
from semaforo.caso.json_input import read_json
from semaforo.caso.network_map import build_network_map
from semaforo.datos.queue_observations import aggregate_queues, read_queue_cycles
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.calibration import (
    CalibrationConfig,
    CalibrationObservations,
    CalibrationPeriod,
    DemandFlow,
    QueuePoint,
    choose,
    distance_to_initial,
    parameter_ranges,
    queue_summary,
    sample_candidates,
    score,
    volume_summary,
)
from semaforo.dominio.case import Case, canonical_sha256
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.field_count import FieldCount, count_pairs
from semaforo.dominio.protocol import Protocol, parse_protocol
from semaforo.dominio.scenario import Scenario, parse_scenario
from semaforo.dominio.timing import Timing, reconstruct
from semaforo.evaluacion.calibration_metrics import count_crossings, green_starts, queue_at_greens
from semaforo.evaluacion.run_metrics import evaluate_run
from semaforo.simulacion.calibration_types import apply_candidate
from semaforo.simulacion.demand_inputs import (
    RouteTable,
    VehicleTypes,
    read_routes,
    read_vehicle_types,
)
from semaforo.simulacion.prepare import PreparationRequest, publish_inputs
from semaforo.simulacion.reconcile import reconcile_run
from semaforo.simulacion.run_inputs import run_inputs
from semaforo.simulacion.runner import fcd_file, find_sumo
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "CALIBRATION_ROOT",
    "SUMO_OPTIONS",
    "CalibrationResult",
    "CalibrationSetup",
    "PeriodOutcome",
    "build_observations",
    "candidate_result",
    "load_setup",
    "noise_band",
    "pair_units",
    "period_scenario",
    "read_observations",
    "run_calibration",
    "simulate_period",
]

CALIBRATION_ROOT = Path("derivados") / "calibraciones"
MANIFEST_FILE = "manifiesto.json"
OBSERVATIONS_FILE = "observaciones.json"
RESULT_FILE = "resultado.json"
TYPES_FILE = "tipos_calibrados.json"
SHARED = Path("escenarios")
SUMO_OPTIONS: dict[str, float | bool] = {
    "lateral-resolution": 0.8,
    "collision.check-junctions": True,
}
"""Las mismas opciones de SUMO de las corridas de DEV14 a DEV20 (modelo de subcarriles)."""
WARMUP_S = 300.0
DRAIN_S = 300.0
DEMAND_SEED = 1
SHORT_HASH_CHARS = 8
ADVISED_PERIODS = 8
"""P4 (aprobada tras F3): conviene al menos 8 periodos de ajuste de días distintos."""
_lock = threading.Lock()


class _Published(FrozenModel):
    model_config = FrozenModel.model_config | {"extra": "ignore"}

    case_id: str
    files: dict[str, str]


# --- lo fijo de las simulaciones -----------------------------------------------------------------


@dataclass(frozen=True)
class CalibrationSetup:
    """Lo que no cambia entre candidatos: caso, red, rutas, tipos base, programa y protocolo."""

    case: Case
    case_dir: Path
    routes: RouteTable
    base_types: VehicleTypes
    program_dir: Path
    protocol: Protocol
    timing: Timing
    inputs_root: Path
    runs_root: Path
    sumo: Path | None


def load_setup(
    workspace: Path,
    case_path: Path,
    program_folder: Path,
    protocol_path: Path,
    sumo: Path | None = None,
) -> CalibrationSetup:
    """Lee el caso, las rutas y los tipos (``escenarios/<caso>``), el programa y el protocolo.

    Raises:
        DomainError: si algo no se puede leer, el programa es de otro caso o la red no encaja.
    """
    case = read_case(case_path)
    if case.network is None:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el caso no declara su red", "network")
    network_map = build_network_map(case_path.parent / case.network.path, case)
    if not network_map.is_complete:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la red no encaja con el caso", "network")
    shared = workspace / SHARED / case.case_id
    return CalibrationSetup(
        case=case,
        case_dir=case_path.parent,
        routes=read_routes(shared / "rutas.json"),
        base_types=read_vehicle_types(shared / "tipos.json"),
        program_dir=program_folder,
        protocol=parse_protocol(read_json(protocol_path, "protocolo")),
        timing=reconstruct(case, read_current_program(program_folder, case)),
        inputs_root=workspace / "derivados" / "entradas",
        runs_root=workspace / "ejecuciones",
        sumo=sumo,
    )


def period_scenario(
    case: Case, observations: CalibrationObservations, period: CalibrationPeriod
) -> Scenario:
    """El escenario de un periodo observado: su demanda, con calentamiento y vaciado de 5 min.

    Los movimientos sin flujo observado (por ejemplo, los no contados en campo) van en 0.
    """
    start = datetime.fromisoformat(period.start)
    end = datetime.fromisoformat(period.end)
    flows = {flow.movement_id: flow for flow in period.demand}
    demand = [
        {
            "movement_id": m.id,
            "flow_vph": flows[m.id].flow_vph if m.id in flows else 0,
            "composition": flows[m.id].composition if m.id in flows else None,
        }
        for m in case.movements
    ]
    field = observations.origin == "field"
    source = "OBS-" + hashlib.sha256(period.period_id.encode()).hexdigest()[:SHORT_HASH_CHARS]
    data = {
        "scenario_id": f"CAL-{source}",
        "case_id": case.case_id,
        "case_version": case.case_version,
        "origin": "field_derived" if field else "synthetic",
        "group_id": f"CAL-{period.day}",
        "source_ids": [source],
        "request": {
            "request_id": f"SOL-{source}",
            "case_id": case.case_id,
            "case_version": case.case_version,
            "origin": "field" if field else "synthetic",
            "observation_start": period.start,
            "observation_end": period.end,
            "source_ids": [source],
            "demand": demand,
        },
        "boundary_policy_id": case.boundary_policy_id,
        "warmup_s": WARMUP_S,
        "measure_s": (end - start).total_seconds(),
        "drain_max_s": DRAIN_S,
        "demand_seed": DEMAND_SEED,
        "demand_artifact": None,
    }
    return parse_scenario(data)


# --- una simulación ------------------------------------------------------------------------------


class PeriodOutcome(FrozenModel):
    """Lo medido en un periodo con un candidato y una semilla, o por qué falló."""

    status: Literal["succeeded", "failed"]
    reason: str | None
    run_id: str | None
    volumes: dict[str, int]
    queues: dict[str, float | None]
    teleports: int
    wall_s: float


def simulate_period(  # noqa: PLR0913, PLR0917  (lo fijo, los tipos, el periodo y la semilla)
    setup: CalibrationSetup,
    types: VehicleTypes,
    scenario: Scenario,
    queue_points: list[QueuePoint],
    seed: int,
    sumo: Path,
) -> PeriodOutcome:
    """Simula ``scenario`` con ``types`` y ``seed`` y mide volúmenes y colas como en el video."""
    started = time.perf_counter()
    request = PreparationRequest(
        case=setup.case,
        case_dir=setup.case_dir,
        scenario=scenario,
        routes=setup.routes,
        vehicle_types=types,
        program_dir=setup.program_dir,
        sumo_seed=seed,
        sumo_options=SUMO_OPTIONS,
    )
    inputs = publish_inputs(setup.inputs_root, request)
    manifest = run_inputs(inputs, setup.runs_root, sumo=sumo).manifest

    def failed(reason: str) -> PeriodOutcome:
        return PeriodOutcome(
            status="failed",
            reason=reason,
            run_id=manifest.run_id,
            volumes={},
            queues={},
            teleports=0,
            wall_s=time.perf_counter() - started,
        )

    if manifest.status != "succeeded":
        return failed(f"la corrida terminó con estado {manifest.status}")
    try:
        metrics = evaluate_run(
            inputs, setup.runs_root, manifest.run_id, setup.case, setup.protocol, scenario=scenario
        )
        reconciliation = reconcile_run(inputs, setup.runs_root, manifest.run_id)
    except DomainError as error:
        return failed(error.message)
    fcd = fcd_file(setup.runs_root / manifest.run_id / "outputs")
    series = None if metrics.zone is None else metrics.zone.queue_series
    if fcd is None or series is None:
        return failed("la corrida no tiene la FCD de la zona")
    window = (scenario.warmup_s, scenario.warmup_s + scenario.measure_s)
    movement_of = {o.vehicle_id: o.movement_id for o in reconciliation.outcomes}
    volumes = count_crossings(fcd, setup.case, movement_of, window)
    queues = {
        point.entry_line: queue_at_greens(
            series, point.approach_id, green_starts(setup.timing, point.green_group, *window)
        )
        for point in queue_points
    }
    return PeriodOutcome(
        status="succeeded",
        reason=None,
        run_id=manifest.run_id,
        volumes=volumes,
        queues=queues,
        teleports=metrics.teleports_total,
        wall_s=time.perf_counter() - started,
    )


# --- la calibración ------------------------------------------------------------------------------


class CandidateResult(FrozenModel):
    """Un candidato: sus valores, lo que se midió, su puntuación y si puede ganar."""

    index: int
    values: dict[str, float]
    runs: int
    failed: int
    teleports: int
    volume_weighted_error: float | None
    volume_mean_relative_error: float | None
    volume_mean_geh: float | None
    queue_mean_abs_error_veh: float | None
    score: float | None
    distance_to_initial: float
    eligible: bool
    reasons: list[str]


class CalibrationResult(FrozenModel):
    """Resumen de ``calibrate run``. Las rutas son relativas al espacio de trabajo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    case_id: str
    origin: Literal["field", "synthetic_truth"]
    candidates: int
    runs: int
    failed_runs: int
    best: int | None
    best_values: dict[str, float] | None
    best_score: float | None
    lowest: int | None
    noise_band: float | None
    equivalents: list[int]
    ranges: list[dict[str, object]]
    warnings: list[str]
    folder: str


def run_calibration(  # noqa: PLR0913  (cada opción va por nombre; un recorrido largo)
    workspace: Path,
    case_path: Path,
    observations_path: Path,
    *,
    program_folder: Path,
    protocol_path: Path,
    workers: int = 4,
    sumo: Path | None = None,
    candidate_limit: int | None = None,
    now: datetime | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> CalibrationResult:
    """Simula los candidatos con las observaciones de ajuste, elige el mejor y publica todo.

    Raises:
        DomainError: INPUT_SCHEMA si la configuración no sirve para el caso o las observaciones
            no son de ajuste o de este caso; SPLIT_LEAKAGE si son de comprobación; lo que lance
            la lectura de las piezas fijas.
        TrazabilidadError: RUN_EXISTS si la publicación ya existe.
    """
    observations = read_observations(observations_path)
    if observations.purpose != "ajuste":
        raise DomainError(
            ErrorCode.SPLIT_LEAKAGE,
            "se ajusta solo con observaciones de ajuste; las de comprobación quedan reservadas",
            "observations",
        )
    setup = load_setup(workspace, case_path, program_folder, protocol_path, sumo)
    config = read_calibration(case_path)
    issues = calibration_issues(setup.case, config)
    if issues:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "; ".join(issues), "calibracion")
    if (observations.case_id, observations.case_version) != (
        setup.case.case_id,
        setup.case.case_version,
    ):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "las observaciones son de otro caso o versión", "observations"
        )
    candidates = sample_candidates(config)[: candidate_limit or None]
    scenarios = {
        p.period_id: period_scenario(setup.case, observations, p) for p in observations.periods
    }
    identity = {
        "config_sha256": _sha(config.model_dump_json()),
        "observations_sha256": sha256_file(observations_path),
        "program": program_folder.name,
        "protocol_sha256": sha256_file(protocol_path),
        "types_sha256": _sha(setup.base_types.model_dump_json()),
        "candidates": len(candidates),
    }
    key = _sha(json.dumps(identity, sort_keys=True))[:16]
    journal = workspace / CALIBRATION_ROOT / setup.case.case_id / "bitacoras" / f"{key}.jsonl"
    done = _read_journal(journal, identity)
    jobs = [
        (index, period_id, seed)
        for index in range(len(candidates))
        for period_id in sorted(scenarios)
        for seed in config.sumo_seeds
        if (index, period_id, seed) not in done
    ]
    binary = sumo if sumo is not None else find_sumo()
    total = len(candidates) * len(scenarios) * len(config.sumo_seeds)

    def work(job: tuple[int, str, int]) -> None:
        index, period_id, seed = job
        types = apply_candidate(setup.base_types, candidates[index])
        outcome = simulate_period(
            setup, types, scenarios[period_id], config.queue_points, seed, binary
        )
        line = {
            "candidate": index,
            "period": period_id,
            "seed": seed,
            "outcome": outcome.model_dump(mode="json"),
        }
        with _lock:
            with journal.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(line, sort_keys=True) + "\n")
            done[index, period_id, seed] = outcome
            count = len(done)
        if progress is not None:
            progress(count, total)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for future in [pool.submit(work, job) for job in jobs]:
            future.result()
    results = [
        candidate_result(index, candidates[index], observations, config, done)
        for index in range(len(candidates))
    ]
    eligible = {r.index: r for r in results if r.eligible and r.score is not None}
    lowest = min(eligible.values(), key=lambda r: (r.score, r.index)) if eligible else None
    band = None if lowest is None else noise_band(lowest.index, observations, config, done)
    choice = choose(
        {i: r.score for i, r in eligible.items() if r.score is not None},
        {i: r.distance_to_initial for i, r in eligible.items()},
        band or 0.0,
    )
    best = None if choice is None else eligible[choice.chosen]
    warnings: list[str] = []
    if len(observations.periods) < ADVISED_PERIODS:
        warnings.append(
            f"solo {len(observations.periods)} periodos de ajuste; se aconsejan "
            f"{ADVISED_PERIODS} o más de días distintos (P4)"
        )
    if band is None and lowest is not None:
        warnings.append("con menos de 3 semillas no se puede medir el ruido: no hay empates")
    ranges = [
        r.model_dump(mode="json")
        for r in parameter_ranges(
            [] if choice is None else [candidates[i] for i in choice.equivalents],
            config.parameters,
        )
    ]
    selection: dict[str, object] = {
        "lowest": None if choice is None else choice.lowest,
        "noise_band": band,
        "equivalents": [] if choice is None else list(choice.equivalents),
        "ranges": ranges,
        "warnings": warnings,
    }
    folder = _publish_result(
        workspace, setup, config, observations, identity, results, best, candidates, now, selection
    )
    return CalibrationResult(
        case_id=setup.case.case_id,
        origin=observations.origin,
        candidates=len(results),
        runs=total,
        failed_runs=sum(r.failed for r in results),
        best=None if best is None else best.index,
        best_values=None if best is None else best.values,
        best_score=None if best is None else best.score,
        lowest=None if choice is None else choice.lowest,
        noise_band=band,
        equivalents=[] if choice is None else list(choice.equivalents),
        ranges=ranges,
        warnings=warnings,
        folder=folder.relative_to(workspace).as_posix(),
    )


def _simulated(
    observations: CalibrationObservations,
    runs: Mapping[str, list["PeriodOutcome"]],
) -> tuple[dict[tuple[str, str], float], dict[tuple[str, str], float]]:
    """Volúmenes por unidad y colas por línea, promediados sobre las corridas de cada periodo."""
    volumes: dict[tuple[str, str], float] = {}
    queues: dict[tuple[str, str], float] = {}
    for period in observations.periods:
        good = runs.get(period.period_id, [])
        if not good:
            continue
        for unit in period.volumes:
            members = observations.volume_units[unit]
            volumes[period.period_id, unit] = fmean(
                sum(o.volumes.get(movement, 0) for movement in members) for o in good
            )
        for line in period.queues:
            measured = [v for o in good if (v := o.queues.get(line)) is not None]
            if measured:
                queues[period.period_id, line] = fmean(measured)
    return volumes, queues


def _hours(observations: CalibrationObservations) -> dict[str, float]:
    return {
        p.period_id: (
            datetime.fromisoformat(p.end) - datetime.fromisoformat(p.start)
        ).total_seconds()
        / 3600
        for p in observations.periods
    }


def _good_runs(
    index: int,
    observations: CalibrationObservations,
    config: CalibrationConfig,
    done: Mapping[tuple[int, str, int], "PeriodOutcome"],
) -> dict[str, dict[int, "PeriodOutcome"]]:
    return {
        p.period_id: {
            seed: done[index, p.period_id, seed]
            for seed in config.sumo_seeds
            if (index, p.period_id, seed) in done
            and done[index, p.period_id, seed].status == "succeeded"
        }
        for p in observations.periods
    }


MIN_SEEDS_FOR_NOISE = 3


def noise_band(
    index: int,
    observations: CalibrationObservations,
    config: CalibrationConfig,
    done: Mapping[tuple[int, str, int], "PeriodOutcome"],
) -> float | None:
    """Cuánto varía la puntuación de un candidato si lo observado fuera otra realización (P3).

    Cada semilla hace de «observación», en las mismas unidades, líneas y periodos que lo
    observado, y las demás semillas del mismo candidato, de simulación. El margen es la desviación
    estándar de esas puntuaciones. Con menos de 3 semillas completas, ``None``.
    """
    good = _good_runs(index, observations, config, done)
    seeds = [s for s in config.sumo_seeds if all(s in runs for runs in good.values())]
    if len(seeds) < MIN_SEEDS_FOR_NOISE:
        return None
    hours = _hours(observations)
    scores: list[float] = []
    for held in seeds:
        observed_volumes: dict[tuple[str, str], int] = {}
        observed_queues: dict[tuple[str, str], float] = {}
        for period in observations.periods:
            run = good[period.period_id][held]
            for unit in period.volumes:
                members = observations.volume_units[unit]
                observed_volumes[period.period_id, unit] = sum(
                    run.volumes.get(m, 0) for m in members
                )
            for line in period.queues:
                if (value := run.queues.get(line)) is not None:
                    observed_queues[period.period_id, line] = value
        others = {
            pid: [o for s, o in runs.items() if s != held and s in seeds]
            for pid, runs in good.items()
        }
        sim_volumes, sim_queues = _simulated(observations, others)
        value = score(
            volume_summary(observed_volumes, sim_volumes, hours),
            queue_summary(observed_queues, sim_queues),
            config.weights,
        )
        if value is not None:
            scores.append(value)
    return stdev(scores) if len(scores) >= MIN_SEEDS_FOR_NOISE else None


def candidate_result(
    index: int,
    values: Mapping[tuple[str, str], float],
    observations: CalibrationObservations,
    config: CalibrationConfig,
    done: Mapping[tuple[int, str, int], "PeriodOutcome"],
) -> CandidateResult:
    outcomes = [
        done[index, p.period_id, seed]
        for p in observations.periods
        for seed in config.sumo_seeds
        if (index, p.period_id, seed) in done
    ]
    failed = [o for o in outcomes if o.status != "succeeded"]
    good = _good_runs(index, observations, config, done)
    sim_volumes, sim_queues = _simulated(
        observations, {pid: list(runs.values()) for pid, runs in good.items()}
    )
    hours = _hours(observations)
    observed_volumes = {
        (p.period_id, m): c for p in observations.periods for m, c in p.volumes.items()
    }
    observed_queues = {
        (p.period_id, line): q for p in observations.periods for line, q in p.queues.items()
    }
    volumes = volume_summary(observed_volumes, sim_volumes, hours)
    queues = queue_summary(observed_queues, sim_queues)
    reasons = [o.reason or "falló" for o in failed]
    expected = len(observations.periods) * len(config.sumo_seeds)
    if len(outcomes) < expected:
        reasons.append(f"faltan {expected - len(outcomes)} simulaciones")
    value = score(volumes, queues, config.weights)
    if value is None:
        reasons.append("sin puntuación: falta volumen o cola comparable")
    return CandidateResult(
        index=index,
        values={f"{c}.{a}": v for (c, a), v in values.items()},
        runs=len(outcomes),
        failed=len(failed),
        teleports=sum(o.teleports for o in outcomes),
        volume_weighted_error=volumes.weighted_error,
        volume_mean_relative_error=volumes.mean_relative_error,
        volume_mean_geh=volumes.mean_geh if volumes.items else None,
        queue_mean_abs_error_veh=queues.mean_abs_error_veh,
        score=value,
        distance_to_initial=distance_to_initial(values, config.parameters),
        eligible=not reasons,
        reasons=reasons,
    )


def _publish_result(  # noqa: PLR0913, PLR0917  (todo lo que se publica)
    workspace: Path,
    setup: CalibrationSetup,
    config: CalibrationConfig,
    observations: CalibrationObservations,
    identity: Mapping[str, object],
    results: list[CandidateResult],
    best: CandidateResult | None,
    candidates: list[dict[tuple[str, str], float]],
    now: datetime | None,
    selection: Mapping[str, object],
) -> Path:
    body = {
        "schema_version": "1.0.0",
        "case_id": setup.case.case_id,
        "case_sha256": canonical_sha256(setup.case),
        "origin": observations.origin,
        "purpose": observations.purpose,
        "identity": dict(identity),
        "parameters": [p.model_dump(mode="json") for p in config.parameters],
        "weights": config.weights.model_dump(mode="json"),
        "sumo_seeds": config.sumo_seeds,
        "rule": "volumen con el error ponderado (P2); con una semilla fallida un candidato no es "
        "elegible (sin reemplazo); son equivalentes los elegibles a no más del margen de ruido "
        "del de menor puntuación (P3) y gana el más cercano a los valores iniciales; luego la "
        "menor puntuación y el índice menor",
        "candidates": [r.model_dump(mode="json") for r in results],
        "best": None if best is None else best.index,
        **selection,
    }
    files = {RESULT_FILE: _json(body)}
    if best is not None:
        types = apply_candidate(setup.base_types, candidates[best.index])
        files[TYPES_FILE] = (types.model_dump_json(indent=2) + "\n").encode("utf-8")
    return _publish(workspace, setup.case.case_id, files, now)


# --- observaciones -------------------------------------------------------------------------------


def read_observations(path: Path) -> CalibrationObservations:
    """Las observaciones de ``path`` (un ``observaciones.json``).

    Raises:
        DomainError: INPUT_SCHEMA si no se pueden leer o no cumplen su estructura.
    """
    try:
        return CalibrationObservations.model_validate(read_json(path, "observaciones"))
    except ValidationError as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "las observaciones no son válidas", OBSERVATIONS_FILE
        ) from error


def build_observations(  # noqa: PLR0913  (cada fuente va por nombre)
    workspace: Path,
    case_path: Path,
    *,
    counts_folder: Path,
    queue_csv: Path,
    inventory_folder: Path,
    days_folder: Path,
    purpose: Literal["ajuste", "comprobacion"],
    now: datetime | None = None,
) -> Path:
    """Arma y publica lo observado de los días de ``purpose``. Devuelve la carpeta publicada.

    Solo entran los periodos completos de los días de ese grupo en el reparto congelado.

    Raises:
        DomainError: INPUT_SCHEMA si no queda ningún periodo, falta el conteo de campo o algo no
            es de este caso.
        TrazabilidadError: si una publicación no está completa o cambió.
        CountImportError: si la hoja de colas no es válida.
    """
    from semaforo.app.field_commands import read_day_assignment  # noqa: PLC0415

    case = read_case(case_path)
    field_count = read_case_field_count(case_path)
    if field_count is None:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el caso no tiene conteo de campo", "case")
    groups = read_day_assignment(days_folder)
    counts = read_verified(counts_folder, MANIFEST_FILE, _Published, lambda m: m.files)
    periods_data = _member(counts_folder, counts, "periodos.json")["periods"]
    table = _member_bytes(counts_folder, counts, "aforos_por_movimiento.csv").decode("utf-8")
    totals: dict[tuple[str, str], int] = {}
    for row in csv.DictReader(io.StringIO(table)):
        key = (row["observation_id"], row["movement_id"])
        totals[key] = totals.get(key, 0) + int(row["count"])
    chosen = [
        p
        for p in periods_data
        if p["status"] == "complete" and groups.get(date.fromisoformat(p["start"][:10])) == purpose
    ]
    if not chosen:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, f"no hay periodos completos de días de {purpose}", "periods"
        )
    units = pair_units(case, field_count)
    _, spans = read_inventory_spans(inventory_folder)
    entry_lines = {line.id for line in field_count.lines if line.kind == "entry"}
    queue_bytes, cycles = read_queue_cycles(queue_csv, entry_lines)
    windows = {
        p["observation_id"]: (datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"]))
        for p in chosen
    }
    aggregate = aggregate_queues(cycles, {v: s.start for v, s in spans.items()}, windows)
    periods = [
        CalibrationPeriod(
            period_id=p["observation_id"],
            day=p["start"][:10],
            start=p["start"],
            end=p["end"],
            demand=[
                DemandFlow(
                    movement_id=m["movement_id"],
                    flow_vph=m["flow_vph"],
                    composition=m["composition"]
                    if all(v is not None for v in m["composition"].values())
                    else None,
                )
                for m in p["movements"]
            ],
            volumes={
                unit: sum(totals.get((p["observation_id"], m), 0) for m in members)
                for unit, members in units.items()
            },
            queues={
                line: q for (obs, line), q in aggregate.means.items() if obs == p["observation_id"]
            },
        )
        for p in chosen
    ]
    observations = CalibrationObservations(
        case_id=case.case_id,
        case_version=case.case_version,
        origin="field",
        purpose=purpose,
        volume_units=units,
        periods=periods,
        sources={
            "counts_manifest_sha256": sha256_file(counts_folder / MANIFEST_FILE),
            "inventory_manifest_sha256": sha256_file(inventory_folder / MANIFEST_FILE),
            "days_manifest_sha256": sha256_file(days_folder / MANIFEST_FILE),
            "queue_csv_sha256": hashlib.sha256(queue_bytes).hexdigest(),
            "queue_cycles_beyond_view": str(sum(aggregate.beyond_view.values())),
            "queue_cycles_unassigned": str(len(aggregate.unassigned)),
        },
    )
    files = {OBSERVATIONS_FILE: (observations.model_dump_json(indent=2) + "\n").encode("utf-8")}
    return _publish(workspace, case.case_id, files, now, sub="observaciones")


# --- ayudas --------------------------------------------------------------------------------------


def pair_units(case: Case, field_count: FieldCount) -> dict[str, list[str]]:
    """Las unidades de comparación de volumen: cada par de líneas y sus movimientos."""
    return {f"{p.entry}-{p.exit}": list(p.movements) for p in count_pairs(case, field_count)}


def _read_journal(
    path: Path, identity: Mapping[str, object]
) -> dict[tuple[int, str, int], PeriodOutcome]:
    """Lo ya simulado; si la bitácora no existe, la crea con su encabezado."""
    done: dict[tuple[int, str, int], PeriodOutcome] = {}
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"identity": dict(identity)}, sort_keys=True) + "\n", encoding="utf-8"
        )
        return done
    lines = path.read_text(encoding="utf-8").split("\n")
    header = json.loads(lines[0])
    if header.get("identity") != json.loads(json.dumps(dict(identity))):
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la bitácora es de otra calibración", "journal")
    for raw in lines[1:-1]:  # la última línea, si quedó a medias, se ignora
        if not raw.strip():
            continue
        line = json.loads(raw)
        done[int(line["candidate"]), str(line["period"]), int(line["seed"])] = (
            PeriodOutcome.model_validate(line["outcome"])
        )
    return done


def _member(folder: Path, manifest: _Published, name: str) -> dict[str, Any]:
    data = json.loads(_member_bytes(folder, manifest, name).decode("utf-8"))
    if not isinstance(data, dict):
        raise DomainError(ErrorCode.INPUT_SCHEMA, f"{name} no tiene el formato esperado", name)
    return data  # type: ignore[return-value]


def _member_bytes(folder: Path, manifest: _Published, name: str) -> bytes:
    raw = (folder / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest.files.get(name):
        raise TrazabilidadError(ErrorCode.HASH_MISMATCH, "un archivo fue modificado", name)
    return raw


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _json(data: object) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _publish(
    workspace: Path,
    case_id: str,
    files: dict[str, bytes],
    now: datetime | None,
    sub: str | None = None,
) -> Path:
    digest = _sha("".join(hashlib.sha256(d).hexdigest() for d in files.values()))
    moment = (utc_now() if now is None else now).astimezone(UTC)
    manifest = {
        "schema_version": "1.0.0",
        "created_at": moment.isoformat(),
        "case_id": case_id,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
    }
    root = workspace / CALIBRATION_ROOT / case_id
    if sub is not None:
        root = root / sub
    final = root / f"{moment:%Y%m%dT%H%M%SZ}_{digest[:SHORT_HASH_CHARS]}"
    try:
        publish_files(final, files | {MANIFEST_FILE: _json(manifest)})
    except FileExistsError as error:
        raise TrazabilidadError(
            ErrorCode.RUN_EXISTS, "ya existe una publicación igual: repita el comando", final.name
        ) from error
    return final
