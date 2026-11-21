"""Ensayo de la calibración con verdad conocida (DEV23 F3). No usa datos de campo.

1. Se fijan unos parámetros «verdaderos», distintos de los iniciales y dentro de los rangos.
2. Se simulan los periodos con esos parámetros y con semillas distintas de las de calibración.
   Los vehículos que cruzan y la cola al terminar el rojo, promediados, hacen de «observado»
   (``origin: synthetic_truth``, nunca se presenta como dato de campo).
3. Se calibra con ``run_calibration`` como se haría con datos reales.
4. Se mide si la calibración se acerca a la verdad: si el mejor candidato tiene menos error que
   los valores iniciales y si sus parámetros quedan más cerca de los verdaderos.

Uso:
    python scripts/ensayo_calibracion.py <espacio de trabajo> [--humo] [--workers N]

El espacio de trabajo debe ser una carpeta de evidencia (por ejemplo
``datos/evidencia/dev23-f3/ws``): ahí quedan las entradas, las corridas y los resultados. Las
rutas y los tipos del caso se copian a ``<ws>/escenarios/caso-001``.
"""

import argparse
import json
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean

from semaforo.app.calibration_commands import (
    candidate_result,
    load_setup,
    pair_units,
    period_scenario,
    read_observations,
    run_calibration,
    simulate_period,
)
from semaforo.caso.calibration_file import read_calibration
from semaforo.caso.field_count_file import read_case_field_count
from semaforo.dominio.calibration import CalibrationObservations, CalibrationPeriod, DemandFlow
from semaforo.simulacion.calibration_types import apply_candidate
from semaforo.simulacion.runner import find_sumo

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "datos" / "casos" / "caso-001" / "case.json"
PROGRAM = ROOT / "datos" / "derivados" / "programas" / "caso-001" / "20261031T041338Z_63437585"
PROTOCOL = ROOT / "datos" / "derivados" / "protocolos" / "caso-001" / "dev16-desarrollo-v2.json"
SCENARIO = ROOT / "datos" / "escenarios" / "caso-001" / "ESC-SINT-001.json"
TRUTH = {
    ("passenger", "tau"): 1.3,
    ("passenger", "minGap"): 1.6,
    ("passenger", "accel"): 2.0,
    ("passenger", "sigma"): 0.35,
    ("motorcycle", "tau"): 1.2,
    ("motorcycle", "minGap"): 0.8,
    ("motorcycle", "accel"): 3.2,
    ("motorcycle", "sigma"): 0.4,
}
TRUTH_SEEDS = (7, 8, 9)
SCALES = {"ENS-P1": 1.0, "ENS-P2": 0.8}
"""Dos periodos: la demanda sintética de ESC-SINT-001 y la misma al 80 %."""


def main() -> None:  # noqa: PLR0915  (un ensayo de principio a fin, en orden)
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--humo", action="store_true", help="1 periodo, 2 candidatos, 1 semilla")
    parser.add_argument("--workers", type=int, default=4)
    arguments = parser.parse_args()
    workspace = arguments.workspace.resolve()
    shared = workspace / "escenarios" / "caso-001"
    shared.mkdir(parents=True, exist_ok=True)
    for name in ("rutas.json", "tipos.json"):
        if not (shared / name).exists():
            shutil.copyfile(ROOT / "datos" / "escenarios" / "caso-001" / name, shared / name)
    sumo = find_sumo()
    setup = load_setup(workspace, CASE, PROGRAM, PROTOCOL, sumo)
    config = read_calibration(CASE)
    base = json.loads(SCENARIO.read_text(encoding="utf-8"))["request"]["demand"]
    scales = {"ENS-P1": 1.0} if arguments.humo else SCALES
    seeds = TRUTH_SEEDS[:1] if arguments.humo else TRUTH_SEEDS
    draft = CalibrationObservations(
        case_id=setup.case.case_id,
        case_version=setup.case.case_version,
        origin="synthetic_truth",
        purpose="ajuste",
        volume_units={"pendiente": ["M01"]},
        periods=[
            CalibrationPeriod(
                period_id=period_id,
                day="2026-11-02",
                start=f"2026-11-02T0{7 + i}:30:00-05:00",
                end=f"2026-11-02T0{7 + i}:45:00-05:00",
                demand=[
                    DemandFlow(
                        movement_id=row["movement_id"],
                        flow_vph=round(row["flow_vph"] * scale, 3),
                        composition=row["composition"],
                    )
                    for row in base
                ],
                volumes={},
                queues={},
            )
            for i, (period_id, scale) in enumerate(scales.items())
        ],
        sources={"ensayo": "verdad conocida de DEV23 F3; demanda de ESC-SINT-001"},
    )
    truth_types = apply_candidate(setup.base_types, TRUTH)
    field_count = read_case_field_count(CASE)
    if field_count is None:
        sys.exit("el caso no tiene conteo de campo")
    units = pair_units(setup.case, field_count)
    periods: list[CalibrationPeriod] = []
    started = time.perf_counter()
    for period in draft.periods:
        scenario = period_scenario(setup.case, draft, period)
        outcomes = [
            simulate_period(setup, truth_types, scenario, config.queue_points, seed, sumo)
            for seed in seeds
        ]
        good = [o for o in outcomes if o.status == "succeeded"]
        if not good:
            sys.exit(f"la verdad no se pudo simular en {period.period_id}: {outcomes[0].reason}")
        volumes = {
            unit: round(fmean(sum(o.volumes[m] for m in members) for o in good))
            for unit, members in units.items()
        }
        queues = {
            line: fmean(v for o in good if (v := o.queues.get(line)) is not None)
            for line in good[0].queues
            if any(o.queues.get(line) is not None for o in good)
        }
        periods.append(period.model_copy(update={"volumes": volumes, "queues": queues}))
        print(f"verdad {period.period_id}: {len(good)} semillas, colas {queues}", flush=True)
    truth_s = time.perf_counter() - started
    observations = draft.model_copy(update={"periods": periods, "volume_units": units})
    path = workspace / "observaciones_verdad.json"
    path.write_text(observations.model_dump_json(indent=2) + "\n", encoding="utf-8")
    read_observations(path)
    limit = 2 if arguments.humo else None
    started = time.perf_counter()
    result = run_calibration(
        workspace,
        CASE,
        path,
        program_folder=PROGRAM,
        protocol_path=PROTOCOL,
        workers=arguments.workers,
        sumo=sumo,
        candidate_limit=limit,
        progress=lambda done, total: print(f"{done}/{total}", flush=True),
    )
    calibration_s = time.perf_counter() - started
    data = json.loads((workspace / result.folder / "resultado.json").read_text(encoding="utf-8"))
    candidates = {c["index"]: c for c in data["candidates"]}
    specs = {(p["vehicle_class"], p["attribute"]): p for p in data["parameters"]}

    def distance(values: dict[str, float]) -> float:
        """Distancia a la verdad, con cada parámetro llevado a su rango (0 a 1)."""
        total = 0.0
        for (vclass, attribute), true in TRUTH.items():
            spec = specs[vclass, attribute]
            span = spec["max"] - spec["min"]
            total += ((values[f"{vclass}.{attribute}"] - true) / span) ** 2
        return total**0.5

    # Piso de ruido: la verdad, simulada con las semillas de la calibración, frente a lo observado
    # (que salió de otras semillas). Ningún candidato debería quedar muy por debajo de este piso:
    # si queda, la calibración está ajustando el azar de SUMO y no los parámetros.
    floor_runs = {
        (0, period.period_id, seed): simulate_period(
            setup,
            truth_types,
            period_scenario(setup.case, observations, period),
            config.queue_points,
            seed,
            sumo,
        )
        for period in observations.periods
        for seed in config.sumo_seeds
    }
    floor = candidate_result(0, TRUTH, observations, config, floor_runs)
    initial = candidates[0]
    best = candidates.get(result.best) if result.best is not None else None
    report = {
        "schema_version": "1.0.0",
        "created_at": datetime.now(UTC).isoformat(),
        "kind": "humo" if arguments.humo else "ensayo",
        "truth": {f"{c}.{a}": v for (c, a), v in TRUTH.items()},
        "truth_seeds": list(seeds),
        "calibration_folder": result.folder,
        "candidates": result.candidates,
        "runs": result.runs,
        "failed_runs": result.failed_runs,
        "initial": {"score": initial["score"], "distance": distance(initial["values"])},
        "best": None
        if best is None
        else {"index": best["index"], "score": best["score"], "distance": distance(best["values"])},
        "ranking_by_distance_of_best": None
        if best is None
        else sorted((distance(c["values"]), i) for i, c in candidates.items()).index(
            (distance(best["values"]), best["index"])
        )
        + 1,
        "floor": {
            "score": floor.score,
            "volume": floor.volume_mean_relative_error,
            "queue": floor.queue_mean_abs_error_veh,
        },
        "seconds": {"truth": truth_s, "calibration": calibration_s},
    }
    out = workspace / ("humo.json" if arguments.humo else "ensayo.json")
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
