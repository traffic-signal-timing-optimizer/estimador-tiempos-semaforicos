"""¿Aprende mejor el clasificador si los empates entre planes se ordenan con otro criterio?

Solo lectura: usa las corridas ya hechas de DEV24-M1 (41 planes con 3 semillas por escenario) y no
simula ni publica nada. **Los escenarios de prueba no se leen en ninguna comparación.**

La regla vigente ya desempata: a 2 s o menos del mejor gana el plan con menos cola. Aquí se cambia
solo el plan que se le enseña al clasificador (ADR13: mismas 4 entradas y misma configuración
``plan-d2-n050`` del modelo activo). Variantes, fijadas antes de ver resultados:

- ``actual``: la etiqueta publicada.
- ``comun``: entre los empatados, el plan que menos demora da en promedio en los escenarios con que
  se ajusta.
- ``corto``: entre los empatados, el de ciclo más corto.
- ``vecinos``: el plan con menor exceso medio de demora en los escenarios parecidos con que se
  ajusta: mismo patrón y nivel a 5 puntos o menos, contando el propio.
- ``todos``: se enseñan todos los empatados, cada uno con el mismo peso.

Empatan los planes sin colapsos en la búsqueda a ``TIE_S`` o menos del mejor, y siempre la etiqueta.

**Medida principal:** dejando afuera cada familia de entrenamiento, demora del plan elegido menos
la del plan que elige ``actual``, con las mismas semillas. El intervalo es del 95 % (t) sobre las
medias por familia.

**Se adopta una variante solo si cumple todo:** (1) el intervalo entero queda bajo cero; (2) no
elige más planes con colapso que ``actual``; (3) en validación, ajustando con todo el entrenamiento,
no demora más de ``VALIDATION_MARGIN_S`` sobre ``actual``. Si cumplen varias, la de menor demora.
Que el plan se repita menos se informa, pero no decide: variar sin reducir la demora no sirve.

Uso, desde la raíz del proyecto: ``.venv\\Scripts\\python.exe scripts\\empates_etiquetas.py``
"""

import json
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dev25_m1_margen import (
    DATASET,
    EVIDENCE,
    PROGRAMS,
    SUMMARY_INPUTS,
    Scenario,
    features_of,
    load_scenarios,
    read_json,
)

TIE_S = 2.0
VALIDATION_MARGIN_S = 0.5
NEIGHBOUR_POINTS = 5
T_975 = {7: 2.365, 8: 2.306, 10: 2.228, 33: 2.035}  # t de Student al 95 %, por grados de libertad
PARAMS = {
    "max_depth": 2,
    "eta": 0.1,
    "min_child_weight": 2.0,
    "subsample": 1.0,
    "colsample_bytree": 1.0,
    "lambda": 1.0,
    "objective": "multi:softprob",
    "tree_method": "hist",
    "seed": 16,
    "nthread": 1,
    "device": "cpu",
}
ROUNDS = 50
VARIANTS = ("actual", "comun", "corto", "vecinos", "todos")


def read_cycles(scenario_id: str) -> dict[str, float]:
    cycles: dict[str, float] = {}
    for line in (EVIDENCE / scenario_id / "bitacora.jsonl").read_text("utf-8").splitlines():
        if '"type": "program"' in line or '"type":"program"' in line:
            record = json.loads(line)
            slots = read_json(PROGRAMS / record["program_dir"] / "tramos.json")
            cycles[record["candidate_id"]] = float(slots["cycle_s"])
    return cycles


def tied(s: Scenario) -> list[str]:
    best = s.best()
    near = {c for c in s.search if not s.collapsed(c) and s.mean(c) <= best + TIE_S}
    return sorted(near | {s.winner})


def excess(s: Scenario, plan: str) -> float:
    return s.mean(plan) - s.best()


def labels(
    variant: str, fit: list[Scenario], cycles: dict[str, float]
) -> list[tuple[Scenario, str, float]]:
    """Lo que se enseña: (escenario, plan, peso). Solo mira los escenarios con que se ajusta."""
    if variant == "actual":
        return [(s, s.winner, 1.0) for s in fit]
    if variant == "todos":
        return [(s, c, 1.0 / len(tied(s))) for s in fit for c in tied(s)]
    if variant == "corto":
        return [(s, min(tied(s), key=lambda c: (cycles[c], c)), 1.0) for s in fit]
    plans = sorted(fit[0].search)
    if variant == "comun":
        general = {c: st.mean(excess(s, c) for s in fit) for c in plans}
        return [(s, min(tied(s), key=lambda c: (general[c], c)), 1.0) for s in fit]
    out: list[tuple[Scenario, str, float]] = []
    for s in fit:
        near = [
            o for o in fit if o.pattern == s.pattern and abs(o.level - s.level) <= NEIGHBOUR_POINTS
        ]
        usable = [c for c in plans if not s.collapsed(c)]
        chosen = min(usable, key=lambda c: (st.mean(excess(o, c) for o in near), c))
        out.append((s, chosen, 1.0))
    return out


def choose(
    variant: str,
    fit: list[Scenario],
    test: list[Scenario],
    features: dict[str, np.ndarray],
    cycles: dict[str, float],
) -> dict[str, str]:
    rows = labels(variant, fit, cycles)
    classes = sorted({plan for _, plan, _ in rows})
    if len(classes) == 1:
        return {s.scenario_id: classes[0] for s in test}
    # El orden de las clases solo decide empates exactos de probabilidad.
    index = {c: i for i, c in enumerate(classes)}
    data = xgb.DMatrix(
        np.array([features[s.scenario_id] for s, _, _ in rows]),
        label=np.array([index[c] for _, c, _ in rows], dtype=float),
        weight=np.array([w for _, _, w in rows]),
        nthread=1,
    )
    booster = xgb.train(PARAMS | {"num_class": len(classes)}, data, ROUNDS)
    probabilities = booster.predict(
        xgb.DMatrix(np.array([features[s.scenario_id] for s in test]), nthread=1)
    )
    return {
        s.scenario_id: classes[int(np.argmax(row))]
        for s, row in zip(test, probabilities, strict=True)
    }


def describe(name: str, rows: list[Scenario], picks: dict[str, str], base: dict[str, str]) -> None:
    delay = st.mean(s.mean(picks[s.scenario_id]) for s in rows)
    loss = [excess(s, picks[s.scenario_id]) for s in rows]
    by_family: dict[str, list[float]] = defaultdict(list)
    for s in rows:
        by_family[s.family].append(s.mean(picks[s.scenario_id]) - s.mean(base[s.scenario_id]))
    means = [st.mean(v) for v in by_family.values()]
    mean = st.mean(means)
    half = 0.0
    if len(means) > 1 and st.stdev(means) > 0:
        half = T_975[len(means) - 1] * st.stdev(means) / len(means) ** 0.5
    collapses = sum(s.collapsed(picks[s.scenario_id]) for s in rows)
    changed = sum(picks[k] != base[k] for k in picks)
    top, times = Counter(picks.values()).most_common(1)[0]
    print(
        f"   {name:<8} demora {delay:6.2f} | menos actual {mean:+6.2f} "
        f"({mean - half:+.2f} a {mean + half:+.2f}) | exceso medio {st.mean(loss):5.2f}, "
        f"peor {max(loss):5.1f} | colapsos {collapses} | cambia {changed:2d} de {len(rows)} | "
        f"planes {len(set(picks.values()))}, el más usado {top[-6:]} {times}/{len(rows)}"
    )


def main() -> int:
    everything = load_scenarios(EVIDENCE)
    width = read_json(DATASET / "conjunto.json")["vector_inputs"]
    features = features_of(slice(width, width + SUMMARY_INPUTS))
    known = [s for s in everything.values() if s.scenario_id in features]
    train = [s for s in known if s.partition == "train"]
    val = [s for s in known if s.partition == "validation"]
    cycles = read_cycles(train[0].scenario_id)
    sizes = [len(tied(s)) for s in train]
    print(
        f"Entrenamiento {len(train)}, validación {len(val)}. Planes empatados (a {TIE_S} s o "
        f"menos) por escenario: mediana {st.median(sizes)}, de {min(sizes)} a {max(sizes)}; "
        f"con más de uno {sum(n > 1 for n in sizes)} de {len(sizes)}"
    )
    print("Qué se enseña (entrenamiento completo):")
    for variant in VARIANTS:
        taught: defaultdict[float, float] = defaultdict(float)
        for _, plan, weight in labels(variant, train, cycles):
            taught[cycles[plan]] += weight
        text = ", ".join(
            f"{c:.0f} s: {n:.0f}" for c, n in sorted(taught.items(), key=lambda i: -i[1])[:6]
        )
        print(f"   {variant:<8} {text}")
    out: dict[str, dict[str, str]] = {v: {} for v in VARIANTS}
    for family in sorted({s.family for s in train}):
        fit = [s for s in train if s.family != family]
        held = [s for s in train if s.family == family]
        for variant in VARIANTS:
            out[variant] |= choose(variant, fit, held, features, cycles)
    print("Dejando afuera cada familia de entrenamiento (medida principal):")
    for variant in VARIANTS:
        describe(variant, train, out[variant], out["actual"])
    for pattern in ("P1", "P2", "P3", "P4"):
        print(f"  solo {pattern}:")
        rows = [s for s in train if s.pattern == pattern]
        for variant in VARIANTS:
            picks = {s.scenario_id: out[variant][s.scenario_id] for s in rows}
            describe(variant, rows, picks, out["actual"])
    picks_val = {v: choose(v, train, val, features, cycles) for v in VARIANTS}
    print("Validación, ajustando con todo el entrenamiento:")
    for variant in VARIANTS:
        describe(variant, val, picks_val[variant], picks_val["actual"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
