"""Copia de un caso con algunas señales cambiadas en algunos tramos (H2 S1).

Copia la carpeta del caso entera y, **solo en la copia**, pone la letra pedida (por ejemplo ``g``,
verde cediendo el paso) en las señales pedidas de cada tramo. Cada cambio va en dos lugares, para
que sigan iguales: el estado del tramo en ``case.json`` y la fase con ese mismo estado en el
programa del semáforo de la red. Además actualiza la huella de la red en el caso, sube la versión
del caso y anota el cambio en su descripción. El original no se toca; si el destino ya existe, o
si dos tramos tienen el mismo estado en la red, se niega.

Uso, desde la raíz del proyecto (un ``--cambio`` por tramo):

    .venv\\Scripts\\python.exe scripts\\copia_con_senales.py --origen datos\\casos\\caso-001 ^
        --destino datos\\casos-copias\\caso-001-h2-despeje --cambio t5:23,24,25:g ^
        --cambio t6:23,24,25:g --version 1.0.2 --nota "texto que explica el cambio"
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

LETTERS = frozenset("GgyrosuO")
"""Letras de estado de señal de SUMO que se admiten."""


def _change(text: str) -> tuple[str, list[int], str]:
    parts = text.split(":")
    if len(parts) != 3 or parts[2] not in LETTERS or len(parts[2]) != 1:  # noqa: PLR2004
        raise SystemExit(f"«{text}»: se espera tramo:señales:letra, por ejemplo t5:23,24:g")
    return parts[0], [int(s) for s in parts[1].split(",")], parts[2]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origen", type=Path, required=True)
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--cambio", action="append", required=True, help="tramo:señales:letra")
    parser.add_argument("--version", required=True, help="nueva versión del caso")
    parser.add_argument("--nota", required=True, help="se agrega a la descripción del caso")
    args = parser.parse_args()
    if args.destino.exists():
        raise SystemExit(f"{args.destino} ya existe: no se sobrescribe")
    if args.destino.resolve() == args.origen.resolve():
        raise SystemExit("el destino no puede ser el origen")
    case = json.loads((args.origen / "case.json").read_text(encoding="utf-8"))
    net_name = case["network"]["path"]
    net_text = gzip.decompress((args.origen / net_name).read_bytes()).decode("utf-8")
    slots = {slot["id"]: slot for slot in case["slots"]}
    edits: list[tuple[str, str, str, str]] = []
    for text in args.cambio:
        slot_id, signals, letter = _change(text)
        slot = slots.get(slot_id)
        if slot is None or len(slot["states"]) != 1:
            raise SystemExit(f"el tramo {slot_id} no existe o no tiene un solo estado")
        old = slot["states"][0]["state"]
        chars = list(old)
        for index in signals:
            chars[index] = letter
        new = "".join(chars)
        slot["states"][0]["state"] = new
        edits.append((slot_id, slot["states"][0]["tls_id"], old, new))
    for slot_id, tls_id, old, new in edits:
        logic = re.search(
            '<tlLogic id="' + re.escape(tls_id) + '".*?</tlLogic>', net_text, flags=re.DOTALL
        )
        if logic is None:
            raise SystemExit(f"la red no tiene el semáforo {tls_id}")
        block = logic.group(0)
        needle = f'state="{old}"'
        if block.count(needle) != 1:
            raise SystemExit(f"{slot_id}: la red tiene {block.count(needle)} fases con su estado")
        net_text = net_text.replace(block, block.replace(needle, f'state="{new}"'))
    net_bytes = gzip.compress(net_text.encode("utf-8"), mtime=0)
    shutil.copytree(args.origen, args.destino)
    (args.destino / net_name).write_bytes(net_bytes)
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
    for slot_id, _, old, new in edits:
        print(f"Tramo {slot_id}: {old} -> {new}")
    print(f"Red: {case['network']['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
