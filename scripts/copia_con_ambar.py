"""Copia de un caso con ámbar en lugar de verde en algunas señales de un tramo (H2 S1).

Copia la carpeta del caso entera y, **solo en la copia**, cambia de verde (``G`` o ``g``) a ámbar
(``y``) las señales pedidas en el tramo pedido. El cambio va en dos lugares, para que sigan
iguales: el estado del tramo en ``case.json`` y la fase con ese mismo estado en el programa del
semáforo de la red. Además actualiza la huella de la red en el caso, sube la versión del caso y
anota el cambio en su descripción. El original no se toca, y si el destino ya existe se niega.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\copia_con_ambar.py --origen datos\\casos\\caso-001 ^
        --destino datos\\casos-copias\\caso-001-h2-ambar --tramo t4 --senales 23,24,25 ^
        --version 1.0.1 --nota "texto que explica el cambio"
"""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semaforo.caso.case_validation import read_case  # noqa: E402
from semaforo.caso.network_map import build_network_map  # noqa: E402

GREEN = frozenset("Gg")
AMBER = "y"


def _amber(state: str, signals: list[int]) -> str:
    chars = list(state)
    for index in signals:
        if chars[index] not in GREEN:
            raise SystemExit(f"la señal {index} está en «{chars[index]}», no en verde")
        chars[index] = AMBER
    return "".join(chars)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origen", type=Path, required=True)
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--tramo", required=True, help="ID del tramo, por ejemplo t4")
    parser.add_argument("--senales", required=True, help="índices separados por comas")
    parser.add_argument("--version", required=True, help="nueva versión del caso")
    parser.add_argument("--nota", required=True, help="se agrega a la descripción del caso")
    args = parser.parse_args()
    signals = [int(s) for s in args.senales.split(",")]
    if args.destino.exists():
        raise SystemExit(f"{args.destino} ya existe: no se sobrescribe")
    if args.destino.resolve() == args.origen.resolve():
        raise SystemExit("el destino no puede ser el origen")
    case = json.loads((args.origen / "case.json").read_text(encoding="utf-8"))
    slot = next((s for s in case["slots"] if s["id"] == args.tramo), None)
    if slot is None or len(slot["states"]) != 1:
        raise SystemExit(f"el tramo {args.tramo} no existe o no tiene un solo estado")
    old = slot["states"][0]["state"]
    tls_id = slot["states"][0]["tls_id"]
    new = _amber(old, signals)
    net_name = case["network"]["path"]
    net_text = gzip.decompress((args.origen / net_name).read_bytes()).decode("utf-8")
    logic = re.search(
        '<tlLogic id="' + re.escape(tls_id) + '".*?</tlLogic>', net_text, flags=re.DOTALL
    )
    if logic is None:
        raise SystemExit(f"la red no tiene el semáforo {tls_id}")
    block = logic.group(0)
    needle = f'state="{old}"'
    if block.count(needle) != 1:
        raise SystemExit(f"la red tiene {block.count(needle)} fases con el estado del tramo")
    net_text = net_text.replace(block, block.replace(needle, f'state="{new}"'))
    net_bytes = gzip.compress(net_text.encode("utf-8"), mtime=0)
    shutil.copytree(args.origen, args.destino)
    (args.destino / net_name).write_bytes(net_bytes)
    slot["states"][0]["state"] = new
    case["network"]["sha256"] = hashlib.sha256(net_bytes).hexdigest()
    case["case_version"] = args.version
    case["description"] = f"{case['description']} {args.nota}"
    (args.destino / "case.json").write_text(
        json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    checked = read_case(args.destino / "case.json")
    network = build_network_map(args.destino / net_name, checked)
    if not network.is_complete:
        raise SystemExit(f"la copia tiene {len(network.issues)} diferencias entre caso y red")
    print(f"Copia: {args.destino}")
    print(f"Tramo {args.tramo}: {old} -> {new}")
    print(f"Red: {case['network']['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
