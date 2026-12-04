"""¿Mejora el clasificador al sumarle los 12 escenarios de ``ampliacion_p3.py``?

Solo lectura: no simula ni publica. **Los escenarios de prueba no se leen.** Compara el mismo
clasificador del modelo activo (4 entradas, ``plan-d2-n050``) ajustado con los 68 escenarios de
entrenamiento de hoy (``hoy``) y con esos más los nuevos (``ampliado``). Ningún escenario se evalúa
con un clasificador que haya visto a su familia.

**Medida principal:** en las 6 familias nuevas, demora (3 semillas de búsqueda) del plan que elige
``ampliado`` menos la del que elige ``hoy``. Intervalo del 95 % (t) sobre las medias por familia.

**Vale la pena un modelo nuevo solo si cumple todo** (fijado antes de simular):

1. en las familias nuevas, el intervalo entero queda bajo cero;
2. en las 34 familias de antes, dejando afuera cada una, la diferencia media no pasa de +0,5 s;
3. en validación, la diferencia media no pasa de +0,5 s;
4. en ninguno de los tres grupos elige más planes con colapso que ``hoy``.

Se informa además, sin decidir, una versión más dura de la medida principal: al evaluar una familia
nueva tampoco se usan las nuevas a ``NEAR_POINTS`` puntos o menos, que se le parecen mucho.

Cumplir no reemplaza al modelo activo: el hueco se conoció por la prueba de DEV26, así que un
modelo nuevo necesita una prueba final nueva.

Uso, desde la raíz del proyecto: ``.venv\\Scripts\\python.exe scripts\\ampliacion_p3_evaluar.py``
"""

import statistics as st
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from ampliacion_p3 import WORKSPACE, scenario_folder  # noqa: E402
from dev25_m1_margen import (  # noqa: E402
    DATASET,
    EVIDENCE,
    SUMMARY_INPUTS,
    Scenario,
    features_of,
    load_scenarios,
    read_json,
)
from empates_etiquetas import T_975, choose, excess, read_cycles  # noqa: E402

from semaforo.aprendizaje.features import demand_inputs  # noqa: E402
from semaforo.caso.case_validation import read_case  # noqa: E402
from semaforo.datos.scenario_set import read_scenario_set  # noqa: E402

MARGIN_S = 0.5
NEAR_POINTS = 2
T = T_975 | {5: 2.571}
Picks = dict[str, str]


def new_features(width: int) -> dict[str, np.ndarray]:
    case = read_case(WORKSPACE / "casos" / "caso-001" / "case.json")
    return {
        s.scenario_id: np.array(demand_inputs(case, s.request.demand)[width:], float)
        for s in read_scenario_set(scenario_folder()).scenarios
    }


def compare(
    name: str, rows: list[Scenario], today: Picks, wider: Picks
) -> tuple[float, float, int]:
    """Muestra el grupo y devuelve (diferencia media, límite superior, colapsos de más)."""
    families = sorted({s.family for s in rows})
    means = [
        st.mean(
            s.mean(wider[s.scenario_id]) - s.mean(today[s.scenario_id])
            for s in rows
            if s.family == family
        )
        for family in families
    ]
    mean, half = st.mean(means), T[len(means) - 1] * st.stdev(means) / len(means) ** 0.5
    print(f"{name} ({len(rows)} escenarios, {len(families)} familias)")
    collapses: list[int] = []
    for label, picks in (("hoy", today), ("ampliado", wider)):
        loss = [excess(s, picks[s.scenario_id]) for s in rows]
        collapses.append(sum(s.collapsed(picks[s.scenario_id]) for s in rows))
        same = sum(picks[s.scenario_id] == s.winner for s in rows)
        times = Counter(picks[s.scenario_id] for s in rows).most_common(1)[0][1]
        print(
            f"   {label:<8} demora {st.mean(s.mean(picks[s.scenario_id]) for s in rows):6.2f} | "
            f"exceso medio {st.mean(loss):5.2f}, peor {max(loss):5.1f} | "
            f"colapsos {collapses[-1]} | igual a la etiqueta {same} | "
            f"el plan más usado {times} de {len(rows)}"
        )
    print(f"   ampliado menos hoy: {mean:+.2f} s/veh ({mean - half:+.2f} a {mean + half:+.2f})")
    return mean, mean + half, collapses[1] - collapses[0]


def show_changes(
    rows: list[Scenario], today: Picks, wider: Picks, cycles: dict[str, float]
) -> None:
    """Los escenarios en que cambia el plan (se agregó después del resultado; no decide)."""
    for s in sorted(rows, key=lambda s: s.scenario_id):
        a, b = today[s.scenario_id], wider[s.scenario_id]
        if a != b:
            print(
                f"      cambia {s.scenario_id}: mejor {cycles[s.winner]:.0f} | "
                f"hoy {cycles[a]:.0f} ({excess(s, a):+.1f}) | "
                f"ampliado {cycles[b]:.0f} ({excess(s, b):+.1f})"
            )


def main() -> int:
    known = load_scenarios(EVIDENCE)
    width = read_json(DATASET / "conjunto.json")["vector_inputs"]
    features = features_of(slice(width, width + SUMMARY_INPUTS))
    old = [s for s in known.values() if s.scenario_id in features and s.partition == "train"]
    val = [s for s in known.values() if s.scenario_id in features and s.partition == "validation"]
    new = list(load_scenarios(WORKSPACE / "evidencia" / "dev24-m1").values())
    features |= new_features(width)
    cycles = read_cycles(old[0].scenario_id)
    if {tuple(sorted(s.search)) for s in (*old, *val, *new)} != {tuple(sorted(cycles))}:
        raise SystemExit("los escenarios no comparten el mismo menú de planes")
    print(f"Entrenamiento de hoy {len(old)}, nuevos {len(new)}, validación {len(val)}")

    def pick(fit: list[Scenario], held: list[Scenario]) -> Picks:
        return choose("actual", fit, held, features, cycles)

    today_new = pick(old, new)
    wider_new: Picks = {}
    strict_new: Picks = {}
    for family in sorted({s.family for s in new}):
        held = [s for s in new if s.family == family]
        level = held[0].level
        wider_new |= pick([*old, *(s for s in new if s.family != family)], held)
        far = [s for s in new if abs(s.level - level) > NEAR_POINTS]
        strict_new |= pick([*old, *far], held)
    today_old: Picks = {}
    wider_old: Picks = {}
    for family in sorted({s.family for s in old}):
        held = [s for s in old if s.family == family]
        fit = [s for s in old if s.family != family]
        today_old |= pick(fit, held)
        wider_old |= pick([*fit, *new], held)

    print("\nEscenarios nuevos (ciclo en s y exceso sobre el mejor plan en s/veh):")
    for s in sorted(new, key=lambda s: s.scenario_id):
        a, b = today_new[s.scenario_id], wider_new[s.scenario_id]
        print(
            f"   {s.scenario_id} mejor {cycles[s.winner]:.0f} | hoy {cycles[a]:.0f} "
            f"({excess(s, a):+.1f}) | ampliado {cycles[b]:.0f} ({excess(s, b):+.1f})"
        )
    print()
    main_group = compare("1. Familias nuevas", new, today_new, wider_new)
    compare("   Familias nuevas, sin usar las cercanas (no decide)", new, today_new, strict_new)
    old_group = compare("2. Familias de antes", old, today_old, wider_old)
    show_changes(old, today_old, wider_old, cycles)
    val_group = compare("3. Validación", val, pick(old, val), pick([*old, *new], val))
    checks = {
        "1 intervalo entero bajo cero en las nuevas": main_group[1] < 0,
        "2 familias de antes no empeoran": old_group[0] <= MARGIN_S,
        "3 validación no empeora": val_group[0] <= MARGIN_S,
        "4 no hay más colapsos": max(main_group[2], old_group[2], val_group[2]) <= 0,
    }
    print("\nCriterios:")
    for name, ok in checks.items():
        print(f"   {name}: {'cumple' if ok else 'NO cumple'}")
    print("Vale la pena un modelo nuevo: " + ("sí" if all(checks.values()) else "no"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
