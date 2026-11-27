"""H2: repite corridas ya hechas grabando las posiciones de todas las calles, para ver qué bloquea.

Para cada corrida pedida copia sus entradas a una carpeta de trabajo **fuera de** ``datos/`` y
corre SUMO con los mismos argumentos que el proyecto, pero con el registro de posiciones (FCD) de
toda la red. No escribe en ``datos/`` ni en la base. Luego:

- comprueba que los teletransportes sean los mismos que en la corrida original (misma simulación);
- lista los vehículos detenidos dentro del cruce y en las calles pedidas, unos segundos después
  de que empieza la espera del primer vehículo teletransportado (300 s antes de su teletransporte);
- cuenta cuántos vehículos hay dentro del cruce cuando empieza el tramo pedido (por ejemplo, el
  verde de Los Frutales) en cada ciclo.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\h2_diagnostico_fcd.py --corridas <id> <id> ^
        --trabajo <carpeta temporal> --cruce <prefijo de carriles internos> ^
        --calles 282567282#2 282567282#3 --tramo t5 --salida <archivo.json>
"""

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semaforo.simulacion.runner import find_sumo  # noqa: E402

TELEPORT = re.compile(
    r"Teleporting vehicle '([^']+)'; waited too long \((\w+)\), lane='([^']+)', "
    r"time=(\d+(?:\.\d+)?)"
)
PHASE = re.compile(r'<phase duration="([\d.]+)"')
TELEPORT_WAIT_S = 300.0
STOPPED_MS = 0.1
LOOK_AFTER_S = (5.0, 30.0, 60.0)


def _teleports(log: str) -> list[tuple[float, str, str, str]]:
    return sorted((float(t), v, why, lane) for v, why, lane, t in TELEPORT.findall(log))


def _run(run_dir: Path, work: Path, binary: Path) -> Path:
    target = work / run_dir.name
    if target.exists():
        raise SystemExit(f"{target} ya existe: no se sobrescribe")
    shutil.copytree(run_dir / "inputs", target / "inputs")
    (target / "outputs").mkdir()
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    entry = next(p.name for p in (target / "inputs").glob("*.sumocfg"))
    command = manifest.get("command") or []
    end = (
        command[command.index("--end") + 1]
        if "--end" in command
        else _end_from_config(target / "inputs" / entry)
    )
    args = [
        str(binary),
        "-c",
        f"inputs/{entry}",
        "--end",
        f"{float(end):g}",
        "--tripinfo-output",
        "outputs/tripinfo.xml",
        "--tripinfo-output.write-unfinished",
        "true",
        "--no-step-log",
        "true",
        "--log",
        "outputs/sumo.log",
        "--fcd-output",
        "outputs/fcd_completa.xml.gz",
        "--fcd-output.attributes",
        "lane,pos,speed",
    ]
    subprocess.run(args, cwd=target, check=True, capture_output=True)  # noqa: S603
    return target


def _end_from_config(config: Path) -> float:
    found = re.search(r'<end value="([\d.]+)"', config.read_text(encoding="utf-8"))
    if found is None:
        raise SystemExit(f"{config}: no tiene fin; se necesita el de la corrida")
    return float(found.group(1))


def _phase_starts(program: Path, slot_index: int, end: float) -> list[float]:
    durations = [float(d) for d in PHASE.findall(program.read_text(encoding="utf-8"))]
    cycle = sum(durations)
    offset = sum(durations[:slot_index])
    starts, t = [], offset
    while t < end:
        starts.append(t)
        t += cycle
    return starts


def _snapshots(fcd: Path, times: set[float]) -> dict[float, list[dict[str, str]]]:
    out: dict[float, list[dict[str, str]]] = {t: [] for t in times}
    current: float | None = None
    last = max(times)
    with gzip.open(fcd, "rt", encoding="utf-8") as handle:
        for line in handle:
            step = re.search(r'<timestep time="([\d.]+)"', line)
            if step:
                current = float(step.group(1))
                if current > last:
                    break
                continue
            if current in out and "<vehicle" in line:
                out[current].append(dict(re.findall(r'(\w+)="([^"]*)"', line)))
    return out


def analyse(  # noqa: PLR0913, PLR0917  (cada argumento es una pieza distinta)
    run_dir: Path, target: Path, cluster: str, streets: list[str], slot_index: int, cycles: int
) -> dict[str, Any]:
    original = _teleports((run_dir / "outputs" / "sumo.log").read_text("utf-8", "ignore"))
    repeated = _teleports((target / "outputs" / "sumo.log").read_text("utf-8", "ignore"))
    result: dict[str, Any] = {
        "run_id": run_dir.name,
        "same_teleports": original == repeated,
        "teleports": len(repeated),
        "first_teleports": [
            {"time": t, "vehicle": v, "reason": why, "lane": lane.replace(cluster, "")}
            for t, v, why, lane in repeated[:5]
        ],
    }
    starts = _phase_starts(target / "inputs" / "programa.tll.xml", slot_index, 10**9)[:cycles]
    stall = [] if not repeated else [repeated[0][0] - TELEPORT_WAIT_S + d for d in LOOK_AFTER_S]
    shots = _snapshots(target / "outputs" / "fcd_completa.xml.gz", {*starts, *stall})

    def where(row: dict[str, str]) -> str:
        return row["lane"].replace(cluster, "")

    def watched(row: dict[str, str]) -> bool:
        return row["lane"].startswith(cluster) or row["lane"].rsplit("_", 1)[0] in streets

    result["inside_at_slot_start"] = [
        {
            "time": t,
            "inside": sum(r["lane"].startswith(cluster) for r in shots[t]),
            "by_lane": dict(Counter(where(r) for r in shots[t] if r["lane"].startswith(cluster))),
        }
        for t in starts
    ]
    result["stopped_after_stall"] = [
        {
            "time": t,
            "vehicles": [
                {"id": r["id"], "lane": where(r), "pos": r.get("pos"), "speed": r.get("speed")}
                for r in shots[t]
                if watched(r)
            ],
        }
        for t in stall
    ]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--datos", type=Path, default=ROOT / "datos")
    parser.add_argument("--corridas", nargs="+", required=True)
    parser.add_argument("--trabajo", type=Path, required=True, help="carpeta fuera de datos/")
    parser.add_argument("--cruce", required=True, help="prefijo de los carriles internos")
    parser.add_argument("--calles", nargs="*", default=[], help="calles a mirar además")
    parser.add_argument("--tramo", type=int, required=True, help="índice de fase (t5 = 4)")
    parser.add_argument("--ciclos", type=int, default=4)
    parser.add_argument("--salida", type=Path, required=True)
    args = parser.parse_args()
    work = args.trabajo.resolve()
    if work.is_relative_to(args.datos.resolve()):
        raise SystemExit("la carpeta de trabajo no puede estar dentro de datos/")
    if args.salida.exists():
        raise SystemExit(f"{args.salida} ya existe: no se sobrescribe")
    work.mkdir(parents=True, exist_ok=True)
    binary = find_sumo()
    results = []
    for run_id in args.corridas:
        run_dir = args.datos / "ejecuciones" / run_id
        target = _run(run_dir, work, binary)
        results.append(analyse(run_dir, target, args.cruce, args.calles, args.tramo, args.ciclos))
        print(f"{run_id}: mismos teletransportes = {results[-1]['same_teleports']}", flush=True)
    args.salida.write_text(
        json.dumps({"kind": "h2_diagnostico_fcd", "runs": results}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print(f"Resultado: {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
