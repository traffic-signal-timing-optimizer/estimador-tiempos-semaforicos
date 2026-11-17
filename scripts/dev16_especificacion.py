"""Especificación del conjunto de desarrollo de DEV16 (F1; decisiones D1 a D3 de F0).

40 familias de un escenario cada una: 4 patrones de reparto por 10 niveles de demanda. Todo sale
de ESC-SINT-001 y de ``case.json``; nada se escribe a mano:

- **Patrones** (multiplicadores por aproximación, antes de ajustar el total):
  P1, como ESC-SINT-001; P2, Javier Prado de este a oeste x1,25 y de oeste a este x0,80 (punta de
  la mañana); P3, al revés (punta de la tarde); P4, las dos entradas de Los Frutales x1,60.
- **Niveles:** del 55 % al 100 % de la demanda total de ESC-SINT-001, de 5 en 5. Después de
  aplicar el patrón, todos los flujos se escalan para que el total sea ese porcentaje.
- **Rango:** cada movimiento va de -5 % a +5 % de su valor central (DEV11 sortea dentro).
- **Composición:** la de cada movimiento en ESC-SINT-001 (DEC07 sin aforos).

Las aproximaciones se reconocen por su arista de entrada en ``case.json``, y su rol por los
tramos que les dan verde (t3: Javier Prado de oeste a este; solo t1: de este a oeste; t5: Los
Frutales). Si el caso cambiara de forma, el script falla en vez de adivinar.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev16_especificacion.py ^
        --salida docs\\dev16\\especificacion-desarrollo.json
"""

import argparse
import json
import sys
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "datos" / "casos" / "caso-001" / "case.json"
REFERENCE = ROOT / "datos" / "escenarios" / "caso-001" / "ESC-SINT-001.json"
LEVELS = [55, 60, 65, 70, 75, 80, 85, 90, 95, 100]
HALF_WIDTH = Decimal("0.05")
# Rol de una aproximación según los tramos que dan verde a sus enlaces, en este orden: si alguno
# tiene verde en t3 es Javier Prado de oeste a este (su verde sigue en t3); si no, verde en t1 es
# Javier Prado de este a oeste; verde en t5 es Los Frutales.
SLOT_ROLE = (("t3", "jp_oeste_este"), ("t1", "jp_este_oeste"), ("t5", "frutales"))
ONE, MORE, LESS, FRUTALES = Decimal(1), Decimal("1.25"), Decimal("0.80"), Decimal("1.60")
PATTERNS: dict[str, dict[str, Decimal]] = {
    "P1": {"jp_este_oeste": ONE, "jp_oeste_este": ONE, "frutales": ONE},
    "P2": {"jp_este_oeste": MORE, "jp_oeste_este": LESS, "frutales": ONE},
    "P3": {"jp_este_oeste": LESS, "jp_oeste_este": MORE, "frutales": ONE},
    "P4": {"jp_este_oeste": ONE, "jp_oeste_este": ONE, "frutales": FRUTALES},
}


def green_slots(case: dict, link: int) -> set[str]:
    """Los tramos del ciclo en que el enlace tiene luz verde."""
    return {str(slot["id"]) for slot in case["slots"] if slot["states"][0]["state"][link] in "Gg"}


def roles(case: dict, demand: dict) -> dict[str, str]:
    """Rol de cada aproximación según los tramos que dan verde a sus enlaces.

    Un movimiento sin flujo en ESC-SINT-001 (y que ningún tramo atiende) sigue en cero.
    """
    found: dict[str, str] = {}
    for movement in case["movements"]:
        if demand[movement["id"]]["flow_vph"] == 0:
            continue
        slots: set[str] = set()
        for link in movement["link_indices"]:
            slots |= green_slots(case, link)
        role = next((name for slot, name in SLOT_ROLE if slot in slots), None)
        if role is None:
            raise SystemExit(f"{movement['id']}: sin tramo verde conocido ({sorted(slots)})")
        previous = found.setdefault(movement["approach_id"], role)
        if previous != role:
            raise SystemExit(f"{movement['approach_id']}: dos roles ({previous} y {role})")
    return found


def tenth(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_EVEN))


def build(case: dict, reference: dict) -> dict:
    demand = {row["movement_id"]: row for row in reference["request"]["demand"]}
    role_of = roles(case, demand)
    total = sum(Decimal(str(row["flow_vph"])) for row in demand.values())
    families = []
    for pattern, factors in PATTERNS.items():
        shaped = {
            m["id"]: Decimal(str(demand[m["id"]]["flow_vph"]))
            * (factors[role_of[m["approach_id"]]] if demand[m["id"]]["flow_vph"] else Decimal(0))
            for m in case["movements"]
        }
        shaped_total = sum(shaped.values())
        for level in LEVELS:
            scale = total * Decimal(level) / Decimal(100) / shaped_total
            rows = []
            for movement in case["movements"]:
                center = shaped[movement["id"]] * scale
                composition = demand[movement["id"]]["composition"]
                rows.append(
                    {
                        "movement_id": movement["id"],
                        "flow_vph": {
                            "min": tenth(center * (1 - HALF_WIDTH)),
                            "max": tenth(center * (1 + HALF_WIDTH)),
                        },
                        "composition": composition,
                    }
                )
            families.append(
                {"family_id": f"{pattern}-N{level:03d}", "variants": 1, "seeds": 1, "demand": rows}
            )
    request = reference["request"]
    return {
        "schema_version": "1.0.0",
        "spec_id": "DEV16-DESARROLLO",
        "case_id": case["case_id"],
        "case_version": case["case_version"],
        "origin": "synthetic",
        "source_ids": ["SUPUESTO-PO-2026-10-31", "DEV16-F0-D2"],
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
    case = json.loads(CASE.read_text(encoding="utf-8"))
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    spec = build(case, reference)
    arguments.salida.parent.mkdir(parents=True, exist_ok=True)
    arguments.salida.write_bytes(
        (json.dumps(spec, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    print(f"{len(spec['families'])} familias en {arguments.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
