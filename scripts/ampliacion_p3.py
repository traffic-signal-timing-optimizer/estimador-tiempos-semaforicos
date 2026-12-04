"""Más ejemplos de la punta de la tarde entre el 90 y el 100 % de demanda (opción B, PO).

El clasificador activo se entrenó con la punta de la tarde (P3) hasta el 90 %, y en la prueba final
de DEV26 perdió justo por encima. Aquí se crean y etiquetan **6 familias nuevas de 2 variantes**
(12 escenarios) en ese hueco, **solo para entrenar**:

- niveles 91, 93, 94, 96, 97 y 99 %. El 95 y el 100 % son familias de la prueba de DEV26, ya
  abierta: no se repiten ni se usan;
- mismo reparto, ancho (±5 %) y composición que DEV24, con otra semilla maestra;
- mismo protocolo, menú, regla, tipos y semillas que DEV24-M1, para que las etiquetas sean
  comparables.

Todo va a un espacio de trabajo propio, ``datos/ampliacion-p3/``, con copias de lo que hace falta.
Así no cambian los conjuntos publicados, la base, el modelo activo ni la demostración.

Uso, desde la raíz del proyecto (repetir ``etiquetar`` continúa donde quedó):

    .venv\\Scripts\\python.exe scripts\\ampliacion_p3.py preparar
    .venv\\Scripts\\python.exe scripts\\ampliacion_p3.py etiquetar
"""

import argparse
import ctypes
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import dev16_especificacion as dev16  # noqa: E402
import dev24_especificacion as dev24  # noqa: E402
import dev24_etiquetar as labelling  # noqa: E402
import piloto_dev14 as pilot  # noqa: E402

from semaforo.cli.main import main as semaforo  # noqa: E402
from semaforo.datos.scenario_set import read_scenario_set  # noqa: E402
from semaforo.simulacion.runner import find_sumo  # noqa: E402

DATA = ROOT / "datos"
WORKSPACE = DATA / "ampliacion-p3"
SPEC = ROOT / "docs" / "ampliacion-p3" / "especificacion.json"
PATTERN = "P3"
LEVELS = [91, 93, 94, 96, 97, 99]
MASTER_SEED = 36
WORKERS = 4
MIN_MEMORY_MB = 2000
MAX_RANDOM_COLLAPSES = 0.05
CASE = labelling.CASE
COPIED = (
    f"casos/{CASE}",
    f"escenarios/{CASE}/rutas.json",
    f"escenarios/{CASE}/tipos-m1.json",
    f"derivados/programas/{CASE}/{pilot.PILOT_PROGRAM}",
    f"derivados/protocolos/{CASE}/{labelling.BASE_PROTOCOL}",
    f"derivados/protocolos/{CASE}/{labelling.VARIANTS['m1'].protocol_file}",
)


def specification() -> dict[str, Any]:
    """La de DEV24 con otros niveles y solo el patrón de la punta de la tarde."""
    case = json.loads(dev16.CASE.read_text(encoding="utf-8"))
    reference = json.loads(dev16.REFERENCE.read_text(encoding="utf-8"))
    dev24.LEVELS = LEVELS
    spec = dev24.build(case, reference)
    spec["spec_id"] = "AMPLIACION-P3"
    spec["source_ids"] = ["SUPUESTO-PO-2026-10-31", "AMPLIACION-P3"]
    spec["families"] = [f for f in spec["families"] if f["family_id"].startswith(PATTERN)]
    return spec


def scenario_folder() -> Path:
    found = sorted((WORKSPACE / "derivados" / "escenarios" / CASE).glob("2*"))
    if len(found) != 1:
        raise SystemExit(f"se esperaba un conjunto de escenarios y hay {len(found)}")
    return found[0]


def prepare() -> int:
    if WORKSPACE.exists() or SPEC.exists():
        raise SystemExit(f"{WORKSPACE} o {SPEC} ya existe: no se sobrescribe")
    for item in COPIED:
        source, target = DATA / item, WORKSPACE / item
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copyfile(source, target)
    SPEC.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(specification(), indent=2, ensure_ascii=False) + "\n"
    SPEC.write_bytes(text.encode("utf-8"))
    case_file = str(WORKSPACE / "casos" / CASE / "case.json")
    arguments = ["scenarios", "generate", "--case", case_file, "--spec", str(SPEC)]
    return semaforo([*arguments, "--seed", str(MASTER_SEED), "--workspace", str(WORKSPACE)])


def random_collapses(scenario_id: str) -> tuple[int, int]:
    """(planes que colapsan en 1 o 2 de sus 3 semillas de búsqueda, planes)."""
    journal = WORKSPACE / labelling.VARIANTS["m1"].evidence / scenario_id / "bitacora.jsonl"
    seeds: dict[str, list[bool]] = {}
    for line in journal.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record.get("type") == "seed" and record["stage"] == "search":
            collapsed = record["outcome"]["incident_class"] == "collapse"
            seeds.setdefault(record["candidate_id"], []).append(collapsed)
    return sum(0 < sum(flags) < len(flags) for flags in seeds.values()), len(seeds)


def label() -> int:
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), pilot.BELOW_NORMAL)
    folder = scenario_folder()
    stored = read_scenario_set(folder)
    wanted = sorted(
        (s.scenario_id for s in stored.scenarios),
        key=lambda s: hashlib.sha256(s.encode("utf-8")).hexdigest(),
    )
    variant = labelling.VARIANTS["m1"]
    protocol = labelling.dev24_protocol(WORKSPACE, variant)
    binary = find_sumo()
    flagged = plans = 0
    for scenario_id in wanted:
        if shutil.disk_usage(WORKSPACE).free / 1024**3 < labelling.MIN_DISK_GB:
            print("Se detiene: queda poco disco")
            return 1
        summary = labelling.label_one(
            WORKSPACE,
            folder,
            scenario_id,
            partition="train",
            protocol=protocol,
            binary=binary,
            workers=WORKERS,
            min_memory_mb=MIN_MEMORY_MB,
            deadline=None,
            variant=variant,
        )
        if summary is None or not summary["evidence_ok"]:
            print(f"Se detiene en {scenario_id}: búsqueda cortada o evidencia con problemas")
            return 1
        some, every = random_collapses(scenario_id)
        flagged, plans = flagged + some, plans + every
        print(f"   colapsos al azar: {some} de {every} planes", flush=True)
    share = flagged / plans
    print(
        f"Terminado: {len(wanted)} escenarios; colapsos al azar {flagged} de {plans} ({share:.1%})"
    )
    return 0 if share <= MAX_RANDOM_COLLAPSES else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("paso", choices=("preparar", "etiquetar"))
    return prepare() if parser.parse_args().paso == "preparar" else label()


if __name__ == "__main__":
    sys.exit(main())
