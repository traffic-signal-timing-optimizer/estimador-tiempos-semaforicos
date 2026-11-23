"""Etiqueta el conjunto principal **provisional** de DEV24 (F0, decisiones D5 a D9).

La misma búsqueda de DEV14 con las condiciones de DEV16, que el PO aprobó para desarrollo:

- protocolo ``CASO001_DEV24_PROVISIONAL``: el de DEV16 (``dev16-desarrollo-v2.json``: B = 40, el
  plan actual como candidato extra, K = 3 semillas de búsqueda, 3 finalistas con 13 semillas,
  regla ``selection-1.2.0``) con su propio nombre. **No es el protocolo congelado del experimento
  principal:** ese se congela con la calibración real (DEC07);
- **menú común** propio (``DEV24-PROVISIONAL``): todos los escenarios sortean los mismos planes;
- tipos de vehículo actuales, sin calibrar (``escenarios/caso-001/tipos.json``).

Orden: primero entrenamiento, después validación y al final prueba; dentro de cada parte, en un
orden fijo que mezcla patrones y niveles (huella del nombre). Así un avance parcial ya sirve para
entrenar con demandas variadas.

**Por tramos:** con ``--hasta`` (hora local, por ejemplo ``2026-11-23T10:00``) no se lanzan
corridas nuevas desde 5 minutos antes, y a esa hora se cancela lo que siga en marcha. Lo cancelado
no se anota y se repite al seguir. Para seguir, se lanza lo mismo otra vez: cada búsqueda continúa
su bitácora y un escenario con ``resumen.json`` se salta.

La bitácora de cada búsqueda va a ``datos/evidencia/dev24-provisional/<escenario>/``. Antes de
cada escenario se miden la memoria y el disco: con menos de 50 GB libres se detiene.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev24_etiquetar.py --conjunto <carpeta> ^
        --particion <carpeta> --hasta 2026-11-23T10:00
"""

import argparse
import ctypes
import hashlib
import json
import shutil
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import piloto_dev14 as pilot  # noqa: E402

from semaforo.app.doctor_probe import memory_bytes  # noqa: E402
from semaforo.aprendizaje.split_store import read_split  # noqa: E402
from semaforo.caso.case_validation import read_case  # noqa: E402
from semaforo.caso.network_map import build_network_map  # noqa: E402
from semaforo.datos.scenario_set import read_scenario_set  # noqa: E402
from semaforo.dominio.adjust_order import parse_adjust_order  # noqa: E402
from semaforo.dominio.feasibility import prepare  # noqa: E402
from semaforo.dominio.protocol import Protocol, parse_protocol  # noqa: E402
from semaforo.referencias.evaluation import (  # noqa: E402
    SearchSetup,
    free_memory_gate,
    identity_digest,
    run_search,
)
from semaforo.referencias.evidence import verify_search_evidence  # noqa: E402
from semaforo.referencias.label import publish_label, read_label  # noqa: E402
from semaforo.referencias.search import CandidateSet, generate_candidates  # noqa: E402
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY  # noqa: E402
from semaforo.simulacion.demand_inputs import (  # noqa: E402
    read_routes,
    read_scenario,
    read_vehicle_types,
)
from semaforo.simulacion.runner import find_sumo, sumo_version  # noqa: E402

CASE = "caso-001"
MENU_ID = "DEV24-PROVISIONAL"
PROTOCOL_ID = "CASO001_DEV24_PROVISIONAL"
PROTOCOL_FILE = "dev24-provisional.json"
BASE_PROTOCOL = "dev16-desarrollo-v2.json"
MIN_DISK_GB = 50
NO_NEW_RUNS_BEFORE = timedelta(minutes=5)
EVIDENCE = Path("evidencia") / "dev24-provisional"
POLICY = DEV16_DEVELOPMENT_POLICY
ORDER = {"train": 0, "validation": 1, "test": 2}


def dev24_protocol(data_root: Path) -> Protocol:
    """El protocolo de DEV16 con su propio nombre y nota; se publica una vez."""
    folder = data_root / "derivados" / "protocolos" / CASE
    data: dict[str, Any] = json.loads((folder / BASE_PROTOCOL).read_text(encoding="utf-8"))
    data["protocol_id"] = PROTOCOL_ID
    data["approval_reference"] = (
        f"{data['approval_reference']}; DEV24 provisional (mismos valores que DEV16, tipos sin "
        "calibrar): PO, 2026-11-23, con ejecución autorizada sin esperar el visto bueno de F0"
    )
    data["metric_definition"] = (
        f"{data['metric_definition']} Conjunto principal PROVISIONAL de DEV24: se rehace con la "
        "calibración real; no es el protocolo congelado del experimento principal."
    )
    protocol = parse_protocol(data)
    target = folder / PROTOCOL_FILE
    text = protocol.model_dump_json(indent=2) + "\n"
    if target.exists():
        if target.read_text(encoding="utf-8") != text:
            raise SystemExit(f"{target} existe con otro contenido: no se sobrescribe")
    else:
        target.write_bytes(text.encode("utf-8"))
        print(f"Protocolo publicado: {target}", flush=True)
    return protocol


def scenario_setup(
    data_root: Path, set_folder: Path, scenario_id: str, protocol: Protocol, binary: Path
) -> tuple[SearchSetup, CandidateSet]:
    """La búsqueda de un escenario del conjunto, con el menú común."""
    case_dir = data_root / "casos" / CASE
    shared = data_root / "escenarios" / CASE
    program = data_root / "derivados" / "programas" / CASE / pilot.PILOT_PROGRAM
    case = read_case(case_dir / "case.json")
    order = parse_adjust_order(
        json.loads((case_dir / "orden_de_ajuste.json").read_text(encoding="utf-8"))
    )
    scenario = read_scenario(set_folder / "escenarios" / f"{scenario_id}.json", case)
    setup = SearchSetup(
        case=case,
        case_dir=case_dir,
        network_map=build_network_map(case_dir / "osm.net.xml.gz", case),
        scenario=scenario,
        routes=read_routes(shared / "rutas.json"),
        vehicle_types=read_vehicle_types(shared / "tipos.json"),
        protocol=protocol,
        programs_root=data_root / "derivados" / "programas",
        inputs_root=data_root / "derivados" / "entradas",
        runs_root=data_root / "ejecuciones",
        sumo_options=pilot.SUMO_OPTIONS,
        policy=POLICY,
        sumo=binary,
    )
    current = {
        slot["id"]: slot["duration_s"]
        for slot in json.loads((program / "tramos.json").read_text(encoding="utf-8"))["slots"]
    }
    candidates = generate_candidates(
        prepare(case, order),
        scenario_id=scenario.scenario_id,
        budget=protocol.search_budget,
        attempt_limit=protocol.sampling_attempt_limit,
        seed=protocol.seeds.search[0],
        current_plan=current,
        menu_id=MENU_ID,
    )
    return setup, candidates


def label_one(  # noqa: PLR0913
    data_root: Path,
    set_folder: Path,
    scenario_id: str,
    *,
    partition: str,
    protocol: Protocol,
    binary: Path,
    workers: int,
    min_memory_mb: int,
    deadline: datetime | None,
) -> dict[str, object] | None:
    """Etiqueta un escenario; ``None`` si se cortó por la hora (sigue en el próximo tramo)."""
    folder = data_root / EVIDENCE / scenario_id
    summary_path = folder / "resumen.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        print(f"{scenario_id}: ya etiquetado ({summary['label_status']}); se salta", flush=True)
        return dict(summary)
    folder.mkdir(parents=True, exist_ok=True)
    setup, candidates = scenario_setup(data_root, set_folder, scenario_id, protocol, binary)
    memory = free_memory_gate(min_memory_mb * pilot.MIB, lambda: memory_bytes()[1])

    def can_start() -> bool:
        if deadline is not None and datetime.now().astimezone() >= deadline - NO_NEW_RUNS_BEFORE:
            return False
        return memory()

    cancel = threading.Event()
    timer = None
    if deadline is not None:
        wait = (deadline - datetime.now().astimezone()).total_seconds()
        timer = threading.Timer(max(wait, 0.0), cancel.set)
        timer.daemon = True
        timer.start()
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    try:
        outcome = run_search(
            setup,
            candidates,
            folder / "bitacora.jsonl",
            workers=workers,
            can_start=can_start,
            cancel=cancel,
        )
    finally:
        if timer is not None:
            timer.cancel()
    elapsed = time.perf_counter() - started
    if outcome.interrupted or outcome.selection is None:
        print(f"{scenario_id}: cortado por la hora; sigue en el próximo tramo", flush=True)
        return None
    label_folder = publish_label(data_root, setup, outcome)
    label = read_label(label_folder).label
    report = verify_search_evidence(
        label_folder,
        journal=folder / "bitacora.jsonl",
        inputs_root=setup.inputs_root,
        runs_root=setup.runs_root,
        case=setup.case,
        protocol=protocol,
        scenario=setup.scenario,
        recompute=True,
    )
    winner = outcome.selection.winner
    summary: dict[str, object] = {
        "kind": "dev24_provisional_etiqueta",
        "scenario_id": scenario_id,
        "partition": partition,
        "started_at": started_at.isoformat(timespec="seconds"),
        "elapsed_s": round(elapsed, 1),
        "code": pilot.git_commit(),
        "sumo": sumo_version(binary),
        "workers": workers,
        "menu_id": MENU_ID,
        "protocol_id": protocol.protocol_id,
        "rule": outcome.selection.rule,
        "simulation_count": outcome.simulation_count,
        "search_run_id": f"search-{identity_digest(outcome.identity)}",
        "label_folder": label_folder.relative_to(data_root).as_posix(),
        "label_id": label.label_id,
        "label_status": label.status,
        "reason": label.reason,
        "winner": None if winner is None else winner.candidate_id,
        "winner_plan": None if label.plan is None else dict(label.plan.slot_durations_s),
        "winner_cycle_s": None if label.plan is None else label.plan.cycle_s,
        "winner_score_s": None if winner is None else winner.score_s,
        "evidence_ok": report.ok,
        "evidence_problems": list(report.problems),
    }
    summary_path.write_bytes((json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode())
    print(
        f"{scenario_id} ({partition}): {label.status} en {elapsed / 60:.1f} min, "
        f"{outcome.simulation_count} corridas"
        + ("" if label.plan is None else f", ciclo {label.plan.cycle_s:g} s")
        + ("" if report.ok else " — EVIDENCIA CON PROBLEMAS"),
        flush=True,
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--datos", type=Path, default=ROOT / "datos", help="carpeta de datos")
    parser.add_argument("--conjunto", type=Path, required=True, help="carpeta del conjunto")
    parser.add_argument("--particion", type=Path, required=True, help="carpeta de la partición")
    parser.add_argument("--hasta", help="hora local de detención, por ejemplo 2026-11-23T10:00")
    parser.add_argument("--procesos", type=int, default=4, help="corridas a la vez (máximo 4)")
    parser.add_argument(
        "--memoria-minima-mb", type=int, default=2000, help="no lanza corridas con menos libre"
    )
    arguments = parser.parse_args()
    if not 1 <= arguments.procesos <= 4:  # noqa: PLR2004
        raise SystemExit("--procesos va de 1 a 4")
    deadline = None
    if arguments.hasta:
        deadline = datetime.fromisoformat(arguments.hasta)
        if deadline.tzinfo is None:
            deadline = deadline.astimezone()
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), pilot.BELOW_NORMAL)
    data_root = arguments.datos.resolve()
    set_folder = arguments.conjunto.resolve()
    read_scenario_set(set_folder)  # lectura verificada: si un escenario cambió, se detiene aquí
    stored = read_split(arguments.particion.resolve())
    split = {item.scenario_id: item.partition for item in stored.split.assignments}
    wanted = sorted(
        split,
        key=lambda s: (ORDER[split[s]], hashlib.sha256(s.encode("utf-8")).hexdigest()),
    )
    protocol = dev24_protocol(data_root)
    binary = find_sumo()
    done = 0
    references = 0
    problems = 0
    for scenario_id in wanted:
        if deadline is not None and datetime.now().astimezone() >= deadline - NO_NEW_RUNS_BEFORE:
            print("Se llegó a la hora de detención; se sigue en el próximo tramo.", flush=True)
            break
        free_gb = shutil.disk_usage(data_root).free / 1024**3
        if free_gb < MIN_DISK_GB:
            print(f"Se detiene: quedan {free_gb:.0f} GB libres (mínimo {MIN_DISK_GB})")
            return 1
        summary = label_one(
            data_root,
            set_folder,
            scenario_id,
            partition=split[scenario_id],
            protocol=protocol,
            binary=binary,
            workers=arguments.procesos,
            min_memory_mb=arguments.memoria_minima_mb,
            deadline=deadline,
        )
        if summary is None:
            break
        done += 1
        references += summary["label_status"] == "reference"
        problems += not summary["evidence_ok"]
    print(
        f"Tramo terminado: {done} de {len(wanted)} escenarios etiquetados, "
        f"{references} con referencia, {problems} con problemas de evidencia.",
        flush=True,
    )
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
