"""H2 F1: prueba corta de opciones de SUMO y de más vaciado contra los colapsos.

Lee la configuración del experimento (``configs/experimentos/h2-f1-prueba-corta.json``) y simula
cada escenario con cada plan, cada semilla y cada variante, con las mismas piezas de la búsqueda
de DEV24: preparar entradas, correr SUMO, medir y clasificar la semilla con la misma regla. No toca
la red ni la base de datos.

Dos pasos:

- ``correr``: anota cada semilla en una bitácora. Si se corta, al lanzarlo otra vez sigue donde
  quedó. Se niega con cambios sin guardar en ``src``, ``scripts`` o ``configs``.
- ``resumen``: calcula los criterios C1 a C4, fijados en la configuración antes de simular, y
  escribe ``resumen.json`` junto a la bitácora.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\h2_prueba_corta.py correr
    .venv\\Scripts\\python.exe scripts\\h2_prueba_corta.py resumen
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean, median, stdev
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semaforo.app.doctor_probe import memory_bytes  # noqa: E402
from semaforo.caso.case_validation import read_case  # noqa: E402
from semaforo.caso.network_map import build_network_map  # noqa: E402
from semaforo.dominio.errors import DomainError  # noqa: E402
from semaforo.dominio.protocol import parse_protocol  # noqa: E402
from semaforo.dominio.scenario import Scenario  # noqa: E402
from semaforo.evaluacion.run_metrics import evaluate_run  # noqa: E402
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY, seed_outcome  # noqa: E402
from semaforo.simulacion.compiler import compile_program, publish_program  # noqa: E402
from semaforo.simulacion.demand_inputs import (  # noqa: E402
    read_routes,
    read_scenario,
    read_vehicle_types,
)
from semaforo.simulacion.prepare import PreparationRequest, publish_inputs  # noqa: E402
from semaforo.simulacion.run_inputs import run_inputs  # noqa: E402
from semaforo.simulacion.runner import find_sumo, sumo_version  # noqa: E402

CONFIG = ROOT / "configs" / "experimentos" / "h2-f1-prueba-corta.json"
EVIDENCE = "evidencia/h2-trafico-alto/f1"
LEVEL = re.compile(r"-N(\d{3})-")
MIB = 1024 * 1024
WAIT_S = 5.0
MIN_DISK_GB = 50
# Criterios fijados en la configuración (C1 a C3) antes de simular.
C1_MAX_BAD_SHARE = 0.01
C2_MAX_SD_RATIO = 0.5
C3_MAX_DELAY_CHANGE = 0.05
_lock = threading.Lock()


def _git(*args: str) -> str:
    git = shutil.which("git") or "git"
    return subprocess.run(  # noqa: S603  (git local, lista de argumentos fija)
        [git, *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def _code() -> dict[str, object]:
    dirty = _git("status", "--porcelain", "--", "src", "scripts", "configs")
    return {"commit": _git("rev-parse", "HEAD"), "changes_not_committed": bool(dirty)}


def _level(scenario_id: str) -> int:
    found = LEVEL.search(scenario_id)
    if found is None:
        raise SystemExit(f"{scenario_id}: no tiene nivel de demanda en el nombre")
    return int(found.group(1))


def _median_plan(data_root: Path, spec: dict[str, Any]) -> dict[str, float]:
    """Las duraciones finales del candidato pedido: deben ser las mismas en todos los escenarios."""
    selection = json.loads(
        (data_root / spec["selection"] / "seleccion.json").read_text(encoding="utf-8")
    )
    plans = {
        json.dumps(p["final_s"], sort_keys=True)
        for p in selection["proposals"]
        if p["candidate"] == spec["candidate"]
    }
    if len(plans) != 1:
        raise SystemExit(f"{spec['candidate']}: tiene {len(plans)} planes distintos, se esperaba 1")
    return {k: float(v) for k, v in json.loads(plans.pop()).items()}


def _program_durations(folder: Path) -> dict[str, float]:
    slots = json.loads((folder / "tramos.json").read_text(encoding="utf-8"))["slots"]
    return {slot["id"]: float(slot["duration_s"]) for slot in slots}


def _for_case(scenario: Scenario, case_version: str) -> Scenario:
    """El escenario con la versión del caso copiado; el resto queda igual."""
    if scenario.case_version == case_version:
        return scenario
    request = scenario.request.model_copy(update={"case_version": case_version})
    return scenario.model_copy(update={"case_version": case_version, "request": request})


def _journal(path: Path) -> dict[tuple[str, str, str, int], dict[str, Any]]:
    done: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                key = (record["variant"], record["scenario_id"], record["plan"], record["seed"])
                done[key] = record
    return done


def _append(path: Path, record: dict[str, Any]) -> None:
    with _lock, path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def run(  # noqa: PLR0915  (un recorrido)
    data_root: Path, config_path: Path, workers: int, min_memory_mb: int
) -> int:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    code = _code()
    if code["changes_not_committed"]:
        raise SystemExit("hay cambios sin guardar en src, scripts o configs: primero el commit")
    free_gb = shutil.disk_usage(data_root).free / 1024**3
    if free_gb < MIN_DISK_GB:
        raise SystemExit(f"quedan {free_gb:.0f} GB libres: se necesitan {MIN_DISK_GB}")
    # La copia del caso (H2 S1) va en ``case_folder``; los escenarios se leen con el caso original
    # y se pasan a la versión de la copia, que solo cambia el semáforo.
    original_dir = data_root / "casos" / config["case"]
    case_dir = data_root / config.get("case_folder", f"casos/{config['case']}")
    case = read_case(case_dir / "case.json")
    original = read_case(original_dir / "case.json")
    protocol = parse_protocol(
        json.loads((data_root / config["protocol_file"]).read_text(encoding="utf-8"))
    )
    routes = read_routes(data_root / config["routes_file"])
    types = read_vehicle_types(data_root / config["vehicle_types_file"])
    binary = find_sumo()
    if case.network is None:
        raise SystemExit("el caso no declara su red")
    network_map = build_network_map(case_dir / case.network.path, case)

    def compiled(durations: dict[str, float]) -> Path:
        return publish_program(
            data_root / "derivados" / "programas",
            case,
            compile_program(case, network_map, durations),
        )

    current = config["plans"]["current_plan"]
    programs = {
        "current_plan": (
            data_root / current["program"]
            if "program" in current
            else compiled(_program_durations(data_root / current["durations_from_program"]))
        ),
        "median": compiled(_median_plan(data_root, config["plans"]["median"])),
    }
    scenarios = {
        sid: _for_case(
            read_scenario(
                data_root / config["scenario_set"] / "escenarios" / f"{sid}.json", original
            ),
            case.case_version,
        )
        for sid in config["scenarios"]
    }
    folder = data_root / config.get("evidence_folder", EVIDENCE)
    folder.mkdir(parents=True, exist_ok=True)
    journal = folder / "bitacora.jsonl"
    done = _journal(journal)
    jobs = [
        (variant, sid, plan, seed)
        for variant in config["variants"]
        for sid in config["scenarios"]
        for plan in programs
        for seed in config["seeds"]
        if (variant, sid, plan, seed) not in done
    ]
    total = len(config["variants"]) * len(config["scenarios"]) * len(programs)
    total *= len(config["seeds"])
    print(f"{len(done)} de {total} ya hechas; faltan {len(jobs)}", flush=True)
    context = {
        "commit": code["commit"],
        "sumo": sumo_version(binary),
        "programs": {k: v.relative_to(data_root).as_posix() for k, v in programs.items()},
    }
    counter = {"n": 0}
    started = time.perf_counter()

    def work(job: tuple[str, str, str, int]) -> None:
        variant, sid, plan, seed = job
        while (memory_bytes()[1] or 0) < min_memory_mb * MIB:
            time.sleep(WAIT_S)
        spec = config["variants"][variant]
        base = scenarios[sid]
        scenario = base.model_copy(update={"drain_max_s": base.drain_max_s * spec["drain_factor"]})
        options = {**config["base_sumo_options"], **spec["sumo_options"]}
        began = time.perf_counter()
        inputs = publish_inputs(
            data_root / "derivados" / "entradas",
            PreparationRequest(
                case=case,
                case_dir=case_dir,
                scenario=scenario,
                routes=routes,
                vehicle_types=types,
                program_dir=programs[plan],
                sumo_seed=seed,
                sumo_options=options,
            ),
        )
        manifest = run_inputs(inputs, data_root / "ejecuciones", sumo=binary).manifest
        record: dict[str, Any] = {
            "variant": variant,
            "scenario_id": sid,
            "level": _level(sid),
            "plan": plan,
            "seed": seed,
            "run_id": manifest.run_id,
            "run_status": manifest.status,
            "drain_max_s": scenario.drain_max_s,
            "sumo_options": options,
            **context,
        }
        if manifest.status == "succeeded":
            try:
                metrics = evaluate_run(
                    inputs,
                    data_root / "ejecuciones",
                    manifest.run_id,
                    case,
                    protocol,
                    scenario=scenario,
                )
                outcome = seed_outcome(seed, metrics, DEV16_DEVELOPMENT_POLICY).to_json()
                cohort = metrics.cohort.total
                record |= {
                    "outcome": outcome,
                    "requested": cohort.requested,
                    "finished": cohort.finished,
                    "teleports": metrics.teleports_total,
                    "collisions": metrics.collisions,
                }
            except DomainError as error:
                record["error"] = error.message
        record["wall_s"] = round(time.perf_counter() - began, 2)
        _append(journal, record)
        with _lock:
            counter["n"] += 1
            n = counter["n"]
        if n % 20 == 0 or n == len(jobs):
            minutes = (time.perf_counter() - started) / 60
            print(f"{n}/{len(jobs)} en {minutes:.1f} min", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in [pool.submit(work, job) for job in jobs]:
            future.result()
    return 0


# --- el resumen ----------------------------------------------------------------------------------


def _delay(record: dict[str, Any]) -> float | None:
    outcome = record.get("outcome") or {}
    return outcome.get("mean_delay_s")


def _bad(record: dict[str, Any]) -> bool:
    """Colapso, sin cifras o corrida fallida: lo que el criterio C1 cuenta como malo."""
    outcome = record.get("outcome")
    if outcome is None:
        return True
    return outcome.get("incident_class") not in {"clean", "isolated_incident"}


def _clean(record: dict[str, Any]) -> bool:
    outcome = record.get("outcome") or {}
    return outcome.get("incident_class") == "clean"


def _by_level(records: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for level in sorted({r["level"] for r in records}):
        rows = [r for r in records if r["level"] == level]
        groups: dict[tuple[str, str], list[float]] = defaultdict(list)
        for r in rows:
            value = _delay(r)
            if value is not None:
                groups[r["scenario_id"], r["plan"]].append(value)
        sds = [stdev(v) for v in groups.values() if len(v) > 1]
        served = [r["finished"] / r["requested"] for r in rows if r.get("requested")]
        queues = [
            (r.get("outcome") or {}).get("mean_queue_veh")
            for r in rows
            if (r.get("outcome") or {}).get("mean_queue_veh") is not None
        ]
        classes: dict[str, int] = defaultdict(int)
        for r in rows:
            classes[(r.get("outcome") or {}).get("incident_class") or "sin_cifras"] += 1
        out[str(level)] = {
            "seeds": len(rows),
            "bad_share": sum(_bad(r) for r in rows) / len(rows),
            "classes": dict(classes),
            "teleports": sum(r.get("teleports", 0) for r in rows),
            "collisions": sum(r.get("collisions", 0) for r in rows),
            "seed_sd_median_s": median(sds) if sds else None,
            "mean_delay_s": fmean(v for g in groups.values() for v in g) if groups else None,
            "served_share": fmean(served) if served else None,
            "mean_queue_veh": fmean(queues) if queues else None,
        }
    return out


def summarize(data_root: Path, config_path: Path) -> int:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    folder = data_root / config.get("evidence_folder", EVIDENCE)
    records = list(_journal(folder / "bitacora.jsonl").values())
    expected = len(config["variants"]) * len(config["scenarios"]) * 2 * len(config["seeds"])
    # Con ``baseline``, la referencia V0 es la de otra prueba (por ejemplo, la red original).
    baseline = config.get("baseline")
    if baseline is not None:
        records += [
            r
            for r in _journal(data_root / baseline["journal"]).values()
            if r["variant"] == baseline["variant"] and r["scenario_id"] in config["scenarios"]
        ]
        for r in records:
            if r["variant"] == baseline["variant"]:
                r["variant"] = "V0"
    variants = ["V0", *[v for v in config["variants"] if v != "V0"]]
    if baseline is not None:
        expected += len(config["scenarios"]) * 2 * len(config["seeds"])
    if len(records) != expected:
        print(f"aviso: hay {len(records)} semillas de {expected}", flush=True)
    crit = config["criteria"]
    low, high = set(crit["low_levels"]), set(crit["high_levels"])
    by_variant = {v: [r for r in records if r["variant"] == v] for v in variants}
    levels = {v: _by_level(rows) for v, rows in by_variant.items()}
    base = by_variant["V0"]
    base_key = {(r["scenario_id"], r["plan"], r["seed"]): r for r in base}
    verdicts: dict[str, Any] = {}
    for variant, rows in by_variant.items():
        low_rows = [r for r in rows if r["level"] in low]
        c1_share = sum(_bad(r) for r in low_rows) / len(low_rows) if low_rows else None
        sd_ratio = []
        for level in high:
            mine = levels[variant].get(str(level), {}).get("seed_sd_median_s")
            ref = levels["V0"].get(str(level), {}).get("seed_sd_median_s")
            if mine is not None and ref:
                sd_ratio.append(mine / ref)
        pairs = []
        for r in low_rows:
            ref = base_key.get((r["scenario_id"], r["plan"], r["seed"]))
            if ref is not None and _clean(ref) and _delay(r) is not None:
                pairs.append((_delay(r), _delay(ref)))
        change = (
            (fmean(a for a, _ in pairs) - fmean(b for _, b in pairs)) / fmean(b for _, b in pairs)
            if pairs
            else None
        )
        collisions = sum(r.get("collisions", 0) for r in rows)
        base_collisions = sum(r.get("collisions", 0) for r in base)
        c1 = c1_share is not None and c1_share <= C1_MAX_BAD_SHARE
        c2 = bool(sd_ratio) and max(sd_ratio) <= C2_MAX_SD_RATIO
        c3 = (
            collisions <= base_collisions
            and change is not None
            and abs(change) < C3_MAX_DELAY_CHANGE
        )
        verdicts[variant] = {
            "C1_bad_share_low": c1_share,
            "C1": c1,
            "C2_sd_ratio_by_high_level": sd_ratio,
            "C2": c2 if variant != "V0" else None,
            "C3_collisions": collisions,
            "C3_collisions_V0": base_collisions,
            "C3_low_delay_change_on_V0_clean": change,
            "C3_pairs": len(pairs),
            "C3": c3 if variant != "V0" else None,
            "passes": (c1 and c2 and c3) if variant != "V0" else None,
        }
    summary = {
        "kind": "h2_f1_resumen",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": config_path.relative_to(ROOT).as_posix(),
        "baseline": baseline,
        "seeds_recorded": len(records),
        "seeds_expected": expected,
        "failed_runs": sum(r["run_status"] != "succeeded" for r in records),
        "commits": sorted({r["commit"] for r in records}),
        "criteria": crit,
        "by_level": levels,
        "verdicts": verdicts,
    }
    out = folder / "resumen.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(verdicts, ensure_ascii=False, indent=2))
    print(f"Resumen: {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paso", choices=["correr", "resumen"])
    parser.add_argument("--datos", type=Path, default=ROOT / "datos", help="carpeta de datos")
    parser.add_argument("--procesos", type=int, default=4, help="corridas a la vez (máximo 4)")
    parser.add_argument("--memoria-minima-mb", type=int, default=2000)
    parser.add_argument("--config", type=Path, default=CONFIG, help="configuración de la prueba")
    args = parser.parse_args()
    config = args.config.resolve()
    if args.paso == "correr":
        return run(args.datos, config, min(args.procesos, 4), args.memoria_minima_mb)
    return summarize(args.datos, config)


if __name__ == "__main__":
    raise SystemExit(main())
