"""Vuelve a elegir la referencia del piloto de DEV14 con la regla C de DEC06 (enmienda A07).

El piloto original se hizo con la regla estricta (``selection-1.0.0``) y quedó ``no_reference``.
Este guion aplica la regla C (``selection-1.1.0``) **sin repetir lo ya simulado**:

1. comprueba que la evidencia del piloto original está íntegra (``verificar_busqueda``);
2. arma una bitácora nueva con la identidad de la regla C: copia los programas y las carpetas de
   entradas del piloto y vuelve a medir cada una de sus corridas (sin SUMO) para clasificar su
   semilla como limpia, incidente aislado o colapso;
3. elige a los finalistas con la regla C. Si alguno nunca se simuló con las semillas de
   finalistas, lo dice. Con ``--simular-faltantes`` lo simula (solo esas corridas) y publica la
   etiqueta nueva; sin esa opción se detiene antes de lanzar SUMO;
4. publica la etiqueta nueva y verifica su evidencia volviendo a medir todas sus corridas.

No modifica el piloto original: su etiqueta, su bitácora y sus corridas quedan como están.
Escribe en ``datos/``: la bitácora nueva, las corridas nuevas (si las hay) y la etiqueta nueva.

Uso, desde la carpeta raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\reclasificar_piloto.py
    .venv\\Scripts\\python.exe scripts\\reclasificar_piloto.py --simular-faltantes

Sale con 0 si publicó la etiqueta y todo cuadra, con 2 si faltan simulaciones y con 1 si algo no
cuadra.
"""

import argparse
import ctypes
import json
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
from semaforo.dominio.errors import DomainError  # noqa: E402
from semaforo.evaluacion.run_metrics import evaluate_run  # noqa: E402
from semaforo.referencias.evaluation import (  # noqa: E402
    SearchSetup,
    free_memory_gate,
    run_search,
    search_identity,
)
from semaforo.referencias.evidence import verify_search_evidence  # noqa: E402
from semaforo.referencias.label import publish_label, read_label  # noqa: E402
from semaforo.referencias.search import CandidateSet  # noqa: E402
from semaforo.referencias.selection import (  # noqa: E402
    RULE_C_POLICY,
    CandidateScore,
    SeedOutcome,
    choose_finalists,
    failed_seed,
    score_candidate,
    seed_outcome,
)
from semaforo.simulacion.runner import find_sumo, sumo_version  # noqa: E402

ORIGINAL_LABEL = "derivados/referencias/caso-001/20261103T163554Z_decb039e"
ORIGINAL_JOURNAL = "evidencia/piloto-dev14-v1/bitacora.jsonl"
NEW_FOLDER = "evidencia/piloto-dev14-v2-regla-c"
NEWLINE = bytes([10])
EXIT_MISSING = 2


def canonical(data: object) -> bytes:
    """El mismo texto con que la búsqueda escribe cada línea de su bitácora."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8") + NEWLINE


def read_lines(path: Path) -> list[dict[str, Any]]:
    """Los registros de una bitácora (se ignora una última línea sin terminar)."""
    return [json.loads(line) for line in path.read_bytes().split(NEWLINE)[:-1]]


def remeasured(record: dict[str, Any], setup: SearchSetup) -> tuple[dict[str, Any], bool]:
    """El registro de una semilla clasificado con la regla C, y si se pudo volver a medir."""
    old = record["outcome"]
    if old["run_status"] != "succeeded" or old["run_id"] is None:
        return record, False
    folder = setup.inputs_root / record["inputs_dir"]
    try:
        metrics = evaluate_run(
            folder,
            setup.runs_root,
            old["run_id"],
            setup.case,
            setup.protocol,
            scenario=setup.scenario,
        )
    except DomainError as error:
        outcome = failed_seed(
            record["seed"], old["run_id"], old["run_status"], "evaluation_failed", error.message
        )
    else:
        outcome = seed_outcome(record["seed"], metrics, setup.policy)
    return {**record, "outcome": outcome.to_json()}, True


def write_new_journal(
    path: Path, setup: SearchSetup, candidates: CandidateSet, data_root: Path, sumo: str
) -> int:
    """Escribe la bitácora de la regla C a partir de la del piloto; devuelve cuántas semillas
    volvió a medir. Se escribe completa o no se escribe.
    """
    original = read_lines(data_root / ORIGINAL_JOURNAL)
    lines: list[dict[str, Any]] = [
        {"type": "header", "identity": search_identity(setup, candidates, sumo)}
    ]
    measured = 0
    for record in original[1:]:
        if record["type"] == "seed":
            changed, did = remeasured(record, setup)
            measured += did
            lines.append(changed)
        else:
            lines.append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(b"".join(canonical(line) for line in lines))
    temporary.replace(path)
    return measured


def stage_scores(
    lines: list[dict[str, Any]], setup: SearchSetup, candidates: CandidateSet
) -> tuple[list[CandidateScore], list[str], set[tuple[str, int]]]:
    """Puntúa la etapa de búsqueda con lo anotado, elige finalistas y dice qué semillas de
    finalistas faltan por simular: pares (candidato, semilla).
    """
    outcomes: dict[tuple[str, str, int], SeedOutcome] = {}
    for line in lines:
        if line["type"] != "seed":
            continue
        data = line["outcome"]
        outcomes[(line["stage"], line["candidate_id"], line["seed"])] = SeedOutcome(
            seed=data["seed"],
            run_id=data["run_id"],
            run_status=data["run_status"],
            mean_delay_s=data["mean_delay_s"],
            mean_queue_veh=data["mean_queue_veh"],
            mean_stops=data["mean_stops"],
            teleports=data["teleports"],
            collisions=data["collisions"],
            problems=tuple(data["problems"]),
            message=data["message"],
            incident_class=data.get("incident_class"),
            unfinished_share=data.get("unfinished_share"),
            delay_is_lower_bound=data.get("delay_is_lower_bound", False),
        )
    protocol = setup.protocol
    scores = [
        score_candidate(
            c.candidate_id,
            tuple(c.ticks.values()),
            "search",
            protocol.seeds.search,
            [
                outcomes[("search", c.candidate_id, s)]
                for s in protocol.seeds.search
                if ("search", c.candidate_id, s) in outcomes
            ],
            policy=setup.policy,
        )
        for c in candidates.candidates
    ]
    chosen = choose_finalists(scores, protocol.finalist_count, protocol.tie_epsilon_s)
    ids = [score.candidate_id for score in chosen]
    missing = {
        (cid, seed)
        for cid in ids
        for seed in protocol.seeds.finalists
        if ("finalists", cid, seed) not in outcomes
    }
    return scores, ids, missing


def describe(candidates: CandidateSet, candidate_id: str) -> str:
    for c in candidates.candidates:
        if c.candidate_id == candidate_id:
            greens = [c.durations_s[k] for k in ("t1", "t3", "t5", "t7")]
            return f"ciclo {sum(c.durations_s.values()):.0f} s, t1/t3/t5/t7 = {greens}"
    return candidate_id


def main() -> int:  # noqa: PLR0915  (un guion de consola: un paso tras otro)
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--datos", type=Path, default=ROOT / "datos", help="carpeta de datos")
    parser.add_argument("--simular-faltantes", action="store_true", help="simular lo que falte")
    parser.add_argument("--procesos", type=int, default=4, help="corridas a la vez")
    parser.add_argument(
        "--memoria-minima-mb", type=int, default=1500, help="no lanza corridas con menos libre"
    )
    arguments = parser.parse_args()
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), pilot.BELOW_NORMAL)

    data_root = arguments.datos.resolve()
    protocol = pilot.protocol_of(False, pilot.base_protocol(data_root))
    binary = find_sumo()
    sumo = sumo_version(binary)
    # La búsqueda con la regla C publica en la propia carpeta de datos, donde está el piloto.
    setup, candidates = pilot.pilot_search(data_root, data_root, protocol, RULE_C_POLICY, binary)

    original = data_root / ORIGINAL_LABEL
    report = verify_search_evidence(
        original,
        journal=data_root / ORIGINAL_JOURNAL,
        inputs_root=setup.inputs_root,
        runs_root=setup.runs_root,
        case=setup.case,
        protocol=protocol,
        scenario=setup.scenario,
    )
    print(f"Evidencia del piloto original: {'íntegra' if report.ok else 'CON PROBLEMAS'}")
    if not report.ok:
        for problem in report.problems:
            print(f"  PROBLEMA: {problem}")
        return 1

    folder = data_root / NEW_FOLDER
    journal = folder / "bitacora.jsonl"
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    if journal.exists():
        print(f"La bitácora {journal} ya existe: se sigue desde ella.")
        measured = 0
    else:
        measured = write_new_journal(journal, setup, candidates, data_root, sumo)
        print(f"Bitácora nueva con {measured} corridas vueltas a medir (sin SUMO).")

    scores, finalists, missing = stage_scores(read_lines(journal), setup, candidates)
    print(f"Búsqueda: {sum(s.eligible for s in scores)} de {len(scores)} candidatos elegibles.")
    print("Finalistas con la regla C:")
    for cid in finalists:
        pending = sum(1 for c, _ in missing if c == cid)
        note = f"faltan {pending} simulaciones" if pending else "ya simulado"
        print(f"  {cid[-8:]}: {describe(candidates, cid)} ({note})")
    if missing and not arguments.simular_faltantes:
        print(f"Faltan {len(missing)} simulaciones. Use --simular-faltantes para hacerlas.")
        return EXIT_MISSING

    gate = free_memory_gate(arguments.memoria_minima_mb * pilot.MIB, lambda: memory_bytes()[1])
    outcome = run_search(setup, candidates, journal, workers=arguments.procesos, can_start=gate)
    if outcome.selection is None:
        print("La búsqueda no terminó.")
        return 1
    label_folder = publish_label(data_root, setup, outcome)
    label = read_label(label_folder).label
    final = verify_search_evidence(
        label_folder,
        journal=journal,
        inputs_root=setup.inputs_root,
        runs_root=setup.runs_root,
        case=setup.case,
        protocol=protocol,
        scenario=setup.scenario,
        recompute=True,
    )
    winner = outcome.selection.winner
    summary: dict[str, object] = {
        "kind": "reclasificacion",
        "rule": outcome.selection.rule,
        "started_at": started_at.isoformat(timespec="seconds"),
        "elapsed_s": round(time.perf_counter() - started, 1),
        "code": pilot.git_commit(),
        "sumo": sumo,
        "original_label": str(original.relative_to(data_root)),
        "original_search_id": pilot.ORIGINAL_SEARCH_ID,
        "new_label": str(label_folder.relative_to(data_root)),
        "new_label_id": label.label_id,
        "new_search_id": label.search_run_id,
        "status": label.status,
        "reason": label.reason,
        "winner": None if winner is None else winner.candidate_id,
        "winner_plan": None if winner is None else describe(candidates, winner.candidate_id),
        "winner_score_s": None if winner is None else winner.score_s,
        "reevaluated_runs": measured,
        "new_simulations": len(missing),
        "total_simulations": outcome.simulation_count,
        "evidence_ok": final.ok,
        "evidence_problems": list(final.problems),
        "finalists": finalists,
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "reclasificacion.json").write_bytes(
        (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    print(f"Etiqueta nueva: {label_folder}")
    print(f"  estado: {label.status}; motivo: {label.reason}")
    if winner is not None:
        print(
            f"  ganador: {describe(candidates, winner.candidate_id)}; demora {winner.score_s:.2f} s"
        )
    print(f"  simulaciones nuevas: {len(missing)}; total {outcome.simulation_count}")
    print(f"  evidencia: {'TODO CUADRA' if final.ok else 'HAY PROBLEMAS'}")
    for problem in final.problems:
        print(f"  PROBLEMA: {problem}")
    return 0 if final.ok else 1


if __name__ == "__main__":
    sys.exit(main())
