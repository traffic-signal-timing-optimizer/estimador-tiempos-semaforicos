"""DEV26: indicadores I10 a I15 de la tesis (TB2, Tabla 3) a partir de una comparación publicada.

Solo lee archivos; no simula, no escribe y no toca la base. Calcula cada indicador con la fórmula de
la tesis y la misma agregación del informe de la comparación: primero las semillas de cada
escenario, luego los escenarios de cada familia y al final las familias, todas con el mismo peso.

- I10: planes del modelo que cumplen las restricciones tal como salieron, según sus respuestas.
- I11: (demora con el plan vigente - demora con el modelo) / demora con el plan vigente x 100.
- I12: (demora con el modelo - demora con la búsqueda) / demora con la búsqueda x 100.
- I13: error absoluto medio del ciclo y de cada verde frente a la búsqueda (de la comparación).
- I14: tiempo medio de la búsqueda por escenario / tiempo medio de estimación y verificación.
- I15: variación porcentual de la cola y de las detenciones frente al plan vigente y a Webster.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev26_indicadores.py
    .venv\\Scripts\\python.exe scripts\\dev26_indicadores.py --comparison <carpeta publicada>
"""

import argparse
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
DEFAULT = DATA / "derivados" / "comparaciones" / "caso-001" / "20261201T175341Z_9ad046a1"

MODEL = "model"
CURRENT = "current_plan"
SEARCH = "search"
WEBSTER = "webster"
METRICS = ("delay", "queue", "stops")
TARGETS = {
    "I10": "≥ 95 %",
    "I11": "≥ 10 %",
    "I12": "≤ 5 %",
    "I13": "≤ 5 s",
    "I14": "≥ 100 veces",
    "I15": "no mayor que el plan vigente ni que Webster",
}


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _values(comparison: dict[str, Any]) -> dict[tuple[str, str, str, int], float]:
    """Valor total de cada métrica por (alternativa, métrica, escenario, semilla)."""
    runs = {(r["scenario_id"], r["seed"], r["plan_key"]): r for r in comparison["runs"]}
    out: dict[tuple[str, str, str, int], float] = {}
    for row in comparison["rows"]:
        if not row["applicable"]:
            continue
        run = runs.get((row["scenario_id"], row["seed"], row["plan_key"]))
        if run is None or run["run_status"] != "succeeded":
            continue
        for metric in METRICS:
            total = run["measures"][metric]["total"]
            if total["status"] == "complete" and total["value"] is not None:
                key = (row["alternative"], metric, row["scenario_id"], row["seed"])
                out[key] = float(total["value"])
    return out


def _family_means(
    values: dict[tuple[str, str, str, int], float],
    families: dict[str, str],
    alternative: str,
    metric: str,
    keep: set[tuple[str, int]],
) -> dict[str, float]:
    """Media por familia: semillas -> escenario -> familia, solo en los pares de ``keep``."""
    by_scenario: dict[str, list[float]] = defaultdict(list)
    for scenario, seed in keep:
        by_scenario[scenario].append(values[(alternative, metric, scenario, seed)])
    by_family: dict[str, list[float]] = defaultdict(list)
    for scenario, seeds in by_scenario.items():
        by_family[families[scenario]].append(st.fmean(seeds))
    return {family: st.fmean(means) for family, means in sorted(by_family.items())}


def _paired(
    values: dict[tuple[str, str, str, int], float], a: str, b: str, metric: str
) -> set[tuple[str, int]]:
    """(escenario, semilla) con valor en las dos alternativas."""
    left = {(s, seed) for (alt, m, s, seed) in values if alt == a and m == metric}
    right = {(s, seed) for (alt, m, s, seed) in values if alt == b and m == metric}
    return left & right


def _percent(
    values: dict[tuple[str, str, str, int], float],
    families: dict[str, str],
    a: str,
    b: str,
    metric: str,
) -> dict[str, Any] | None:
    """(A - B) / B x 100 con las medias por familia, en conjunto y familia por familia."""
    keep = _paired(values, a, b, metric)
    if not keep:
        return None
    mean_a = _family_means(values, families, a, metric, keep)
    mean_b = _family_means(values, families, b, metric, keep)
    total_a, total_b = st.fmean(mean_a.values()), st.fmean(mean_b.values())
    per_family = {f: (mean_a[f] - mean_b[f]) / mean_b[f] * 100 for f in mean_a if mean_b[f]}
    return {
        "pairs": len(keep),
        "families": len(mean_a),
        "mean_a": total_a,
        "mean_b": total_b,
        "percent": (total_a - total_b) / total_b * 100,
        "per_family": per_family,
    }


def _coverage(workspace: Path, comparison_folder: Path) -> dict[str, int]:
    """Estado de cada respuesta del modelo (I10), leído de sus consultas publicadas."""
    runs = _load(comparison_folder / "corridas.json")
    counts: dict[str, int] = defaultdict(int)
    for request_id, folder in sorted(runs["queries"].items()):
        if not request_id.endswith(f"-{MODEL}"):
            continue
        answer = _load(workspace / folder / "respuesta.json")
        counts[answer["status"]] += 1
    return dict(counts)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition(chr(10))[0])
    parser.add_argument("--comparison", type=Path, default=DEFAULT, help="carpeta publicada")
    folder = parser.parse_args().comparison.resolve()
    comparison = _load(folder / "comparacion.json")
    costs = _load(folder / "costos.json")
    families = {s["scenario_id"]: s["family_id"] for s in comparison["scenarios"]}
    values = _values(comparison)

    print(
        f"Comparación: {comparison['experiment_id']} ({comparison['kind']}), "
        f"origen {comparison['evidence_origin']}"
    )
    print(
        f"Escenarios {len(families)}, familias {len(set(families.values()))}, "
        f"semillas {len(comparison['seeds'])}"
    )

    # I10
    status = _coverage(DATA, folder)
    produced = sum(status.values())
    accepted = status.get("accepted", 0)
    print(
        f"\nI10 ({TARGETS['I10']}): {accepted} de {produced} planes del modelo cumplen todas las "
        f"restricciones tal como salieron = {accepted / produced * 100:.1f} %  {status}"
    )

    # I11 e I12
    i11 = _percent(values, families, MODEL, CURRENT, "delay")
    i12 = _percent(values, families, MODEL, SEARCH, "delay")
    if i11 is None or i12 is None:
        print("Sin pares de demora con el plan vigente o con la búsqueda")
        return 1
    reduction = -i11["percent"]
    print(
        f"\nI11 ({TARGETS['I11']}): plan vigente {i11['mean_b']:.2f} s/veh, modelo "
        f"{i11['mean_a']:.2f} s/veh -> reducción {reduction:.1f} %  "
        f"({i11['pairs']} pares, {i11['families']} familias)"
    )
    for family, value in i11["per_family"].items():
        print(f"    {family}: reducción {-value:.1f} %")
    print(
        f"\nI12 ({TARGETS['I12']}): búsqueda {i12['mean_b']:.2f} s/veh, modelo "
        f"{i12['mean_a']:.2f} s/veh -> el modelo demora {i12['percent']:.1f} % más"
    )
    for family, value in i12["per_family"].items():
        print(f"    {family}: {value:+.1f} %")

    # I13
    error = comparison["plan_error"][MODEL]["after"]
    greens = ", ".join(f"{k} {v:.1f}" for k, v in error["green_mae_s"].items())
    print(
        f"\nI13 ({TARGETS['I13']}): {error['evaluated']} escenarios; ciclo "
        f"{error['cycle_mae_s']:.1f} s; verdes: {greens}"
    )

    # I14
    search = next(c for c in costs["initial"] if c["alternative"] == SEARCH)
    search_s = search["wall_s"]
    model_walls = [
        q["wall_s"]
        for q in costs["queries"]
        if q["alternative"] == MODEL and q["wall_s"] is not None
    ]
    model_s = st.fmean(model_walls)
    per_scenario = search_s / len(families)
    print(
        f"\nI14 ({TARGETS['I14']}): búsqueda {search_s:.1f} s en {len(families)} escenarios "
        f"({'estimado' if search['estimated'] else 'medido'}; {search['simulations']} "
        f"simulaciones x {costs['mean_simulation_s']:.2f} s) = {per_scenario:.0f} s "
        "por escenario"
    )
    print(
        f"    modelo: estimación y verificación {model_s:.3f} s por escenario "
        f"(media de {len(model_walls)} consultas; mín {min(model_walls):.3f}, "
        f"máx {max(model_walls):.3f})"
    )
    print(f"    razón: {per_scenario / model_s:,.0f} veces")
    print(f"    con el máximo de las consultas: {per_scenario / max(model_walls):,.0f} veces")

    # I15
    print(f"\nI15 ({TARGETS['I15']}):")
    for reference in (CURRENT, WEBSTER):
        for metric in ("queue", "stops"):
            result = _percent(values, families, MODEL, reference, metric)
            if result is None:
                print(f"    {metric} frente a {reference}: sin pares (no aplica)")
                continue
            worse = sum(1 for v in result["per_family"].values() if v > 0)
            print(
                f"    {metric} frente a {reference}: {result['mean_b']:.3f} -> "
                f"{result['mean_a']:.3f} = {result['percent']:+.1f} %  "
                f"(familias peores: {worse} de {result['families']})"
            )
    if not math.isfinite(reduction):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
