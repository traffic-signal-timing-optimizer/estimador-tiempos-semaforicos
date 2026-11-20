"""Simular los planes de una comparación (DEV20 F2; HU12; D4, D7 y D9 de F0).

Cada plan distinto de un escenario se simula con cada semilla de la comparación, con las mismas
piezas de la búsqueda (DEV14) y de la validación (DEV16 F4): compilar y publicar el programa
(DEV03), preparar las entradas (DEV06), correr SUMO (DEV07) y medir (DEV19). Cada corrida queda como
``SeedRun`` (``evaluacion.compare``), con la huella de la **demanda materializada** (el archivo de
demanda de las entradas) y la de la **red**, para comprobar después que todas las alternativas de un
escenario y semilla usaron las mismas (D4).

- **Sin repetir:** un mismo plan en el mismo escenario y semilla se simula una vez, aunque lo den
  dos alternativas (por ejemplo, el modelo y el plan vigente).
- **Fallos sin reemplazo (D7):** una corrida que falla, o que no se puede medir, queda registrada
  así, con su motivo. No se vuelve a intentar ni se cambia por otra.
- **Bitácora:** cada programa y cada semilla se anotan, una línea JSON, en cuanto terminan. Si el
  proceso se corta, otra llamada con la misma bitácora sigue donde quedó. La primera línea dice de
  qué comparación es; una bitácora de otra se rechaza.
- **En paralelo:** ``workers`` corridas a la vez; antes de cada una se consulta ``can_start``.
- **Costo de evaluación (I14):** cada semilla anota cuántos segundos tardó (preparar, simular y
  medir). No entra en la huella del resultado: depende del equipo.
"""

import json
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import Field

from semaforo.caso.network_map import NetworkMap
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.protocol import Protocol
from semaforo.dominio.scenario import Scenario
from semaforo.evaluacion.compare import SeedRun, failed_seed_run, seed_run
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.run_metrics import evaluate_run
from semaforo.referencias.selection import IncidentPolicy, seed_outcome
from semaforo.simulacion.compiler import compile_program, publish_program
from semaforo.simulacion.demand_inputs import RouteTable, VehicleTypes
from semaforo.simulacion.prepare import DEMAND_FILE, PreparationRequest, publish_inputs
from semaforo.simulacion.run_inputs import run_inputs, verify_inputs
from semaforo.simulacion.runner import find_sumo
from semaforo.trazabilidad.paths import check_relative_path

__all__ = ["JOURNAL_VERSION", "PlannedRun", "RunRecord", "RunSetup", "simulate_plans"]

JOURNAL_VERSION = "1.0.0"
_WAIT_S = 5.0
_lock = threading.Lock()


@dataclass(frozen=True)
class RunSetup:
    """Lo fijo de las simulaciones: caso, escenarios, protocolo y dónde se publica."""

    case: Case
    case_dir: Path
    network_map: NetworkMap
    scenarios: Mapping[str, Scenario]
    routes: RouteTable
    vehicle_types: VehicleTypes
    protocol: Protocol
    policy: IncidentPolicy
    programs_root: Path
    inputs_root: Path
    runs_root: Path
    sumo_options: Mapping[str, float | bool]
    sumo: Path | None = None


@dataclass(frozen=True)
class PlannedRun:
    """Un plan distinto de un escenario: su clave y la duración de cada tramo."""

    scenario_id: str
    plan_key: str
    plan_s: Mapping[str, float]


class RunRecord(FrozenModel):
    """Una semilla simulada: lo medido, de dónde salió y cuánto tardó."""

    run: SeedRun
    inputs_dir: str | None
    wall_s: float = Field(ge=0)


def _canonical(data: object) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _append(path: Path, data: Mapping[str, object]) -> None:
    with _lock, path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(_canonical(data) + "\n")
        stream.flush()


def _bad(message: str) -> EvaluacionError:
    return EvaluacionError(ErrorCode.INPUT_SCHEMA, message, "journal")


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("no es un objeto")
    return cast("dict[str, object]", value)


def _open_journal(
    path: Path, identity: Mapping[str, object]
) -> tuple[dict[str, Path], dict[tuple[str, str, int], RunRecord]]:
    """Lo ya anotado (programas y semillas); si la bitácora no existe, la crea con su encabezado.

    Raises:
        EvaluacionError: INPUT_SCHEMA si es de otra comparación, está dañada o apunta fuera de su
            raíz.
    """
    programs: dict[str, Path] = {}
    records: dict[tuple[str, str, int], RunRecord] = {}
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        _append(path, {"type": "header", "identity": dict(identity)})
        return programs, records
    lines = path.read_bytes().split(b"\n")
    try:
        # Una última línea sin terminar (el proceso murió al escribirla) se ignora.
        parsed = [_object(json.loads(line)) for line in lines[:-1] if line.strip()]
    except ValueError as error:
        raise _bad("la bitácora tiene una línea que no es un objeto JSON") from error
    if not parsed or parsed[0].get("type") != "header":
        raise _bad("la bitácora no empieza con su encabezado")
    if parsed[0].get("identity") != json.loads(_canonical(dict(identity))):
        raise _bad("la bitácora es de otra comparación")
    for line in parsed[1:]:
        kind = line.get("type")
        if kind == "program":
            try:
                programs[str(line["key"])] = Path(check_relative_path(str(line["program_dir"])))
            except (KeyError, ValueError) as error:
                raise _bad(f"una línea de programa no sirve: {error}") from error
        elif kind == "seed":
            try:
                record = RunRecord.model_validate(line["record"])
            except (KeyError, ValueError) as error:
                raise _bad(f"una línea de semilla no sirve: {error}") from error
            run = record.run
            records[(run.scenario_id, run.plan_key, run.seed)] = record
        else:
            raise _bad(f"línea de tipo desconocido: {kind}")
    return programs, records


def _run_one(setup: RunSetup, job: PlannedRun, seed: int, program: Path, sumo: Path) -> RunRecord:
    started = time.perf_counter()
    scenario = setup.scenarios[job.scenario_id]
    request = PreparationRequest(
        case=setup.case,
        case_dir=setup.case_dir,
        scenario=scenario,
        routes=setup.routes,
        vehicle_types=setup.vehicle_types,
        program_dir=program,
        sumo_seed=seed,
        sumo_options=setup.sumo_options,
    )
    inputs = publish_inputs(setup.inputs_root, request)
    relative = inputs.relative_to(setup.inputs_root).as_posix()
    inputs_manifest = verify_inputs(inputs)
    manifest = run_inputs(inputs, setup.runs_root, sumo=sumo).manifest

    def done(run: SeedRun) -> RunRecord:
        return RunRecord(run=run, inputs_dir=relative, wall_s=time.perf_counter() - started)

    if manifest.status != "succeeded":
        return done(
            failed_seed_run(
                job.scenario_id,
                job.plan_key,
                seed,
                run_id=manifest.run_id,
                run_status=manifest.status,
                reason=f"la corrida terminó con estado {manifest.status}",
            )
        )
    try:
        metrics = evaluate_run(
            inputs, setup.runs_root, manifest.run_id, setup.case, setup.protocol, scenario=scenario
        )
    except DomainError as error:
        return done(
            failed_seed_run(
                job.scenario_id,
                job.plan_key,
                seed,
                run_id=manifest.run_id,
                run_status="evaluation_failed",
                reason=error.message,
            )
        )
    outcome = seed_outcome(seed, metrics, setup.policy)
    return done(
        seed_run(
            metrics,
            plan_key=job.plan_key,
            routes_sha256=inputs_manifest.files[DEMAND_FILE],
            network_sha256=inputs_manifest.network.sha256,
            incident_class=outcome.incident_class,
        )
    )


def simulate_plans(  # noqa: PLR0913  (los opcionales son de solo palabra clave)
    setup: RunSetup,
    plans: Sequence[PlannedRun],
    seeds: Sequence[int],
    journal: Path,
    identity: Mapping[str, object],
    *,
    workers: int = 4,
    can_start: Callable[[], bool] | None = None,
    progress: Callable[[RunRecord, int, int], None] | None = None,
) -> list[RunRecord]:
    """Simula cada plan con cada semilla y devuelve todas las semillas, también las fallidas.

    Raises:
        EvaluacionError: INPUT_SCHEMA si no hay procesos, un plan se repite o la bitácora es de
            otra comparación o está dañada.
        DomainError: lo que lanzan la compilación del programa o la preparación de las entradas
            (no es culpa de un plan: se detiene todo).
    """
    if workers < 1:
        raise EvaluacionError(ErrorCode.INPUT_SCHEMA, "workers debe ser mayor que cero", "workers")
    unique: dict[tuple[str, str], PlannedRun] = {}
    for plan in plans:
        key = (plan.scenario_id, plan.plan_key)
        if key in unique and dict(unique[key].plan_s) != dict(plan.plan_s):
            raise EvaluacionError(
                ErrorCode.INPUT_SCHEMA, f"dos planes distintos con la misma clave: {key}", "plans"
            )
        unique[key] = plan
    programs, records = _open_journal(journal, identity)
    for (_, key), plan in sorted(unique.items()):
        if key not in programs:
            program = compile_program(setup.case, setup.network_map, plan.plan_s)
            folder = publish_program(setup.programs_root, setup.case, program)
            relative = folder.relative_to(setup.programs_root).as_posix()
            _append(journal, {"type": "program", "key": key, "program_dir": relative})
            programs[key] = Path(relative)
    jobs = [
        (plan, seed)
        for _, plan in sorted(unique.items())
        for seed in seeds
        if (plan.scenario_id, plan.plan_key, seed) not in records
    ]
    total = len(unique) * len(seeds)
    sumo = setup.sumo if setup.sumo is not None else find_sumo()
    stop = threading.Event()

    def work(job: PlannedRun, seed: int) -> None:
        while can_start is not None and not stop.is_set() and not can_start():
            stop.wait(_WAIT_S)
        if stop.is_set():
            return
        record = _run_one(setup, job, seed, setup.programs_root / programs[job.plan_key], sumo)
        _append(journal, {"type": "seed", "record": record.model_dump(mode="json")})
        with _lock:
            records[(job.scenario_id, job.plan_key, seed)] = record
            done = len(records)
        if progress is not None:
            progress(record, done, total)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, job, seed) for job, seed in jobs]
        try:
            for future in futures:
                future.result()
        except BaseException:
            stop.set()
            raise
    wanted = {(p.scenario_id, p.plan_key, s) for p in unique.values() for s in seeds}
    return [records[key] for key in sorted(records) if key in wanted]
