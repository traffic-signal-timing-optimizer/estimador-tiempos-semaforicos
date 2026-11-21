"""Ayudas de prueba de DEV22: una réplica del caso con su conteo de campo y aforos inventados.

La réplica (``tests/fixtures/dev22``) tiene la estructura de caso-001 y su conteo de campo, con
otro ID; así las pruebas no dependen de ``datos/``, que no va al repositorio. Los conteos son
números de prueba, no datos de campo. Todo se copia a una carpeta temporal.
"""

import json
import shutil
from pathlib import Path
from typing import Any

CASE_FOLDER = Path(__file__).resolve().parent / "fixtures" / "dev22"
CASE_ID = "replica-dev22"
PAIR_HEADER = (
    "case_id,observation_id,source_id,start,end,linea_entrada,linea_salida,vehicle_class,count"
)
CLASSES = ("bus", "motorcycle", "passenger", "truck")
PAIRS = (
    ("L7", "L2"),
    ("L7", "L8"),
    ("L1", "L6"),
    ("L1", "L2"),
    ("L1", "L8"),
    ("L5", "L4"),
    ("L5", "L6"),
    ("L5", "L2"),
    ("L3", "L8"),
    ("L3", "L4"),
    ("L3", "L6"),
)
W1 = ("2026-11-05T07:45:00-05:00", "2026-11-05T08:00:00-05:00")
W2 = ("2026-11-05T08:00:00-05:00", "2026-11-05T08:15:00-05:00")


def copy_case(folder: Path, *, field_count: bool = True) -> Path:
    """Copia la réplica (y su conteo de campo) a ``folder``; devuelve la ruta de case.json."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CASE_FOLDER / "case.json", folder / "case.json")
    if field_count:
        shutil.copyfile(CASE_FOLDER / "conteo_de_campo.json", folder / "conteo_de_campo.json")
    return folder / "case.json"


def field_count_data() -> dict[str, Any]:
    return json.loads((CASE_FOLDER / "conteo_de_campo.json").read_text(encoding="utf-8"))


def pair_rows(
    observation: str,
    source: str,
    window: tuple[str, str],
    count: int | dict[tuple[str, str, str], int] = 10,
    *,
    skip: frozenset[tuple[str, str, str]] = frozenset(),
) -> list[str]:
    """Las 44 filas de un periodo (11 pares por 4 clases), menos las de ``skip``."""
    rows: list[str] = []
    for entry, exit_ in PAIRS:
        for vclass in CLASSES:
            key = (entry, exit_, vclass)
            if key in skip:
                continue
            value = count if isinstance(count, int) else count.get(key, 0)
            rows.append(
                f"{CASE_ID},{observation},{source},{window[0]},{window[1]},{entry},{exit_},"
                f"{vclass},{value}"
            )
    return rows


def write_pairs(path: Path, rows: list[str], header: str = PAIR_HEADER) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8", newline="\n")
    return path
