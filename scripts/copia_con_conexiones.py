"""Copia de un caso con conexiones de carril agregadas a su red (H2 M2).

Copia la carpeta del caso entera y, **solo en la copia**, rehace la red con ``netconvert``
partiendo de la red del caso y de un archivo de conexiones (``.con.xml``). Usa las mismas opciones
de proceso con que se generó la red (las lee de la cabecera de la red). Antes comprueba que, sin
el archivo de conexiones, ``netconvert`` reproduzca la red **idéntica**: si no, se niega, porque el
cambio no se podría aislar. Actualiza la huella de la red en el caso, sube la versión y anota el
cambio. El original no se toca; si el destino ya existe se niega.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\copia_con_conexiones.py --origen datos\\casos\\caso-001 ^
        --destino datos\\casos-copias\\caso-001-h2-salida --conexiones cambio.con.xml ^
        --trabajo <carpeta temporal> --version 1.0.3 --nota "texto que explica el cambio"
"""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semaforo.caso.case_validation import read_case  # noqa: E402
from semaforo.caso.network_map import build_network_map  # noqa: E402
from semaforo.simulacion.runner import find_sumo  # noqa: E402

SECTIONS = ("output", "processing", "junctions")
SKIP = frozenset({"output-file"})
OPTION = re.compile(r'<([\w.-]+) value="([^"]*)"/>')


def _options(header: str) -> list[str]:
    """Las opciones de proceso con que se generó la red, sin entradas ni archivo de salida."""
    found: list[str] = []
    for section in SECTIONS:
        block = re.search(rf"<{section}>(.*?)</{section}>", header, flags=re.DOTALL)
        if block is None:
            continue
        for name, value in OPTION.findall(block.group(1)):
            if name not in SKIP:
                found += [f"--{name}", value]
    return found


def _body(text: str) -> str:
    return text[text.index("<net version") :]


def _netconvert(binary: Path, args: list[str]) -> None:
    subprocess.run([str(binary), *args], check=True, capture_output=True)  # noqa: S603


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origen", type=Path, required=True)
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--conexiones", type=Path, required=True)
    parser.add_argument("--trabajo", type=Path, required=True, help="carpeta temporal")
    parser.add_argument("--version", required=True)
    parser.add_argument("--nota", required=True)
    args = parser.parse_args()
    if args.destino.exists():
        raise SystemExit(f"{args.destino} ya existe: no se sobrescribe")
    case = json.loads((args.origen / "case.json").read_text(encoding="utf-8"))
    net_name = case["network"]["path"]
    source = args.origen / net_name
    original = gzip.decompress(source.read_bytes()).decode("utf-8")
    options = _options(original[: original.index("<net version")])
    binary = find_sumo().with_name("netconvert" + find_sumo().suffix)
    args.trabajo.mkdir(parents=True, exist_ok=True)
    null_out = args.trabajo / "sin_cambios.net.xml"
    new_out = args.trabajo / "con_cambios.net.xml"
    _netconvert(binary, ["-s", str(source), *options, "-o", str(null_out)])
    if _body(null_out.read_text(encoding="utf-8")) != _body(original):
        raise SystemExit("netconvert no reproduce la red original: el cambio no se puede aislar")
    _netconvert(
        binary,
        [
            "-s",
            str(source),
            "--connection-files",
            str(args.conexiones),
            *options,
            "-o",
            str(new_out),
        ],
    )
    net_bytes = gzip.compress(new_out.read_bytes(), mtime=0)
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
    print(f"Opciones de netconvert: {' '.join(options)}")
    print(f"Red: {case['network']['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
