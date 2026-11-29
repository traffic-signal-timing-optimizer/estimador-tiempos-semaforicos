"""DEV25-M1: margen de adaptación y prueba de modelos que eligen un plan completo (solo lectura).

Lee la evidencia de DEV24-M1, el conjunto, la validación cruzada y la selección de DEV25-M1, y
muestra las cifras del acta ``2026-11-29-dev25-m1-verificacion``. No simula ni escribe archivos.
Los escenarios de prueba solo aparecen en el control de calidad del etiquetado (sección 5), que no
mira resultados de modelos; todo lo demás usa entrenamiento y validación.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev25_m1_margen.py
"""

import argparse
import json
import statistics as st
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
EVIDENCE = DATA / "evidencia" / "dev24-m1"
DATASET = DATA / "derivados" / "conjuntos" / "caso-001" / "20261129T023618Z_9cd204ac"
TRAINING = DATA / "derivados" / "entrenamientos" / "caso-001" / "20261129T023632Z_2428b0fd"
SELECTION = DATA / "derivados" / "selecciones" / "caso-001" / "20261129T030717Z_5a0e293b"
PROGRAMS = DATA / "derivados" / "programas"

T_95 = {12: 2.179, 21: 2.080}  # t de Student al 95 %, por grados de libertad
HIGH_LEVEL = 75  # nivel de demanda (%) desde el que se habla de tráfico alto
BIG_ERROR_S = 5.0
SAME_S = 1e-9
FOLDS = 4
DRAWS = 20
FRACTIONS = (0.5, 0.75, 1.0)
CLF = {"max_depth": 2, "eta": 0.1, "min_child_weight": 2, "seed": 16}
CLF_ROUNDS = 50
SUMMARY_INPUTS = 4
STABILITY = ((2, 50), (2, 150), (3, 50), (3, 150))
Outcome = dict[str, Any]


@dataclass
class Scenario:
    """Lo que se necesita de un escenario etiquetado."""

    scenario_id: str
    partition: str
    winner: str
    search: dict[str, list[Outcome]] = field(default_factory=dict[str, list[Outcome]])
    finals: dict[str, dict[int, float]] = field(default_factory=dict[str, dict[int, float]])

    @property
    def family(self) -> str:
        return self.scenario_id[:7]

    @property
    def pattern(self) -> str:
        return self.scenario_id[:2]

    @property
    def level(self) -> int:
        return int(self.scenario_id[4:7])

    def mean(self, plan: str) -> float:
        return st.mean(o["mean_delay_s"] for o in self.search[plan])

    def collapsed(self, plan: str) -> bool:
        return any(o["incident_class"] == "collapse" for o in self.search[plan])

    def best(self) -> float:
        return min(self.mean(c) for c in self.search if not self.collapsed(c))


def read_json(path: Path) -> Any:  # noqa: ANN401  (cada archivo tiene su forma)
    return json.loads(path.read_text(encoding="utf-8"))


def load_scenarios(folder: Path) -> dict[str, Scenario]:
    out: dict[str, Scenario] = {}
    for item in sorted(folder.iterdir()):
        if not (item / "resumen.json").exists():
            continue
        summary = read_json(item / "resumen.json")
        scenario = Scenario(item.name, summary["partition"], summary["winner"])
        search: dict[str, list[Outcome]] = defaultdict(list)
        finals: dict[str, dict[int, float]] = defaultdict(dict)
        for line in (item / "bitacora.jsonl").read_text(encoding="utf-8").splitlines()[1:]:
            record = json.loads(line)
            if record.get("type") != "seed":
                continue
            outcome = record["outcome"]
            if record["stage"] == "search":
                search[record["candidate_id"]].append(outcome)
            else:
                finals[record["candidate_id"]][outcome["seed"]] = outcome["mean_delay_s"]
        scenario.search, scenario.finals = dict(search), dict(finals)
        out[item.name] = scenario
    return out


def interval(values: list[float]) -> tuple[float, float, float]:
    mean = st.mean(values)
    half = T_95[len(values) - 1] * st.stdev(values) / len(values) ** 0.5
    return mean, mean - half, mean + half


def fixed_loss(s: Scenario, plan: str) -> float | None:
    """Cuánto peor es el plan fijo que la etiqueta: 13 semillas si ambos fueron finalistas."""
    if plan in s.finals and s.winner in s.finals:
        return st.mean(s.finals[plan][k] - s.finals[s.winner][k] for k in s.finals[s.winner])
    if not s.collapsed(plan):
        return s.mean(plan) - s.best()
    return None


def section_menu(scen: dict[str, Scenario]) -> None:
    menus = {tuple(sorted(s.search)) for s in scen.values()}
    some = next(iter(scen.values()))
    cycles = []
    for line in (EVIDENCE / some.scenario_id / "bitacora.jsonl").read_text("utf-8").splitlines():
        record = json.loads(line)
        if record.get("type") == "program":
            cycles.append(read_json(PROGRAMS / record["program_dir"] / "tramos.json")["cycle_s"])
    print(
        f"1. Menú: {len(menus)} menú distinto en {len(scen)} escenarios, {len(some.search)} "
        f"planes, ciclos de {min(cycles):.0f} a {max(cycles):.0f} s"
    )


def section_fixed(dev: list[Scenario], plan: str) -> None:
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for s in dev:
        loss = fixed_loss(s, plan)
        if loss is not None:
            groups[(s.pattern, "alto" if s.level >= HIGH_LEVEL else "bajo")].append(loss)
    every = [v for values in groups.values() for v in values]
    print(
        f"2. Pérdida de usar siempre el plan {plan[-6:]} (entrenamiento y validación): "
        f"media {st.mean(every):.2f} s"
    )
    for (pattern, band), values in sorted(groups.items()):
        print(
            f"   {pattern} {band:<4} n={len(values):2d} media {st.mean(values):5.2f} "
            f"máx {max(values):5.2f}"
        )


def selection_delays() -> dict[str, dict[str, dict[int, float]]]:
    selection = read_json(SELECTION / "seleccion.json")
    keys = selection["plan_keys"]
    out: dict[str, dict[str, dict[int, float]]] = defaultdict(lambda: defaultdict(dict))
    for record in selection["seed_records"]:
        for name in keys:
            if record["plan_key"] == keys[name][record["scenario_id"]]:
                out[name][record["scenario_id"]][record["seed"]] = record["mean_delay_s"]
    return out


def section_validation(val: list[Scenario], plan: str, sel: dict[str, Any]) -> None:
    same = sum(
        abs(s.finals[plan][k] - sel["median"][s.scenario_id][k]) < SAME_S
        for s in val
        if s.winner == plan
        for k in s.finals[plan]
    )
    label = {s.scenario_id: st.mean(s.finals[s.winner].values()) for s in val}
    means = {n: {e: st.mean(v.values()) for e, v in sel[n].items()} for n in sel}
    med, xgb_, cur = (st.mean(means[n].values()) for n in ("median", "xgboost", "current_plan"))
    print(f"3. Validación, 13 semillas: semillas idénticas entre etapas {same}")
    print(
        f"   etiqueta {st.mean(label.values()):.2f} | mediana {med:.2f} | xgboost {xgb_:.2f} | "
        f"vigente {cur:.2f}"
    )
    for name in ("median", "xgboost"):
        m, low, high = interval([means[name][e] - label[e] for e in label])
        print(f"   {name} menos etiqueta: {m:.2f} s (IC {low:.2f} a {high:.2f})")


def section_off_menu(val: list[Scenario], sel: dict[str, Any]) -> None:
    better = safe = 0
    for s in val:
        lab = s.finals[s.winner]
        m, _, high = interval([sel["xgboost"][s.scenario_id][k] - lab[k] for k in lab])
        better += m < 0
        safe += high < 0
    print(
        f"4. XGBoost (fuera del menú) mejor que la etiqueta en {better} de {len(val)}; "
        f"con diferencia segura en {safe}"
    )


def section_random_collapses(scen: dict[str, Scenario]) -> None:
    found = []
    for s in scen.values():
        best = s.best()
        for c, outcomes in s.search.items():
            flags = [o["incident_class"] == "collapse" for o in outcomes]
            if 0 < sum(flags) < len(flags):
                kept = [o["mean_delay_s"] for o, f in zip(outcomes, flags, strict=True) if not f]
                if st.mean(kept) < best:
                    found.append(
                        (
                            s.scenario_id,
                            s.partition,
                            c[-6:],
                            round(st.mean(kept), 1),
                            round(best, 1),
                        )
                    )
    print(
        f"5. Planes excluidos por colapso al azar que, sin esa semilla, superan al mejor: "
        f"{len(found)}"
    )
    for item in found:
        print("   ", item)


def section_variants(dev: list[Scenario]) -> None:
    labels: dict[str, set[str]] = defaultdict(set)
    for s in dev:
        labels[s.family].add(s.winner)
    split = sum(len(v) > 1 for v in labels.values())
    print(f"6. Familias con etiqueta distinta entre sus dos variantes: {split} de {len(labels)}")


class Chooser:
    """Clasificador que elige un plan completo entre las etiquetas vistas (XGBoost multiclase)."""

    def __init__(self, features: dict[str, np.ndarray], scen: dict[str, Scenario]) -> None:
        self.features, self.scen = features, scen

    def choose(self, train: list[str], test: list[str]) -> dict[str, str]:
        classes = sorted({self.scen[e].winner for e in train})
        if len(classes) == 1:
            return dict.fromkeys(test, classes[0])
        index = {c: i for i, c in enumerate(classes)}
        params = CLF | {"objective": "multi:softprob", "num_class": len(classes)}
        matrix = xgb.DMatrix(
            np.array([self.features[e] for e in train]),
            label=[index[self.scen[e].winner] for e in train],
        )
        booster = xgb.train(params, matrix, CLF_ROUNDS)
        probs = booster.predict(xgb.DMatrix(np.array([self.features[e] for e in test])))
        return {e: classes[int(probs[i].argmax())] for i, e in enumerate(test)}

    def loss(self, choice: dict[str, str]) -> list[float]:
        return [self.scen[e].mean(c) - self.scen[e].best() for e, c in choice.items()]


def leave_family_out(
    chooser: Chooser, scen: dict[str, Scenario], dev: list[str], use: Callable[[str], bool]
) -> str:
    choice: dict[str, str] = {}
    for family in sorted({scen[e].family for e in dev}):
        choice |= chooser.choose(
            [e for e in dev if scen[e].family != family and use(e)],
            [e for e in dev if scen[e].family == family],
        )
    loss = chooser.loss(choice)
    big = sum(x > BIG_ERROR_S for x in loss)
    return (
        f"pérdida {st.mean(loss):.2f} s, peor {max(loss):.1f}, "
        f"errores de más de {BIG_ERROR_S:.0f} s: {big}"
    )


def features_of(columns: slice) -> dict[str, np.ndarray]:
    dataset = read_json(DATASET / "conjunto.json")
    return {
        r["scenario_id"]: np.array(r["features"][columns], float)
        for r in dataset["rows"]
        if r["assignment"] in {"train", "validation"}
    }


def evaluate_chooser(chooser: Chooser, plan: str, sel: dict[str, Any]) -> list[str]:
    """CV con los grupos oficiales, por familia y validación (13 semillas donde hay dato)."""
    scen = chooser.scen
    fold = read_json(TRAINING / "validacion_cruzada.json")["fold_of_group"]
    train = [e for e in chooser.features if scen[e].partition == "train"]
    val = [e for e in chooser.features if scen[e].partition == "validation"]
    cv: dict[str, str] = {}
    for k in range(FOLDS):
        cv |= chooser.choose(
            [e for e in train if fold[scen[e].family] != k],
            [e for e in train if fold[scen[e].family] == k],
        )
    high_p4 = [
        scen[e].mean(c) - scen[e].best()
        for e, c in cv.items()
        if scen[e].pattern == "P4" and scen[e].level >= HIGH_LEVEL
    ]
    picks = chooser.choose(train, val)
    pairs = []
    for e in val:
        finals = dict(scen[e].finals)
        finals.setdefault(plan, sel["median"][e])
        if picks[e] in finals:
            pairs.append(
                (
                    st.mean(finals[picks[e]].values()),
                    st.mean(finals[plan].values()),
                    st.mean(finals[scen[e].winner].values()),
                )
            )
    search = st.mean(scen[e].mean(picks[e]) for e in val)
    fixed = st.mean(scen[e].mean(plan) for e in val)
    lofo = leave_family_out(chooser, scen, list(chooser.features), lambda e: True)
    return [
        f"CV en entrenamiento: pérdida {st.mean(chooser.loss(cv)):.2f} s "
        f"(P4 con tráfico alto: {st.mean(high_p4):.2f} s)",
        f"dejando afuera cada familia: {lofo}",
        f"validación, 3 semillas: {search:.2f} s (plan fijo {fixed:.2f})",
        f"validación, 13 semillas ({len(pairs)} de {len(val)} con dato): "
        f"{st.mean(p[0] for p in pairs):.2f} s (plan fijo {st.mean(p[1] for p in pairs):.2f}; "
        f"mejor plan de cada escenario {st.mean(p[2] for p in pairs):.2f})",
    ]


def section_chooser(scen: dict[str, Scenario], plan: str, sel: dict[str, Any]) -> None:
    width = read_json(DATASET / "conjunto.json")["vector_inputs"]
    chooser = Chooser(features_of(slice(0, width)), scen)
    fold = read_json(TRAINING / "validacion_cruzada.json")["fold_of_group"]
    train = [e for e in chooser.features if scen[e].partition == "train"]
    fixed = st.mean(scen[e].mean(plan) - scen[e].best() for e in train)
    fixed_dev = [
        s.mean(plan) - s.best()
        for s in scen.values()
        if s.partition != "test" and not s.collapsed(plan)
    ]
    print("7. Clasificador que elige un plan completo, con las 115 entradas por movimiento")
    print(
        f"   referencia, siempre el plan fijo: CV {fixed:.2f} s; por familia "
        f"{st.mean(fixed_dev):.2f} s, peor {max(fixed_dev):.1f}"
    )
    for line in evaluate_chooser(chooser, plan, sel):
        print("  ", line)
    dev = list(chooser.features)
    for name, keep in (("solo V01", "-V01-"), ("solo V02", "-V02-")):
        print(f"   {name}: {leave_family_out(chooser, scen, dev, lambda e, k=keep: k in e)}")
    learning_curve(chooser, scen, train, fold)


def section_summary_chooser(scen: dict[str, Scenario], plan: str, sel: dict[str, Any]) -> None:
    width = read_json(DATASET / "conjunto.json")["vector_inputs"]
    chooser = Chooser(features_of(slice(width, width + SUMMARY_INPUTS)), scen)
    print("8. El mismo clasificador con las 4 entradas resumidas (flujo atendido por tramo)")
    for depth, rounds in STABILITY:
        CLF["max_depth"] = depth
        print(f"   profundidad {depth}, {rounds} árboles:")
        for line in evaluate_chooser_rounds(chooser, plan, sel, rounds):
            print("     ", line)
    CLF["max_depth"] = 2


def evaluate_chooser_rounds(
    chooser: Chooser, plan: str, sel: dict[str, Any], rounds: int
) -> list[str]:
    global CLF_ROUNDS  # noqa: PLW0603  (la prueba de estabilidad cambia la cantidad de árboles)
    saved, CLF_ROUNDS = CLF_ROUNDS, rounds
    try:
        return evaluate_chooser(chooser, plan, sel)
    finally:
        CLF_ROUNDS = saved


def learning_curve(
    chooser: Chooser, scen: dict[str, Scenario], train: list[str], fold: dict[str, int]
) -> None:
    families = sorted({scen[e].family for e in train})
    rng = np.random.default_rng(16)
    for fraction in FRACTIONS:
        results = []
        for _ in range(DRAWS if fraction < 1 else 1):
            keep = set(rng.choice(families, round(fraction * len(families)), replace=False))
            choice: dict[str, str] = {}
            for k in range(FOLDS):
                part = [e for e in train if fold[scen[e].family] != k and scen[e].family in keep]
                choice |= chooser.choose(part, [e for e in train if fold[scen[e].family] == k])
            results.append(st.mean(chooser.loss(choice)))
        print(
            f"   con el {100 * fraction:3.0f} % de las familias: pérdida {st.mean(results):.2f} s "
            f"(de {min(results):.2f} a {max(results):.2f})"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.parse_args()
    scen = load_scenarios(EVIDENCE)
    dev = [s for s in scen.values() if s.partition != "test"]
    val = [s for s in dev if s.partition == "validation"]
    plan = Counter(s.winner for s in dev if s.partition == "train").most_common(1)[0][0]
    sel = selection_delays()
    section_menu(scen)
    section_fixed(dev, plan)
    section_validation(val, plan, sel)
    section_off_menu(val, sel)
    section_random_collapses(scen)
    section_variants(dev)
    section_chooser(scen, plan, sel)
    section_summary_chooser(scen, plan, sel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
