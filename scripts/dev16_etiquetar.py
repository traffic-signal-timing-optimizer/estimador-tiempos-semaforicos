"""Etiqueta los escenarios del conjunto de desarrollo de DEV16 (F1; decisiones D5 a D10 de F0).

Para cada escenario pedido hace la búsqueda de DEV14 con las condiciones de DEV16 F0 y publica su
etiqueta en ``datos/derivados/referencias/``:

- regla ``selection-1.2.0`` (la regla C con hasta 3 colapsos de 13 en los finalistas; PO,
  2026-11-17, tras el lote de prueba) y el protocolo ``CASO001_DEV16_DESARROLLO_V2``: el borrador
  ``docs/protocolo/borrador-dev16-regla-c.json`` con B = 40 (D6) y esa regla;
- **menú común** (D5): todos los escenarios sortean los mismos planes (``menu_id``);
- el plan actual como candidato que no consume B; sin Webster (DEC08).

La bitácora de cada búsqueda va a ``datos/evidencia/dev16-desarrollo-v2/<escenario>/``, con un
``resumen.json`` al terminar. Un escenario con resumen se salta; uno con bitácora a medias se
continúa. Antes de cada escenario se miden la memoria y el disco (D9): con menos de 50 GB libres
se detiene.

El lote de prueba se hizo con la regla C (``selection-1.1.0``, protocolo
``CASO001_DEV16_DESARROLLO``, en ``datos/evidencia/dev16-desarrollo/``) y queda como está. Un
escenario de ese lote no se vuelve a simular: su bitácora se copia con la identidad nueva y la
búsqueda la retoma. Las semillas se clasifican igual con las dos reglas y la búsqueda elige a los
mismos finalistas; solo cambia cuántos colapsos tolera un finalista. La verificación final vuelve
a medir todas las corridas.

Uso, desde la raíz del proyecto (lote de prueba de F1, D7):

    .venv\\Scripts\\python.exe scripts\\dev16_etiquetar.py --escenarios P2-N060-V01-S01 ...
    .venv\\Scripts\\python.exe scripts\\dev16_etiquetar.py --todos
"""

import argparse
import ctypes
import json
import shutil
import sys
import time
from datetime import UTC, datetime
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
    search_identity,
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
SCENARIO_SET = "20261117T163422Z_3db09ef1"
SPLIT = "3db09ef1da43c93a"
MENU_ID = "DEV16-DESARROLLO"
PROTOCOL_ID = "CASO001_DEV16_DESARROLLO_V2"
PROTOCOL_FILE = "dev16-desarrollo-v2.json"
DRAFT = ROOT / "docs" / "protocolo" / "borrador-dev16-regla-c.json"
BUDGET = 40
MIN_DISK_GB = 50
EVIDENCE = Path("evidencia") / "dev16-desarrollo-v2"
# El lote de prueba con la regla C: sus bitácoras se reutilizan sin volver a simular.
PREVIOUS_EVIDENCE = Path("evidencia") / "dev16-desarrollo"
POLICY = DEV16_DEVELOPMENT_POLICY
NEWLINE = bytes([10])


def dev16_protocol(data_root: Path) -> Protocol:
    """El borrador con B = 40, la regla de desarrollo y su propio nombre; se publica una vez."""
    data: dict[str, Any] = json.loads(DRAFT.read_text(encoding="utf-8"))
    data["protocol_id"] = PROTOCOL_ID
    data["search_budget"] = BUDGET
    data["alternate_censoring_rule"] = POLICY.rule_id
    data["approval_reference"] = (
        f"{data['approval_reference']}; {POLICY.rule_id} (hasta 3 colapsos de 13 en los "
        "finalistas, solo desarrollo de DEV16): PO, 2026-11-17"
    )
    data["metric_definition"] = data["metric_definition"].replace(
        "Borrador del equipo para desarrollo sintético (DEV16)",
        "Protocolo de desarrollo de DEV16 (F0, D6: B = 40, menú común; F1: regla "
        f"{POLICY.rule_id}, hasta 3 colapsos de 13 en los finalistas)",
        1,
    )
    protocol = parse_protocol(data)
    target = data_root / "derivados" / "protocolos" / CASE / PROTOCOL_FILE
    text = protocol.model_dump_json(indent=2) + "\n"
    if target.exists():
        if target.read_text(encoding="utf-8") != text:
            raise SystemExit(f"{target} existe con otro contenido: no se sobrescribe")
    else:
        target.write_bytes(text.encode("utf-8"))
        print(f"Protocolo publicado: {target}")
    return protocol


def scenario_setup(
    data_root: Path, scenario_id: str, protocol: Protocol, binary: Path
) -> tuple[SearchSetup, Any]:
    """La búsqueda de un escenario del conjunto, con el menú común."""
    case_dir = data_root / "casos" / CASE
    shared = data_root / "escenarios" / CASE
    folder = data_root / "derivados" / "escenarios" / CASE / SCENARIO_SET / "escenarios"
    program = data_root / "derivados" / "programas" / CASE / pilot.PILOT_PROGRAM
    case = read_case(case_dir / "case.json")
    order = parse_adjust_order(
        json.loads((case_dir / "orden_de_ajuste.json").read_text(encoding="utf-8"))
    )
    scenario = read_scenario(folder / f"{scenario_id}.json", case)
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


def partitions(data_root: Path) -> dict[str, str]:
    """La partición de cada escenario (D4), leída y verificada desde la publicada."""
    stored = read_split(data_root / "derivados" / "particiones" / CASE / SPLIT)
    return {item.scenario_id: item.partition for item in stored.split.assignments}


def canonical(data: object) -> bytes:
    """El mismo texto con que la búsqueda escribe cada línea de su bitácora."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8") + NEWLINE


def reuse_previous(
    data_root: Path, scenario_id: str, setup: SearchSetup, candidates: CandidateSet, journal: Path
) -> int:
    """Copia la bitácora del lote de prueba con la identidad nueva; devuelve cuántas semillas trae.

    Solo si el escenario no tiene bitácora nueva y la del lote de prueba existe. Se escribe
    completa o no se escribe.
    """
    old = data_root / PREVIOUS_EVIDENCE / scenario_id / "bitacora.jsonl"
    if journal.exists() or not old.exists():
        return 0
    # Se ignora una última línea sin terminar, como hace la búsqueda.
    records = [json.loads(line) for line in old.read_bytes().split(NEWLINE)[:-1]]
    header = {
        "type": "header",
        "identity": search_identity(setup, candidates, sumo_version(setup.sumo or find_sumo())),
    }
    lines = [header, *records[1:]]
    temporary = journal.with_suffix(".tmp")
    temporary.write_bytes(b"".join(canonical(line) for line in lines))
    temporary.replace(journal)
    return sum(1 for record in records if record["type"] == "seed")


def label_one(  # noqa: PLR0913
    data_root: Path,
    scenario_id: str,
    *,
    partition: str,
    protocol: Protocol,
    binary: Path,
    workers: int,
    min_memory_mb: int,
) -> dict[str, object]:
    folder = data_root / EVIDENCE / scenario_id
    summary_path = folder / "resumen.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        print(f"{scenario_id}: ya etiquetado ({summary['label_status']}); se salta")
        return dict(summary)
    folder.mkdir(parents=True, exist_ok=True)
    setup, candidates = scenario_setup(data_root, scenario_id, protocol, binary)
    reused = reuse_previous(data_root, scenario_id, setup, candidates, folder / "bitacora.jsonl")
    if reused:
        print(f"{scenario_id}: {reused} simulaciones del lote de prueba, sin volver a correr")
    gate = free_memory_gate(min_memory_mb * pilot.MIB, lambda: memory_bytes()[1])
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    outcome = run_search(
        setup, candidates, folder / "bitacora.jsonl", workers=workers, can_start=gate
    )
    elapsed = time.perf_counter() - started
    if outcome.interrupted or outcome.selection is None:
        raise SystemExit(f"{scenario_id}: la búsqueda no terminó; se puede relanzar y sigue")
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
        "kind": "dev16_f1_etiqueta",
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
        "reused_from_test_batch": reused,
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
        + ("" if report.ok else " — EVIDENCIA CON PROBLEMAS")
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--datos", type=Path, default=ROOT / "datos", help="carpeta de datos")
    chosen = parser.add_mutually_exclusive_group(required=True)
    chosen.add_argument("--escenarios", nargs="+", help="identificadores de escenario")
    chosen.add_argument("--todos", action="store_true", help="los 40 del conjunto")
    parser.add_argument("--procesos", type=int, default=4, help="corridas a la vez (máximo 4)")
    parser.add_argument(
        "--memoria-minima-mb", type=int, default=2000, help="no lanza corridas con menos libre"
    )
    arguments = parser.parse_args()
    if not 1 <= arguments.procesos <= 4:  # noqa: PLR2004
        raise SystemExit("--procesos va de 1 a 4 (D9)")
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), pilot.BELOW_NORMAL)

    data_root = arguments.datos.resolve()
    # Lectura verificada (huellas) del conjunto: si un escenario cambió, se detiene aquí.
    read_scenario_set(data_root / "derivados" / "escenarios" / CASE / SCENARIO_SET)
    split = partitions(data_root)
    wanted = sorted(split) if arguments.todos else list(arguments.escenarios)
    unknown = [s for s in wanted if s not in split]
    if unknown:
        raise SystemExit(f"no están en la partición: {', '.join(unknown)}")
    protocol = dev16_protocol(data_root)
    binary = find_sumo()
    results: list[dict[str, object]] = []
    for scenario_id in wanted:
        free_gb = shutil.disk_usage(data_root).free / 1024**3
        if free_gb < MIN_DISK_GB:
            print(f"Se detiene: quedan {free_gb:.0f} GB libres (mínimo {MIN_DISK_GB}, D9)")
            return 1
        results.append(
            label_one(
                data_root,
                scenario_id,
                partition=split[scenario_id],
                protocol=protocol,
                binary=binary,
                workers=arguments.procesos,
                min_memory_mb=arguments.memoria_minima_mb,
            )
        )
    with_reference = sum(1 for r in results if r["label_status"] == "reference")
    print(f"Listo: {len(results)} escenarios, {with_reference} con referencia.")
    return 0 if all(r["evidence_ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
