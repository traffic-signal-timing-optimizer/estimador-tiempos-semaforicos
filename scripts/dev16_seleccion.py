"""DEV16 F4: simula en validación la mediana, XGBoost y el plan actual, y elige (D17 a D21 de F0).

1. Lee y verifica el conjunto (F2), la mediana (F2) y XGBoost (F3).
2. Cada candidato propone los verdes de los 8 escenarios de validación con referencia; la
   corrección de DEV13 los vuelve planes aplicables. El plan actual pasa por la misma corrección.
3. Simula cada plan con las semillas de finalistas del protocolo de desarrollo (2001 a 2013), con
   la regla de selección de las etiquetas (``selection-1.2.0``). Bitácora en
   ``datos/evidencia/dev16-f4/bitacora.jsonl``: si se corta, se relanza y sigue.
4. Elige con el orden de D17, calcula los intervalos de D20 y publica el registro en
   ``datos/derivados/selecciones/``.

No lee la prueba. Antes de empezar mide la memoria y el disco (D9).

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev16_seleccion.py --solo-propuestas
    .venv\\Scripts\\python.exe scripts\\dev16_seleccion.py
"""

import argparse
import ctypes
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import piloto_dev14 as pilot  # noqa: E402

from semaforo.app.doctor_probe import memory_bytes  # noqa: E402
from semaforo.aprendizaje.boosting import read_xgboost  # noqa: E402
from semaforo.aprendizaje.dataset import read_dataset  # noqa: E402
from semaforo.aprendizaje.model_selection import (  # noqa: E402
    CandidateInfo,
    SeedRecord,
    decide,
    plan_key,
    propose,
    publish_selection,
)
from semaforo.aprendizaje.train import read_training  # noqa: E402
from semaforo.aprendizaje.validation_runs import (  # noqa: E402
    JOURNAL_VERSION,
    ValidationSetup,
    simulate_proposals,
)
from semaforo.caso.case_validation import read_case  # noqa: E402
from semaforo.caso.network_map import build_network_map  # noqa: E402
from semaforo.dominio.adjust_order import parse_adjust_order  # noqa: E402
from semaforo.dominio.feasibility import prepare  # noqa: E402
from semaforo.dominio.protocol import parse_protocol  # noqa: E402
from semaforo.referencias.evaluation import free_memory_gate  # noqa: E402
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY  # noqa: E402
from semaforo.simulacion.demand_inputs import (  # noqa: E402
    read_routes,
    read_scenario,
    read_vehicle_types,
)
from semaforo.simulacion.environment import capture_environment  # noqa: E402
from semaforo.simulacion.runner import find_sumo, sumo_version  # noqa: E402

CASE = "caso-001"
DATA = ROOT / "datos"
DATASET = DATA / "derivados/conjuntos/caso-001/20261119T053015Z_5b3a6aac"
MEDIAN = DATA / "derivados/entrenamientos/caso-001/20261119T053015Z_2a9fb44b"
XGBOOST = DATA / "derivados/entrenamientos/caso-001/20261119T130833Z_b28c6adf"
SCENARIOS = DATA / "derivados/escenarios/caso-001/20261117T163422Z_3db09ef1/escenarios"
PROTOCOL = DATA / "derivados/protocolos/caso-001/dev16-desarrollo-v2.json"
EVIDENCE = DATA / "evidencia/dev16-f4"
POLICY = DEV16_DEVELOPMENT_POLICY
MIN_DISK_GB = 50


def main() -> int:  # noqa: PLR0915  (los pasos del guion, en orden)
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--solo-propuestas", action="store_true", help="no simula ni elige")
    parser.add_argument("--procesos", type=int, default=4, help="corridas a la vez (máximo 4)")
    parser.add_argument("--memoria-minima-mb", type=int, default=2000)
    arguments = parser.parse_args()
    if not 1 <= arguments.procesos <= 4:  # noqa: PLR2004
        raise SystemExit("--procesos va de 1 a 4 (D9)")
    dataset = read_dataset(DATASET).dataset
    median = read_training(MEDIAN)
    xgboost = read_xgboost(XGBOOST)
    if {median.model.dataset_id, xgboost.model.dataset_id} != {dataset.dataset_id}:
        raise SystemExit("los modelos no son del conjunto")
    case_dir = DATA / "casos" / CASE
    case = read_case(case_dir / "case.json")
    order = parse_adjust_order(
        json.loads((case_dir / "orden_de_ajuste.json").read_text(encoding="utf-8"))
    )
    prepared = prepare(case, order)
    program = DATA / "derivados/programas" / CASE / pilot.PILOT_PROGRAM
    current = {
        slot["id"]: float(slot["duration_s"])
        for slot in json.loads((program / "tramos.json").read_text(encoding="utf-8"))["slots"]
    }
    proposals = propose(
        dataset,
        prepared,
        {"median": median.model.predict, "xgboost": xgboost.predictor.predict},
        current,
    )
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    for proposal in proposals:
        final = proposal.final_s or {}
        print(
            f"{proposal.scenario_id} {proposal.candidate:12} {proposal.status:9} "
            + " ".join(f"{slot}={final.get(slot, float('nan')):g}" for slot in dataset.output_order)
            + f" ciclo={proposal.cycle_final_s}"
        )
    if arguments.solo_propuestas:
        return 0
    environment = capture_environment(ROOT)
    if environment.get("code_modified") != "false":
        print("El código tiene cambios sin confirmar: confírmelos antes de publicar.")
        return 2

    free_gb = shutil.disk_usage(DATA).free / 1024**3
    free_mb = (memory_bytes()[1] or 0) / pilot.MIB
    print(f"Recursos: {free_gb:.0f} GB de disco y {free_mb:.0f} MB de memoria libres")
    if free_gb < MIN_DISK_GB:
        print(f"Se detiene: quedan {free_gb:.0f} GB libres (mínimo {MIN_DISK_GB}, D9)")
        return 1
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), pilot.BELOW_NORMAL)

    protocol = parse_protocol(json.loads(PROTOCOL.read_text(encoding="utf-8")))
    shared = DATA / "escenarios" / CASE
    validation = [row.scenario_id for row in dataset.rows_of("validation")]
    binary = find_sumo()
    setup = ValidationSetup(
        case=case,
        case_dir=case_dir,
        network_map=build_network_map(case_dir / "osm.net.xml.gz", case),
        scenarios={sid: read_scenario(SCENARIOS / f"{sid}.json", case) for sid in validation},
        routes=read_routes(shared / "rutas.json"),
        vehicle_types=read_vehicle_types(shared / "tipos.json"),
        protocol=protocol,
        policy=POLICY,
        programs_root=DATA / "derivados/programas",
        inputs_root=DATA / "derivados/entradas",
        runs_root=DATA / "ejecuciones",
        sumo_options=pilot.SUMO_OPTIONS,
        sumo=binary,
    )
    identity: dict[str, object] = {
        "journal_version": JOURNAL_VERSION,
        "dataset_id": dataset.dataset_id,
        "median_training_id": median.record.training_id,
        "xgboost_training_id": xgboost.record.training_id,
        "protocol_id": protocol.protocol_id,
        "selection_rule": POLICY.rule_id,
        "seeds": list(protocol.seeds.finalists),
        "rules_version": prepared.rules_version,
        "sumo_version": sumo_version(binary),
        "sumo_options": dict(sorted(pilot.SUMO_OPTIONS.items())),
        "plans": sorted(
            f"{p.scenario_id}:{plan_key(p.final_s)}" for p in proposals if p.final_s is not None
        ),
    }

    def progress(record: SeedRecord, done: int, total: int) -> None:
        delay = "sin cifra" if record.mean_delay_s is None else f"{record.mean_delay_s:.1f} s"
        print(
            f"[{done}/{total}] {record.scenario_id} {record.plan_key} {record.seed}: {delay} "
            f"({record.incident_class or ','.join(record.problems)})",
            flush=True,
        )

    gate = free_memory_gate(arguments.memoria_minima_mb * pilot.MIB, lambda: memory_bytes()[1])
    records = simulate_proposals(
        setup,
        proposals,
        EVIDENCE / "bitacora.jsonl",
        identity,
        workers=arguments.procesos,
        can_start=gate,
        progress=progress,
    )
    selection = decide(
        dataset,
        proposals,
        records,
        [
            CandidateInfo(
                name="median",
                model_id=median.model.model_id,
                training_id=median.record.training_id,
            ),
            CandidateInfo(
                name="xgboost",
                model_id=xgboost.model.model_id,
                training_id=xgboost.record.training_id,
            ),
            CandidateInfo(name="current_plan", model_id=None, training_id=None),
        ],
        protocol_id=protocol.protocol_id,
        selection_rule=POLICY.rule_id,
        rules_version=prepared.rules_version,
        seeds=protocol.seeds.finalists,
    )
    stored = publish_selection(DATA, selection)
    summary = {
        "kind": "dev16_f4_seleccion",
        "selection_folder": stored.folder.relative_to(DATA).as_posix(),
        "selection_id": selection.selection_id,
        "winner": selection.winner,
        "winner_model_id": selection.winner_model_id,
        "reason": selection.reason,
        "candidates": [c.model_dump(mode="json") for c in selection.candidates],
        "results": [r.model_dump(mode="json") for r in selection.results],
        "intervals": [i.model_dump(mode="json") for i in selection.intervals],
        "simulations": len(records),
        "environment": environment,
    }
    target = EVIDENCE / f"resumen_{selection.selection_id}.json"
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Elegido: {selection.winner}. {selection.reason}")
    print(f"Publicado en {stored.folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
