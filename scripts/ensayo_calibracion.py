"""Ensayo de la calibración con verdad conocida (DEV23 F3, repetido con P1 a P4). Sin datos reales.

1. Se fijan unos parámetros «verdaderos», distintos de los iniciales y dentro de los rangos
   (con P1, solo los tres de los autos; lo demás queda en su valor inicial).
2. Se simulan 8 periodos (P4) con esos parámetros, cada uno con **una sola** semilla distinta de
   las de calibración: como un periodo de video, que es una sola realización. Los vehículos que
   cruzan y la cola al terminar el rojo hacen de «observado» (``origin: synthetic_truth``, nunca
   se presenta como dato de campo).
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
}
SCALES = {f"ENS-P{i + 1}": round(1.0 - 0.05 * i, 2) for i in range(8)}
"""Ocho periodos (P4): la demanda sintética de ESC-SINT-001 del 100 % al 65 %, de 5 en 5."""
TRUTH_SEEDS = {f"ENS-P{i + 1}": 7 + i for i in range(20)}
"""Una semilla por periodo, distinta de las de calibración: una sola realización, como en campo."""


def main() -> None:  # noqa: PLR0915  (un ensayo de principio a fin, en orden)
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--humo", action="store_true", help="1 periodo y 2 candidatos")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--escalas",
        help="niveles de demanda separados por comas (por ejemplo 0.3,0.34); uno por periodo",
    )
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
    scales = SCALES
    if arguments.escalas:
        scales = {
            f"ENS-P{i + 1}": float(value) for i, value in enumerate(arguments.escalas.split(","))
        }
    if arguments.humo:
        scales = dict(list(scales.items())[:1])
    draft = CalibrationObservations(
        case_id=setup.case.case_id,
        case_version=setup.case.case_version,
        origin="synthetic_truth",
        purpose="ajuste",
        volume_units={"pendiente": ["M01"]},
        periods=[
            CalibrationPeriod(
                period_id=period_id,
                day=f"2026-11-{2 + i:02d}",
                start=f"2026-11-{2 + i:02d}T07:30:00-05:00",
                end=f"2026-11-{2 + i:02d}T07:45:00-05:00",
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
        seed = TRUTH_SEEDS[period.period_id]
        truth = simulate_period(setup, truth_types, scenario, config.queue_points, seed, sumo)
        if truth.status != "succeeded":
            sys.exit(f"la verdad no se pudo simular en {period.period_id}: {truth.reason}")
        volumes = {unit: sum(truth.volumes[m] for m in members) for unit, members in units.items()}
        queues = {line: v for line, v in truth.queues.items() if v is not None}
        periods.append(period.model_copy(update={"volumes": volumes, "queues": queues}))
        print(f"verdad {period.period_id} (semilla {seed}): colas {queues}", flush=True)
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

    def rank(index: int) -> int:
        """Puesto del candidato entre todos, del más cercano a la verdad al más lejano."""
        order = sorted((distance(c["values"]), i) for i, c in candidates.items())
        return [i for _, i in order].index(index) + 1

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
    lowest = candidates.get(result.lowest) if result.lowest is not None else None
    report = {
        "schema_version": "1.0.0",
        "created_at": datetime.now(UTC).isoformat(),
        "kind": "humo" if arguments.humo else "ensayo",
        "truth": {f"{c}.{a}": v for (c, a), v in TRUTH.items()},
        "scales": scales,
        "truth_seeds": {p.period_id: TRUTH_SEEDS[p.period_id] for p in observations.periods},
        "calibration_folder": result.folder,
        "candidates": result.candidates,
        "runs": result.runs,
        "failed_runs": result.failed_runs,
        "initial": {"score": initial["score"], "distance": distance(initial["values"])},
        "chosen": None
        if best is None
        else {
            "index": best["index"],
            "score": best["score"],
            "distance": distance(best["values"]),
            "rank_by_distance": rank(best["index"]),
        },
        "lowest": None
        if lowest is None
        else {
            "index": lowest["index"],
            "score": lowest["score"],
            "distance": distance(lowest["values"]),
            "rank_by_distance": rank(lowest["index"]),
        },
        "noise_band": result.noise_band,
        "equivalents": [
            {"index": i, "score": candidates[i]["score"], "rank_by_distance": rank(i)}
            for i in result.equivalents
        ],
        "nearest_to_truth": min(candidates, key=lambda i: distance(candidates[i]["values"])),
        "warnings": result.warnings,
        "floor": {
            "score": floor.score,
            "volume_weighted": floor.volume_weighted_error,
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
