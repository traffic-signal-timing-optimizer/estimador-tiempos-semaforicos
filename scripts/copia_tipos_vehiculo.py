"""Copia de un archivo de tipos de vehículo con un campo cambiado en un tipo (H2 M1).

Lee el archivo de tipos, cambia **solo en la copia** el campo pedido del tipo pedido (por ejemplo
``lat_alignment`` de ``motorcycle``), comprueba que la copia se lea con las reglas del proyecto y la
escribe. El original no se toca; si el destino ya existe se niega.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\copia_tipos_vehiculo.py ^
        --origen datos\\escenarios\\caso-001\\tipos.json ^
        --destino datos\\casos-copias\\tipos-h2-motos-centro.json ^
        --tipo motorcycle --campo lat_alignment --valor center
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semaforo.simulacion.demand_inputs import read_vehicle_types  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origen", type=Path, required=True)
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--tipo", required=True)
    parser.add_argument("--campo", required=True)
    parser.add_argument("--valor", required=True)
    args = parser.parse_args()
    if args.destino.exists():
        raise SystemExit(f"{args.destino} ya existe: no se sobrescribe")
    data = json.loads(args.origen.read_text(encoding="utf-8"))
    kind = data["types"].get(args.tipo)
    if kind is None:
        raise SystemExit(f"no existe el tipo {args.tipo}")
    before = kind.get(args.campo)
    kind[args.campo] = args.valor
    args.destino.parent.mkdir(parents=True, exist_ok=True)
    args.destino.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    try:
        read_vehicle_types(args.destino)
    except Exception:
        args.destino.unlink()
        raise
    print(f"Copia: {args.destino}")
    print(f"{args.tipo}.{args.campo}: {before} -> {args.valor}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
