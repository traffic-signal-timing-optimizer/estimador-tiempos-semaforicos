"""Partición del conjunto principal provisional de DEV24 (F0, D4).

Proporciones provisionales de DEV12 (0,6 / 0,2 / 0,2 por familia). La semilla se elige con una
regla fijada antes de mirar nada, como en DEV16: se prueban las semillas 1, 2, 3… en orden y se
publica la primera cuya validación y cuya prueba tengan **los 4 patrones**, al menos un nivel de
90 % o más y al menos un nivel de 50 % o menos. Todas las semillas probadas quedan en el registro.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev24_particion.py --conjunto <carpeta del conjunto>
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semaforo.app.split_commands import create_split_set  # noqa: E402
from semaforo.aprendizaje.splits import PROVISIONAL_POLICY, assign_groups  # noqa: E402
from semaforo.datos.scenario_set import read_scenario_set  # noqa: E402

FAMILY = re.compile(r"^(P\d)-N(\d{3})$")
MAX_TRIES = 200
HIGH, LOW = 90, 50


def covered(groups: list[str]) -> bool:
    parsed = [FAMILY.match(g) for g in groups]
    if any(m is None for m in parsed):
        raise SystemExit(f"familia con nombre inesperado: {groups}")
    patterns = {m.group(1) for m in parsed if m}
    levels = [int(m.group(2)) for m in parsed if m]
    return len(patterns) == 4 and max(levels) >= HIGH and min(levels) <= LOW  # noqa: PLR2004


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--conjunto", type=Path, required=True, help="carpeta del conjunto")
    parser.add_argument("--registro", type=Path, required=True, help="JSON nuevo con lo probado")
    parser.add_argument("--datos", type=Path, default=ROOT / "datos")
    arguments = parser.parse_args()
    if arguments.registro.exists():
        raise SystemExit(f"{arguments.registro} ya existe: no se sobrescribe")
    scenario_set = read_scenario_set(arguments.conjunto)
    groups = sorted({s.group_id for s in scenario_set.scenarios})
    tried: list[dict[str, Any]] = []
    chosen = None
    for seed in range(1, MAX_TRIES + 1):
        assigned = assign_groups(groups, PROVISIONAL_POLICY, seed)
        ok = all(
            covered([g for g, part in assigned.items() if part == name])
            for name in ("validation", "test")
        )
        tried.append({"seed": seed, "meets_rule": ok})
        if ok:
            chosen = seed
            break
    if chosen is None:
        raise SystemExit(f"ninguna semilla de 1 a {MAX_TRIES} cumple la regla")
    result = create_split_set(arguments.datos.resolve(), arguments.conjunto.resolve(), chosen)
    record: dict[str, Any] = {
        "rule": "validación y prueba con los 4 patrones, un nivel >= 90 % y uno <= 50 %",
        "tried": tried,
        "chosen_seed": chosen,
        "split_id": result.split_id,
        "groups": result.groups,
        "scenarios": result.scenarios,
        "folder": result.folder,
    }
    arguments.registro.parent.mkdir(parents=True, exist_ok=True)
    arguments.registro.write_bytes(
        (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
