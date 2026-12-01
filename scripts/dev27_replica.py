"""DEV27: réplica de la prueba final (indicador I9; QA09 y HU14).

Repite lo que produjo una comparación publicada y lo compara con lo original, sin tocarlo:

- ``consultas``: vuelve a pedir el plan de cada consulta de la comparación, con su misma solicitud
  y su mismo paquete, **en memoria** (no publica nada). Compara el estado, el plan, las duraciones
  propuestas y los errores; no compara los tiempos de cálculo.
- ``corridas``: vuelve a simular cada corrida con ``reproduce_run`` (DEV21 F2): mismas entradas y
  semilla, salidas comparadas dentro de la tolerancia de DEV08 y sin comparar horas. Cada corrida
  nueva y su reporte de réplica se publican en ``ejecuciones`` y ``derivados/replicas``; las
  originales no se tocan.

Cada resultado se agrega a una bitácora JSONL en ``datos/evidencia/dev27/``; si se corta, al
volver a lanzarlo salta lo que ya está. ``resumen`` cuenta la bitácora: I9 = réplicas
equivalentes / réplicas hechas x 100.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev27_replica.py consultas
    .venv\\Scripts\\python.exe scripts\\dev27_replica.py corridas --workers 4
    .venv\\Scripts\\python.exe scripts\\dev27_replica.py resumen
"""

import argparse
import json
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from semaforo.app.export_commands import reproduce_run
from semaforo.aprendizaje.bundle import read_bundle
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.dominio.feasibility import prepare
from semaforo.estimacion.service import KeepRule, estimate
from semaforo.estimacion.store import read_query
from semaforo.evaluacion.comparison_store import read_comparison

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
DEFAULT = DATA / "derivados" / "comparaciones" / "caso-001" / "20261201T175341Z_9ad046a1"
EVIDENCE = DATA / "evidencia" / "dev27"
QUERIES_LOG = "replica_consultas.jsonl"
RUNS_LOG = "replica_corridas.jsonl"
COMPARED = ("status", "plan", "original_variable_durations_s", "errors")


def _done(log: Path, key: str) -> set[str]:
    if not log.is_file():
        return set()
    return {json.loads(line)[key] for line in log.read_text(encoding="utf-8").splitlines() if line}


def _append(log: Path, record: dict[str, Any], lock: threading.Lock) -> None:
    with lock, log.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def replicate_queries(comparison: Path) -> int:
    """Repite en memoria cada consulta de la comparación y la compara con la publicada."""
    stored = read_comparison(comparison)
    log = EVIDENCE / QUERIES_LOG
    done = _done(log, "request_id")
    lock = threading.Lock()
    case_path = DATA / "casos" / stored.manifest.case_id / "case.json"
    case, order = read_case(case_path), read_case_order(case_path)
    prepared = prepare(case, order)
    bundles: dict[str, Any] = {}
    differing = 0
    for request_id, folder in sorted(stored.trace.queries.items()):
        if request_id in done or not folder:
            continue
        query = read_query(DATA / folder)
        bundle_folder = query.manifest.bundle_folder
        if bundle_folder not in bundles:
            bundles[bundle_folder] = read_bundle(DATA / bundle_folder, case, order)
        rule = KeepRule(**query.manifest.keep_rule)
        again = estimate(query.request, bundles[bundle_folder], prepared, keep_rule=rule)
        before = query.response.model_dump(mode="json")
        after = again.response.model_dump(mode="json")
        changed = [field for field in COMPARED if before.get(field) != after.get(field)]
        differing += bool(changed)
        _append(
            log,
            {
                "request_id": request_id,
                "folder": folder,
                "bundle_id": query.manifest.bundle_id,
                "status": after["status"],
                "equal": not changed,
                "different_fields": changed,
            },
            lock,
        )
    total = len(_done(log, "request_id"))
    print(f"Consultas repetidas: {total}; distintas en esta pasada: {differing}")
    return 0 if differing == 0 else 1


def replicate_runs(comparison: Path, workers: int) -> int:
    """Vuelve a simular cada corrida de la comparación y la compara con la original."""
    stored = read_comparison(comparison)
    log = EVIDENCE / RUNS_LOG
    done = _done(log, "original")
    pending = sorted({r.run_id for r in stored.trace.runs if r.run_id is not None} - done)
    lock = threading.Lock()
    total = len(pending)
    print(f"Corridas por repetir: {total} (ya hechas: {len(done)}); {workers} a la vez")
    started = time.perf_counter()

    def one(run_id: str) -> dict[str, Any]:
        begin = time.perf_counter()
        try:
            result = reproduce_run(DATA, run_id)
        except Exception as error:  # se registra y se sigue con las demás
            return {"original": run_id, "verdict": "error", "error": repr(error)[:500]}
        report = result.report
        return {
            "original": run_id,
            "repeated": result.repeated,
            "repeated_status": result.repeated_status,
            "verdict": "not_finished" if report is None else report.verdict,
            "inputs_equal": None if report is None else report.inputs_equal,
            "reasons": [] if report is None else list(report.reasons),
            "report_folder": None
            if result.report_folder is None
            else result.report_folder.relative_to(DATA).as_posix(),
            "wall_s": round(time.perf_counter() - begin, 3),
        }

    count = Counter[str]()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(one, run_id) for run_id in pending]
        for index, future in enumerate(as_completed(futures), start=1):
            record = future.result()
            _append(log, record, lock)
            count[record["verdict"]] += 1
            if index % 25 == 0 or index == total:
                minutes = (time.perf_counter() - started) / 60
                print(f"[{index}/{total}] {minutes:.1f} min {dict(count)}", flush=True)
    return 0 if set(count) <= {"equivalent"} else 1


def summary(comparison: Path) -> int:
    """Cuenta las bitácoras: I9 de consultas y de corridas."""
    stored = read_comparison(comparison)
    expected_runs = {r.run_id for r in stored.trace.runs if r.run_id is not None}
    expected_queries = {k for k, v in stored.trace.queries.items() if v}
    code = 0
    for name, log, key, expected, good in (
        ("Consultas", QUERIES_LOG, "request_id", expected_queries, "equal"),
        ("Corridas", RUNS_LOG, "original", expected_runs, "equivalent"),
    ):
        path = EVIDENCE / log
        records = (
            [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]
            if path.is_file()
            else []
        )
        latest = {r[key]: r for r in records}
        ok = sum(
            1
            for r in latest.values()
            if (r.get("equal") if good == "equal" else r["verdict"] == good)
        )
        missing = len(expected - set(latest))
        share = ok / len(latest) * 100 if latest else 0.0
        verdicts = Counter(str(r.get("verdict", r.get("equal"))) for r in latest.values())
        print(
            f"{name}: {len(latest)} de {len(expected)} repetidas, faltan {missing}; "
            f"iguales {ok} = {share:.1f} %  {dict(verdicts)}"
        )
        walls = [r["wall_s"] for r in latest.values() if "wall_s" in r]
        if walls:
            print(f"    tiempo por corrida: media {sum(walls) / len(walls):.1f} s")
        if missing or ok != len(latest):
            code = 1
    return code


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition(chr(10))[0])
    parser.add_argument("action", choices=("consultas", "corridas", "resumen"))
    parser.add_argument("--comparison", type=Path, default=DEFAULT, help="carpeta publicada")
    parser.add_argument("--workers", type=int, default=4, help="simulaciones a la vez")
    arguments = parser.parse_args()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    comparison = arguments.comparison.resolve()
    if arguments.action == "consultas":
        return replicate_queries(comparison)
    if arguments.action == "corridas":
        return replicate_runs(comparison, arguments.workers)
    return summary(comparison)


if __name__ == "__main__":
    raise SystemExit(main())
