"""Diagnóstico de los colapsos de un protocolo de búsqueda (H2, tráfico alto).

Solo lee: las trazas publicadas (``derivados/referencias/<caso>/*/traza.json``), el ``sumo.log`` de
una muestra de corridas (``ejecuciones/<run_id>/outputs``) y las entradas de una corrida de ejemplo.
No simula nada y no escribe fuera de ``--salida``. Informa:

- **clases por nivel:** cuántas semillas quedaron limpias, con incidente aislado o en colapso, y la
  causa del colapso (teletransportes, choques o vehículos sin terminar);
- **teletransportes por nivel:** motivo que da SUMO (``jam``, ``yield``, ``wrongLane``), si el
  vehículo estaba dentro de un cruce o en una calle, y los sitios más frecuentes;
- **red de la corrida de ejemplo:** tramos que usan las rutas y miden menos que ``--largo-min``, y
  los avisos de SUMO sobre el programa del semáforo (fases sin verde o sin ámbar), con el giro que
  corresponde a cada señal;
- **reglas de etiqueta:** con qué frecuencia dos mitades disjuntas de las semillas de finalistas
  eligen el mismo ganador según la regla (media, mediana, colapsos y luego media), y cuántos
  colapsos tiene el ganador de cada regla.

Uso:
    python scripts/diagnostico_colapsos.py --protocolo CASO001_DEV24_PROVISIONAL \
        "--patron-nivel=-N(\\d{3})-" --salida datos/evidencia/h2-trafico-alto/diagnostico.json
"""

import argparse
import collections
import gzip
import json
import random
import re
import statistics
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from defusedxml import ElementTree

MAX_BYTES = 64 * 1024 * 1024
SEED = 16
SPLITS = 50
HALF = 7
MIN_PLANS = 2
ISOLATED_LIMIT = 1
UNFINISHED_LIMIT = 0.01
TOP = 10
TELEPORT = re.compile(r"Teleporting vehicle '([^']+)'; waited too long \((\w+)\), lane='([^']+)'")
TLS_WARNING = re.compile(
    r"Missing (green|yellow) phase in tlLogic '([^']+)', program '([^']+)'.*?tl-index (\d+)"
)

Json = dict[str, Any]
Seeds = list[tuple[float, bool]]


def _read_json(path: Path) -> Json:
    data: Json = json.loads(path.read_bytes()[:MAX_BYTES])
    return data


def _traces(folder: Path, protocol: str) -> list[Json]:
    out: list[Json] = []
    for path in sorted(folder.glob("*/*/traza.json")):
        trace = _read_json(path)
        if trace.get("identity", {}).get("protocol_id") == protocol:
            out.append(trace)
    return out


def _cause(seed: Json) -> str:
    parts = [
        "teletransportes" if (seed.get("teleports") or 0) > ISOLATED_LIMIT else "",
        "choques" if (seed.get("collisions") or 0) > ISOLATED_LIMIT else "",
        "sin_terminar" if (seed.get("unfinished_share") or 0) > UNFINISHED_LIMIT else "",
    ]
    return "+".join(p for p in parts if p) or "otro"


def _classes(traces: list[Json], level: Callable[[str], int | None]) -> list[Json]:
    count: dict[int, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    causes: dict[int, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for trace in traces:
        lv = level(trace["identity"]["scenario_id"])
        if lv is None:
            continue
        for stage in ("search_scores", "finalist_scores"):
            for score in trace.get(stage, []):
                for seed in score.get("seeds", []):
                    kind = str(seed.get("incident_class"))
                    count[lv][kind] += 1
                    if kind == "collapse":
                        causes[lv][_cause(seed)] += 1
    rows: list[Json] = []
    for lv in sorted(count):
        total = sum(count[lv].values())
        rows.append(
            {
                "nivel": lv,
                "semillas": total,
                "clases": dict(count[lv]),
                "colapso_pct": round(100 * count[lv]["collapse"] / total, 1),
                "causas_del_colapso": dict(causes[lv]),
            }
        )
    return rows


def _teleports(
    traces: list[Json], runs: Path, level: Callable[[str], int | None], sample: int
) -> list[Json]:
    ids: dict[int, list[str]] = collections.defaultdict(list)
    for trace in traces:
        lv = level(trace["identity"]["scenario_id"])
        if lv is None:
            continue
        for stage in ("search_scores", "finalist_scores"):
            for score in trace.get(stage, []):
                for seed in score.get("seeds", []):
                    if (seed.get("teleports") or 0) > 0 and seed.get("run_id"):
                        ids[lv].append(seed["run_id"])
    rng = random.Random(SEED)  # noqa: S311  (muestra reproducible, no criptografía)
    rows: list[Json] = []
    for lv in sorted(ids):
        chosen = rng.sample(ids[lv], min(sample, len(ids[lv])))
        reason: collections.Counter[str] = collections.Counter()
        place: collections.Counter[str] = collections.Counter()
        site: collections.Counter[str] = collections.Counter()
        read = 0
        for run_id in chosen:
            log = runs / run_id / "outputs" / "sumo.log"
            if not log.is_file():
                continue
            read += 1
            text = log.read_bytes()[:MAX_BYTES].decode("utf-8", errors="replace")
            for _vehicle, why, lane in TELEPORT.findall(text):
                reason[why] += 1
                place["dentro_del_cruce" if lane.startswith(":") else "en_una_calle"] += 1
                site[f"{why} {lane.rsplit('_', 1)[0]}"] += 1
        rows.append(
            {
                "nivel": lv,
                "corridas_con_teletransporte": len(ids[lv]),
                "corridas_leidas": read,
                "teletransportes": sum(reason.values()),
                "motivo": dict(reason),
                "lugar": dict(place),
                "sitios_mas_frecuentes": site.most_common(TOP),
            }
        )
    return rows


def _network(run: Path, min_length: float) -> Json:
    inputs = run / "inputs"
    with gzip.open(inputs / "red.net.xml.gz") as handle:
        net = ElementTree.parse(handle).getroot()
    routes_root = ElementTree.parse(inputs / "demanda.rou.xml").getroot()
    names = {e.get("id"): e.get("name") for e in net.iter("edge")}
    routes = {r.get("id"): (r.get("edges") or "").split() for r in routes_root.iter("route")}
    used: collections.Counter[str] = collections.Counter()
    for vehicle in routes_root.iter("vehicle"):
        for edge in routes.get(vehicle.get("route"), []):
            used[edge] += 1
    short: list[Json] = []
    for edge in net.iter("edge"):
        if edge.get("function") == "internal" or not used[edge.get("id") or ""]:
            continue
        lanes = list(edge.iter("lane"))
        length = float(lanes[0].get("length") or 0)
        if length < min_length:
            short.append(
                {
                    "tramo": edge.get("id"),
                    "nombre": edge.get("name"),
                    "largo_m": round(length, 1),
                    "carriles": len(lanes),
                    "vehiculos_que_pasan": used[edge.get("id") or ""],
                }
            )
    links: dict[tuple[str, int], list[str]] = collections.defaultdict(list)
    for conn in net.iter("connection"):
        if conn.get("tl") and conn.get("linkIndex") is not None:
            key = (conn.get("tl") or "", int(conn.get("linkIndex") or 0))
            origin = conn.get("from") or ""
            links[key].append(
                f"{origin} ({names.get(origin)}) -> {conn.get('to')} ({names.get(conn.get('to'))}),"
                f" giro {conn.get('dir')}"
            )
    log = run / "outputs" / "sumo.log"
    warnings: list[Json] = []
    seen: set[tuple[str, str, int]] = set()
    if log.is_file():
        text = log.read_bytes()[:MAX_BYTES].decode("utf-8", errors="replace")
        for missing, tl, _program, index in TLS_WARNING.findall(text):
            key = (missing, tl, int(index))
            if key in seen:
                continue
            seen.add(key)
            warnings.append(
                {"falta": missing, "senal": int(index), "giros": links.get((tl, int(index)), [])}
            )
    return {"corrida": run.name, "tramos_cortos": short, "avisos_del_semaforo": warnings}


def _plans(trace: Json) -> dict[str, Seeds]:
    out: dict[str, Seeds] = {}
    for score in trace.get("finalist_scores", []):
        seeds = sorted(score.get("seeds", []), key=lambda s: s["seed"])
        if seeds and all(s.get("mean_delay_s") is not None for s in seeds):
            out[score["candidate_id"]] = [
                (s["mean_delay_s"], s.get("incident_class") == "collapse") for s in seeds
            ]
    return out


RULES: dict[str, Callable[[Seeds], tuple[float, ...]]] = {
    "media (actual)": lambda s: (statistics.fmean(d for d, _ in s),),
    "mediana": lambda s: (statistics.median(d for d, _ in s),),
    "colapsos y luego media": lambda s: (sum(c for _, c in s), statistics.fmean(d for d, _ in s)),
}


def _rules(traces: list[Json], level: Callable[[str], int | None], threshold: int) -> list[Json]:
    rng = random.Random(SEED)  # noqa: S311  (remuestreo reproducible, no criptografía)
    agree: collections.Counter[tuple[str, str]] = collections.Counter()
    tries: collections.Counter[tuple[str, str]] = collections.Counter()
    collapses: dict[tuple[str, str], list[int]] = collections.defaultdict(list)
    for trace in traces:
        lv = level(trace["identity"]["scenario_id"])
        plans = _plans(trace)
        if lv is None or len(plans) < MIN_PLANS:
            continue
        band = f"menor que {threshold}" if lv < threshold else f"{threshold} o más"
        n = min(len(s) for s in plans.values())
        for name, rule in RULES.items():
            winner = min(plans, key=lambda p, r=rule: r(plans[p]))
            collapses[(band, name)].append(sum(c for _, c in plans[winner]))
        for _ in range(SPLITS):
            index = list(range(n))
            rng.shuffle(index)
            first, second = index[:HALF], index[HALF:]
            for name, rule in RULES.items():
                a = min(plans, key=lambda p, r=rule: r([plans[p][i] for i in first]))
                b = min(plans, key=lambda p, r=rule: r([plans[p][i] for i in second]))
                agree[(band, name)] += a == b
                tries[(band, name)] += 1
    return [
        {
            "tramo_de_demanda": band,
            "regla": name,
            "mismo_ganador_en_dos_mitades_pct": round(
                100 * agree[(band, name)] / tries[(band, name)], 1
            ),
            "colapsos_medios_del_ganador_de_13": round(
                statistics.fmean(collapses[(band, name)]), 2
            ),
        }
        for (band, name) in sorted(tries)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--referencias", default="datos/derivados/referencias")
    parser.add_argument("--ejecuciones", default="datos/ejecuciones")
    parser.add_argument("--protocolo", required=True)
    parser.add_argument("--patron-nivel", required=True, help="expresión con un grupo: el nivel")
    parser.add_argument("--umbral", type=int, default=75, help="nivel desde el que es tráfico alto")
    parser.add_argument("--muestra", type=int, default=100, help="corridas leídas por nivel")
    parser.add_argument("--largo-min", type=float, default=7.5, help="tramo corto, en metros")
    parser.add_argument("--corrida-ejemplo", default=None, help="run_id para revisar la red")
    parser.add_argument("--salida", required=True)
    args = parser.parse_args()
    out = Path(args.salida)
    if out.exists():
        print(f"ya existe {out}: elija otro nombre", file=sys.stderr)
        return 2
    pattern = re.compile(args.patron_nivel)

    def level(name: str) -> int | None:
        match = pattern.search(name)
        return int(match.group(1)) if match else None

    traces = _traces(Path(args.referencias), args.protocolo)
    if not traces:
        print(f"no hay trazas del protocolo {args.protocolo}", file=sys.stderr)
        return 1
    example = args.corrida_ejemplo or traces[0]["finalist_scores"][0]["seeds"][0]["run_id"]
    result: Json = {
        "schema_version": "1.0.0",
        "protocolo": args.protocolo,
        "semilla": SEED,
        "clases_por_nivel": _classes(traces, level),
        "teletransportes_por_nivel": _teleports(
            traces, Path(args.ejecuciones), level, args.muestra
        ),
        "red": _network(Path(args.ejecuciones) / example, args.largo_min),
        "reglas_de_etiqueta": _rules(traces, level, args.umbral),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"red": result["red"], "reglas": result["reglas_de_etiqueta"]},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
