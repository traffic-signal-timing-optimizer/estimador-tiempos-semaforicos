"""Cuánto ruido tiene la etiqueta de las búsquedas de un protocolo (hallazgo H1 de DEV25).

Solo lee las trazas publicadas (``derivados/referencias/<caso>/*/traza.json``); no simula nada y
no escribe fuera de ``--salida``. Mide, con las demoras por semilla que ya guarda cada traza:

- **finalistas:** cuánto varía la demora de un plan entre semillas, cuánto le saca el ganador al
  segundo y con qué frecuencia cambia el ganador si se sortean de nuevo las semillas (remuestreo
  pareado, porque todos los finalistas usan las mismas semillas);
- **búsqueda:** cuántos planes quedan a menos de ``epsilon`` del mejor con las semillas de búsqueda
  y si el primero de la búsqueda termina ganando;
- **familias:** cuánto difiere la etiqueta entre dos variantes de la misma familia (casi la misma
  demanda), comparado con la diferencia entre familias vecinas;
- **proyección:** cuántas semillas harían falta para que el error de la diferencia entre dos
  finalistas baje de 1 y de 2 s;
- **por nivel de demanda** (``--patron-nivel``): lo mismo, separado por el nivel que trae el nombre
  de la familia, porque una mediana de todo junto esconde regímenes distintos;
- **frente a una selección** (``--seleccion``): la demora de la etiqueta y la de cada plan simulado
  en la selección, semilla por semilla (mismas semillas), con el error de la diferencia pareada.

Uso:
    python scripts/ruido_etiquetas.py --protocolo CASO001_DEV24_PROVISIONAL \
        --salida datos/evidencia/h1-ruido/ruido.json \
        [--patron-nivel "-N(\\d{3})-"] [--seleccion .../seleccion.json]
"""

import argparse
import itertools
import json
import math
import random
import re
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_TRACE_BYTES = 64 * 1024 * 1024
BOOTSTRAP = 2000
SEED = 16
TARGETS_S = (1.0, 2.0)
PAIR = 2
NAME_PARTS = 3
STABLE = 0.8

Json = dict[str, Any]


@dataclass(frozen=True)
class Plan:
    candidate_id: str
    ticks: dict[str, int]
    delays: list[float]
    collapses: list[bool]
    queue: float | None
    eligible: bool
    score: float | None


def _read(path: Path) -> Json:
    data: Json = json.loads(path.read_bytes()[:MAX_TRACE_BYTES])
    return data


def _plans(trace: Json, stage: str) -> list[Plan]:
    ticks = {c["candidate_id"]: c.get("ticks", {}) for c in trace["candidates"]["candidates"]}
    out: list[Plan] = []
    for score in trace.get(stage, []):
        seeds = score.get("seeds", [])
        delays = [s["mean_delay_s"] for s in seeds if s.get("mean_delay_s") is not None]
        if len(delays) != len(seeds):
            continue  # una semilla sin demora: la regla no la cuenta, aquí tampoco
        out.append(
            Plan(
                candidate_id=score["candidate_id"],
                ticks=ticks.get(score["candidate_id"], {}),
                delays=delays,
                collapses=[s.get("incident_class") == "collapse" for s in seeds],
                queue=score.get("mean_queue_veh"),
                eligible=bool(score.get("eligible")),
                score=score.get("score_s"),
            )
        )
    return out


def _sd(values: list[float]) -> float | None:
    return statistics.stdev(values) if len(values) > 1 else None


def _winner(plans: list[Plan], index: list[int], max_collapses: int, epsilon: float) -> str | None:
    """El ganador con las semillas ``index``: elegible, menor demora y, en empate, menor cola."""
    scored: list[tuple[float, float, str]] = []
    for plan in plans:
        if sum(plan.collapses[i] for i in index) > max_collapses:
            continue
        mean = statistics.fmean(plan.delays[i] for i in index)
        scored.append((mean, plan.queue if plan.queue is not None else math.inf, plan.candidate_id))
    if not scored:
        return None
    best = min(s[0] for s in scored)
    tied = [s for s in scored if s[0] <= best + epsilon]
    return min(tied, key=lambda s: (s[1], s[0]))[2]


def _finalists(trace: Json, rng: random.Random, max_collapses: int, epsilon: float) -> Json:
    plans = _plans(trace, "finalist_scores")
    ranking = trace["selection"].get("finalist_ranking") or []
    eligible = [p for p in plans if p.eligible]
    eligible.sort(key=lambda p: ranking.index(p.candidate_id) if p.candidate_id in ranking else 99)
    result: Json = {
        "finalistas": len(plans),
        "elegibles": len(eligible),
        "sd_semilla_s": [_sd(p.delays) for p in plans],
    }
    if len(eligible) >= PAIR:
        first, second = eligible[0], eligible[1]
        diffs = [b - a for a, b in zip(first.delays, second.delays, strict=True)]
        sd_diff = _sd(diffs)
        n = len(diffs)
        result["ventaja_s"] = statistics.fmean(diffs)
        result["sd_diferencia_pareada_s"] = sd_diff
        result["error_diferencia_s"] = None if sd_diff is None else sd_diff / math.sqrt(n)
        result["semillas_para"] = {
            f"{t:g}s": None if sd_diff is None else math.ceil((sd_diff / t) ** 2) for t in TARGETS_S
        }
    if eligible:
        n = len(plans[0].delays)
        actual = eligible[0].candidate_id
        same = 0
        for _ in range(BOOTSTRAP):
            index = [rng.randrange(n) for _ in range(n)]
            same += _winner(plans, index, max_collapses, epsilon) == actual
        result["ganador_se_mantiene"] = same / BOOTSTRAP
    return result


def _search(trace: Json, epsilon: float) -> Json:
    plans = [p for p in _plans(trace, "search_scores") if p.eligible and p.score is not None]
    if not plans:
        return {"elegibles": 0}
    best = min(p.score for p in plans if p.score is not None)
    near = [p for p in plans if p.score is not None and p.score <= best + epsilon]
    ranking = trace["selection"].get("search_ranking") or []
    final = trace["selection"].get("finalist_ranking") or []
    ordered = sorted(plans, key=lambda p: p.score if p.score is not None else math.inf)
    error = None
    if len(ordered) >= PAIR:
        diffs = [b - a for a, b in zip(ordered[0].delays, ordered[1].delays, strict=True)]
        sd = _sd(diffs)
        error = None if sd is None else sd / math.sqrt(len(diffs))
    return {
        "elegibles": len(plans),
        "a_menos_de_epsilon": len(near),
        "error_diferencia_s": error,
        "primero_busqueda_gana": bool(ranking and final and ranking[0] == final[0]),
    }


def _label(folder: Path) -> Json | None:
    path = folder / "label.json"
    if not path.is_file():
        return None
    return _read(path)


def _family_spread(labels: dict[str, Json]) -> Json:
    """Diferencia de verdes entre variantes de una familia frente a familias vecinas."""
    by_family: dict[str, dict[str, dict[str, float]]] = {}
    for name, label in labels.items():
        plan: Json = label.get("plan") or {}
        durations: dict[str, float] = plan.get("slot_durations_s") or {}
        parts = name.split("-")
        if len(parts) < NAME_PARTS:
            continue
        family = "-".join(parts[:2])
        by_family.setdefault(family, {})[parts[2]] = durations

    def distance(a: dict[str, float], b: dict[str, float]) -> float:
        keys = sorted(set(a) & set(b))
        return statistics.fmean(abs(a[k] - b[k]) for k in keys) if keys else math.nan

    within = [
        distance(v[0], v[1])
        for v in ([d for _, d in sorted(f.items())] for f in by_family.values())
        if len(v) == PAIR
    ]
    ordered = sorted(by_family)
    between: list[float] = []
    for a, b in itertools.pairwise(ordered):
        if a.split("-")[0] != b.split("-")[0]:
            continue  # vecinas = mismo patrón, nivel siguiente
        for da in by_family[a].values():
            for db in by_family[b].values():
                between.append(distance(da, db))
    return {
        "familias_con_dos_variantes": len(within),
        "diferencia_media_dentro_s": statistics.fmean(within) if within else None,
        "diferencia_media_vecinas_s": statistics.fmean(between) if between else None,
    }


def _summary(rows: list[Json]) -> Json:
    def values(key: str, part: str = "finalistas") -> list[float]:
        return [r[part][key] for r in rows if r[part].get(key) is not None]

    keep = values("ganador_se_mantiene")
    err = values("error_diferencia_s")
    gap = values("ventaja_s")
    need = {
        t: [
            r["finalistas"]["semillas_para"][t]
            for r in rows
            if r["finalistas"].get("semillas_para")
        ]
        for t in (f"{t:g}s" for t in TARGETS_S)
    }
    sds = [s for r in rows for s in r["finalistas"]["sd_semilla_s"] if s is not None]
    near = values("a_menos_de_epsilon", "busqueda")
    search_err = values("error_diferencia_s", "busqueda")
    first = [r["busqueda"]["primero_busqueda_gana"] for r in rows if r["busqueda"].get("elegibles")]
    return {
        "escenarios": len(rows),
        "sd_semilla_mediana_s": statistics.median(sds) if sds else None,
        "ventaja_ganador_mediana_s": statistics.median(gap) if gap else None,
        "error_diferencia_mediano_s": statistics.median(err) if err else None,
        "ventaja_menor_que_2_errores": sum(
            1
            for r in rows
            if r["finalistas"].get("ventaja_s") is not None
            and r["finalistas"].get("error_diferencia_s") is not None
            and r["finalistas"]["ventaja_s"] < 2 * r["finalistas"]["error_diferencia_s"]
        ),
        "con_dos_finalistas_elegibles": len(gap),
        "error_diferencia_busqueda_mediano_s": statistics.median(search_err)
        if search_err
        else None,
        "ganador_se_mantiene_mediana": statistics.median(keep) if keep else None,
        "ganador_se_mantiene_menos_de_80": sum(1 for k in keep if k < STABLE),
        "semillas_para_mediana": {
            t: statistics.median([v for v in vs if v is not None]) if vs else None
            for t, vs in need.items()
        },
        "planes_a_menos_de_epsilon_mediana": statistics.median(near) if near else None,
        "primero_busqueda_gana": sum(first),
        "con_busqueda": len(first),
    }


def _level(name: str, pattern: re.Pattern[str] | None) -> int | None:
    if pattern is None:
        return None
    match = pattern.search(name)
    return int(match.group(1)) if match else None


def _by_level(rows: list[Json]) -> list[Json]:
    """Resumen por nivel de demanda: la variación entre semillas no es la misma en todos."""
    levels = sorted({r["nivel"] for r in rows if r.get("nivel") is not None})
    out: list[Json] = []
    for level in levels:
        mine = [r for r in rows if r.get("nivel") == level]
        summary = _summary(mine)
        summary["sin_referencia"] = sum(1 for r in mine if r["estado"] != "reference")
        out.append({"nivel": level, **summary})
    return out


def _versus_selection(path: Path, traces: dict[str, Json]) -> list[Json]:
    """Etiqueta frente a cada plan de la selección, semilla por semilla."""
    selection = _read(path)
    seeds: dict[tuple[str, str], dict[int, float]] = {}
    collapses: dict[tuple[str, str], int] = {}
    for record in selection["seed_records"]:
        key = (record["scenario_id"], record["plan_key"])
        if record.get("counted") and record.get("mean_delay_s") is not None:
            seeds.setdefault(key, {})[record["seed"]] = record["mean_delay_s"]
        collapses[key] = collapses.get(key, 0) + (record.get("incident_class") == "collapse")
    out: list[Json] = []
    for name, plan_keys in selection["plan_keys"].items():
        for scenario, plan_key in plan_keys.items():
            trace = traces.get(scenario)
            ranking = (trace or {}).get("selection", {}).get("finalist_ranking") or []
            if trace is None or not ranking:
                continue
            winner = next(s for s in trace["finalist_scores"] if s["candidate_id"] == ranking[0])
            label = {s["seed"]: s["mean_delay_s"] for s in winner["seeds"]}
            plan = seeds.get((scenario, plan_key), {})
            common = sorted(set(label) & set(plan))
            diffs = [plan[k] - label[k] for k in common]
            sd = _sd(diffs)
            out.append(
                {
                    "escenario": scenario,
                    "plan": name,
                    "semillas": len(common),
                    "etiqueta_s": statistics.fmean(label[k] for k in common) if common else None,
                    "plan_s": statistics.fmean(plan[k] for k in common) if common else None,
                    "plan_menos_etiqueta_s": statistics.fmean(diffs) if diffs else None,
                    "error_s": None if sd is None else sd / math.sqrt(len(diffs)),
                    "colapsos_plan": collapses.get((scenario, plan_key), 0),
                    "colapsos_etiqueta": sum(
                        s.get("incident_class") == "collapse" for s in winner["seeds"]
                    ),
                }
            )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--referencias", default="datos/derivados/referencias")
    parser.add_argument("--protocolo", required=True)
    parser.add_argument("--salida", required=True)
    parser.add_argument("--max-colapsos", type=int, default=3)
    parser.add_argument(
        "--patron-nivel",
        default=None,
        help="expresión con un grupo que extrae el nivel de demanda del nombre del escenario",
    )
    parser.add_argument("--seleccion", default=None, help="seleccion.json de una selección")
    args = parser.parse_args()
    pattern = re.compile(args.patron_nivel) if args.patron_nivel else None
    out = Path(args.salida)
    if out.exists():
        print(f"ya existe {out}: elija otro nombre", file=sys.stderr)
        return 2
    rng = random.Random(SEED)  # noqa: S311  (remuestreo reproducible, no criptografía)
    rows: list[Json] = []
    labels: dict[str, Json] = {}
    traces: dict[str, Json] = {}
    for trace_path in sorted(Path(args.referencias).glob("*/*/traza.json")):
        trace = _read(trace_path)
        identity = trace.get("identity", {})
        if identity.get("protocol_id") != args.protocolo:
            continue
        epsilon = float(identity.get("tie_epsilon_s", 2.0))
        name = identity.get("scenario_id", trace_path.parent.name)
        traces[name] = trace
        label = _label(trace_path.parent)
        if label is not None and label.get("status") == "reference":
            labels[name] = label
        rows.append(
            {
                "escenario": name,
                "nivel": _level(name, pattern),
                "carpeta": trace_path.parent.as_posix(),
                "estado": None if label is None else label.get("status"),
                "finalistas": _finalists(trace, rng, args.max_colapsos, epsilon),
                "busqueda": _search(trace, epsilon),
            }
        )
    if not rows:
        print(f"no hay trazas del protocolo {args.protocolo}", file=sys.stderr)
        return 1
    result: Json = {
        "schema_version": "1.1.0",
        "protocolo": args.protocolo,
        "remuestreos": BOOTSTRAP,
        "semilla": SEED,
        "resumen": _summary(rows),
        "familias": _family_spread(labels),
        "por_nivel": _by_level(rows) if pattern else None,
        "frente_a_seleccion": None,
        "escenarios": rows,
    }
    if args.seleccion:
        result["seleccion"] = Path(args.seleccion).as_posix()
        result["frente_a_seleccion"] = _versus_selection(Path(args.seleccion), traces)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"resumen": result["resumen"], "familias": result["familias"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
