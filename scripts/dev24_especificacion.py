"""Especificación del conjunto principal **provisional** de DEV24 (F0, decisiones D1 a D3).

Es el procedimiento de DEV16 (``dev16_especificacion.py``) a mayor escala:

- los mismos 4 patrones de reparto (P1 como ESC-SINT-001; P2 punta de la mañana; P3 punta de la
  tarde; P4 Los Frutales reforzado);
- **14 niveles**, del 35 % al 100 % de la demanda total de ESC-SINT-001, de 5 en 5. Se baja hasta
  el 35 % porque el ensayo de calibración sin saturar mostró que las horas medias existen y son
  las que mejor se miden;
- **2 variantes por familia**: dos demandas sorteadas dentro de ±5 % del mismo centro. Van juntas
  a la misma parte de la partición, así que no hay fuga entre parecidos.

56 familias y 112 escenarios. Todo sale de ESC-SINT-001 y de ``case.json``; nada del caso se
escribe a mano. Los valores de los autos son los iniciales (sin calibrar): por eso el conjunto
es provisional y se rehace con la calibración real.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev24_especificacion.py ^
        --salida docs\\dev24\\especificacion-principal-provisional.json
"""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dev16_especificacion as dev16  # noqa: E402

LEVELS = list(range(35, 101, 5))
VARIANTS = 2
SPEC_ID = "DEV24-PRINCIPAL-PROVISIONAL"


def build(case: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    demand: dict[str, Any] = {row["movement_id"]: row for row in reference["request"]["demand"]}
    role_of: dict[str, str] = dev16.roles(case, demand)  # pyright: ignore[reportUnknownMemberType]
    total = sum(Decimal(str(row["flow_vph"])) for row in demand.values())
    families: list[dict[str, Any]] = []
    for pattern, factors in dev16.PATTERNS.items():
        shaped = {
            m["id"]: Decimal(str(demand[m["id"]]["flow_vph"]))
            * (factors[role_of[m["approach_id"]]] if demand[m["id"]]["flow_vph"] else Decimal(0))
            for m in case["movements"]
        }
        shaped_total = sum(shaped.values())
        for level in LEVELS:
            scale = total * Decimal(level) / Decimal(100) / shaped_total
            rows: list[dict[str, Any]] = []
            for movement in case["movements"]:
                center = shaped[movement["id"]] * scale
                rows.append(
                    {
                        "movement_id": movement["id"],
                        "flow_vph": {
                            "min": dev16.tenth(center * (1 - dev16.HALF_WIDTH)),
                            "max": dev16.tenth(center * (1 + dev16.HALF_WIDTH)),
                        },
                        "composition": demand[movement["id"]]["composition"],
                    }
                )
            families.append(
                {
                    "family_id": f"{pattern}-N{level:03d}",
                    "variants": VARIANTS,
                    "seeds": 1,
                    "demand": rows,
                }
            )
    request: dict[str, Any] = reference["request"]
    return {
        "schema_version": "1.0.0",
        "spec_id": SPEC_ID,
        "case_id": case["case_id"],
        "case_version": case["case_version"],
        "origin": "synthetic",
        "source_ids": ["SUPUESTO-PO-2026-10-31", "DEV24-F0-D2"],
        "observation_start": request["observation_start"],
        "observation_end": request["observation_end"],
        "warmup_s": reference["warmup_s"],
        "measure_s": reference["measure_s"],
        "drain_max_s": reference["drain_max_s"],
        "families": families,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--salida", type=Path, required=True, help="archivo JSON nuevo")
    arguments = parser.parse_args()
    if arguments.salida.exists():
        raise SystemExit(f"{arguments.salida} ya existe: no se sobrescribe")
    case: dict[str, Any] = json.loads(dev16.CASE.read_text(encoding="utf-8"))
    reference: dict[str, Any] = json.loads(dev16.REFERENCE.read_text(encoding="utf-8"))
    spec = build(case, reference)
    arguments.salida.parent.mkdir(parents=True, exist_ok=True)
    arguments.salida.write_bytes(
        (json.dumps(spec, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    count = len(spec["families"])
    print(f"{count} familias y {count * VARIANTS} escenarios en {arguments.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
