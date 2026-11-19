"""Simular en SUMO los planes corregidos de la validación (DEV16 F4; D17 criterio 3, D18 y D19).

Cada plan admisible (de la mediana, de XGBoost o el plan actual) se simula en su escenario de
validación con cada semilla de finalistas del protocolo, con las mismas piezas de la búsqueda de
DEV14: compilar y publicar el programa (DEV03), preparar las entradas (DEV06), correr SUMO (DEV07) y
medir (DEV19). Cada semilla se clasifica con la regla de selección del protocolo (``seed_outcome``):
la cohorte incompleta cuenta con su cota inferior (regla C).

- **Sin repetir:** un mismo plan en el mismo escenario y con la misma semilla se simula una vez,
  aunque lo propongan dos candidatos.
- **Bitácora:** cada programa y cada semilla se anotan, una línea JSON, en cuanto terminan. Si el
  proceso se corta, otra llamada con la misma bitácora sigue donde quedó. La primera línea dice
  qué validación es; una bitácora de otra se rechaza.
- **En paralelo:** ``workers`` corridas a la vez; antes de cada una se consulta ``can_start``.

Las métricas se publican después, como en la búsqueda, con ``bd metricas``.
"""

import json
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from semaforo.aprendizaje.model_selection import Proposal, SeedRecord, plan_key
from semaforo.caso.network_map import NetworkMap
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.protocol import Protocol
from semaforo.dominio.scenario import Scenario
from semaforo.evaluacion.run_metrics import evaluate_run
from semaforo.referencias.selection import IncidentPolicy, SeedOutcome, failed_seed, seed_outcome
from semaforo.simulacion.compiler import compile_program, publish_program
from semaforo.simulacion.demand_inputs import RouteTable, VehicleTypes
from semaforo.simulacion.prepare import PreparationRequest, publish_inputs
from semaforo.simulacion.run_inputs import run_inputs
from semaforo.simulacion.runner import find_sumo
from semaforo.trazabilidad.paths import check_relative_path

__all__ = ["JOURNAL_VERSION", "ValidationSetup", "open_journal", "simulate_proposals"]

JOURNAL_VERSION = "1.0.0"
_WAIT_S = 5.0
_lock = threading.Lock()


@dataclass(frozen=True)
class ValidationSetup:
    """Lo fijo de la simulación de validación: caso, escenarios, protocolo y dónde se publica."""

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
class _Job:
    scenario_id: str
    key: str
    plan: Mapping[str, float]
    seed: int


def _canonical(data: object) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _append(path: Path, data: Mapping[str, object]) -> None:
    with _lock, path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(_canonical(data) + "\n")
        stream.flush()


def _bad(message: str) -> DomainError:
    return DomainError(ErrorCode.INPUT_SCHEMA, message, "journal")


def open_journal(
    path: Path, identity: Mapping[str, object]
) -> tuple[dict[str, Path], dict[tuple[str, str, int], SeedRecord]]:
    """Lo ya anotado en la bitácora (programas y semillas); si no existe, la crea con su
    encabezado.

    Raises:
        DomainError: si es de otra validación, está dañada o apunta fuera de su raíz.
    """
    programs: dict[str, Path] = {}
    records: dict[tuple[str, str, int], SeedRecord] = {}
    if not path.exists():
        _append(path, {"type": "header", "identity": dict(identity)})
        return programs, records
    lines = path.read_bytes().split(b"\n")
    # Una última línea sin terminar (el proceso murió al escribirla) se ignora.
    parsed = [json.loads(line) for line in lines[:-1] if line.strip()]
    if not parsed or parsed[0].get("type") != "header":
        raise _bad("la bitácora no empieza con su encabezado")
    if parsed[0]["identity"] != json.loads(_canonical(dict(identity))):
        raise _bad("la bitácora es de otra validación")
    for line in parsed[1:]:
        if line["type"] == "program":
            try:
                programs[line["key"]] = Path(check_relative_path(line["program_dir"]))
            except ValueError as error:
                raise _bad(f"la carpeta del programa sale de su raíz: {error}") from error
        elif line["type"] == "seed":
            record = SeedRecord.model_validate(line["record"])
            records[(record.scenario_id, record.plan_key, record.seed)] = record
        else:
            raise _bad(f"línea de tipo desconocido: {line['type']}")
    return programs, records


def _record(job: _Job, inputs_dir: str | None, outcome: SeedOutcome) -> SeedRecord:
    return SeedRecord(
        scenario_id=job.scenario_id,
        plan_key=job.key,
        seed=job.seed,
        run_id=outcome.run_id,
        inputs_dir=inputs_dir,
        run_status=outcome.run_status,
        counted=outcome.counted,
        mean_delay_s=outcome.mean_delay_s,
        delay_is_lower_bound=outcome.delay_is_lower_bound,
        mean_queue_veh=outcome.mean_queue_veh,
        mean_stops=outcome.mean_stops,
        teleports=outcome.teleports,
        collisions=outcome.collisions,
        incident_class=outcome.incident_class,
        unfinished_share=outcome.unfinished_share,
        problems=list(outcome.problems),
    )


def _run_one(setup: ValidationSetup, job: _Job, program: Path, sumo: Path) -> SeedRecord:
    scenario = setup.scenarios[job.scenario_id]
    request = PreparationRequest(
        case=setup.case,
        case_dir=setup.case_dir,
        scenario=scenario,
        routes=setup.routes,
        vehicle_types=setup.vehicle_types,
        program_dir=program,
        sumo_seed=job.seed,
        sumo_options=setup.sumo_options,
    )
    inputs = publish_inputs(setup.inputs_root, request)
    relative = inputs.relative_to(setup.inputs_root).as_posix()
    manifest = run_inputs(inputs, setup.runs_root, sumo=sumo).manifest
    if manifest.status != "succeeded":
        outcome = failed_seed(
            job.seed,
            manifest.run_id,
            manifest.status,
            "run_failed",
            f"la corrida terminó con estado {manifest.status}",
        )
        return _record(job, relative, outcome)
    try:
        metrics = evaluate_run(
            inputs,
            setup.runs_root,
            manifest.run_id,
            setup.case,
            setup.protocol,
            scenario=scenario,
        )
    except DomainError as error:
        outcome = failed_seed(
            job.seed, manifest.run_id, manifest.status, "evaluation_failed", error.message
        )
        return _record(job, relative, outcome)
    return _record(job, relative, seed_outcome(job.seed, metrics, setup.policy))


def simulate_proposals(  # noqa: PLR0913  (los opcionales son de solo palabra clave)
    setup: ValidationSetup,
    proposals: Sequence[Proposal],
    journal: Path,
    identity: Mapping[str, object],
    *,
    workers: int = 4,
    can_start: Callable[[], bool] | None = None,
    progress: Callable[[SeedRecord, int, int], None] | None = None,
) -> list[SeedRecord]:
    """Simula cada plan admisible con las semillas de finalistas y devuelve todas las semillas.

    Raises:
        DomainError: si la bitácora es de otra validación o está dañada, o lo que lanzan la
            compilación del programa o la preparación de las entradas (no es culpa de un plan).
    """
    if workers < 1:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "workers debe ser mayor que cero", "workers")
    seeds = list(setup.protocol.seeds.finalists)
    programs, records = open_journal(journal, identity)
    plans: dict[tuple[str, str], Mapping[str, float]] = {}
    for proposal in proposals:
        if proposal.admissible and proposal.final_s is not None:
            plans[(proposal.scenario_id, plan_key(proposal.final_s))] = proposal.final_s
    for (_, key), plan in sorted(plans.items()):
        if key not in programs:
            program = compile_program(setup.case, setup.network_map, plan)
            folder = publish_program(setup.programs_root, setup.case, program)
            relative = folder.relative_to(setup.programs_root).as_posix()
            _append(journal, {"type": "program", "key": key, "program_dir": relative})
            programs[key] = Path(relative)
    jobs = [
        _Job(scenario_id, key, plan, seed)
        for (scenario_id, key), plan in sorted(plans.items())
        for seed in seeds
        if (scenario_id, key, seed) not in records
    ]
    total = len(plans) * len(seeds)
    sumo = setup.sumo if setup.sumo is not None else find_sumo()
    stop = threading.Event()

    def work(job: _Job) -> None:
        while can_start is not None and not stop.is_set() and not can_start():
            stop.wait(_WAIT_S)
        if stop.is_set():
            return
        record = _run_one(setup, job, setup.programs_root / programs[job.key], sumo)
        _append(journal, {"type": "seed", "record": record.model_dump(mode="json")})
        with _lock:
            records[(job.scenario_id, job.key, job.seed)] = record
            done = len(records)
        if progress is not None:
            progress(record, done, total)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, job) for job in jobs]
        try:
            for future in futures:
                future.result()
        except BaseException:
            stop.set()
            raise
    return [records[key] for key in sorted(records)]
