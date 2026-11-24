"""DEV25 provisional, F1: publica el conjunto de desarrollo del conjunto principal provisional.

El programa no tiene un comando para armar el conjunto; DEV16 lo hacía dentro de
``dev16_mediana.py``. Este guion hace solo ese paso, con las carpetas como opciones: arma el
conjunto de entrenamiento y validación (**nunca la prueba**) desde las etiquetas del protocolo dado
y lo publica en ``datos/derivados/conjuntos/``. Las etiquetas sin referencia quedan como
excluidas, con su motivo.

Después se entrena y se elige con los comandos del programa (``model train``, ``model select`` y
``model package``). No toca SUMO ni la base.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev25_conjunto.py ^
        --conjunto datos\\derivados\\escenarios\\caso-001\\<conjunto> ^
        --particion datos\\derivados\\particiones\\caso-001\\<partición> ^
        --protocolo-id CASO001_DEV24_PROVISIONAL
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from semaforo.aprendizaje.dataset import build_dataset, publish_dataset, read_dataset
from semaforo.aprendizaje.split_store import read_split
from semaforo.caso.case_validation import read_case
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.simulacion.environment import capture_environment

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--datos", type=Path, default=ROOT / "datos", help="carpeta de datos")
    parser.add_argument("--caso", default="caso-001", help="identificador del caso")
    parser.add_argument("--conjunto", type=Path, required=True, help="conjunto de escenarios")
    parser.add_argument("--particion", type=Path, required=True, help="carpeta de la partición")
    parser.add_argument("--protocolo-id", required=True, help="protocolo de las etiquetas")
    arguments = parser.parse_args()
    data = arguments.datos.resolve()
    if capture_environment(ROOT).get("code_modified") != "false":
        print("El código tiene cambios sin confirmar: confírmelos antes de publicar.")
        return 2
    dataset = build_dataset(
        read_case(data / "casos" / arguments.caso / "case.json"),
        read_scenario_set(arguments.conjunto.resolve()),
        read_split(arguments.particion.resolve()),
        data / "derivados" / "referencias" / arguments.caso,
        arguments.protocolo_id,
    )
    published = publish_dataset(data, dataset)
    stored = read_dataset(published.folder).dataset
    summary: dict[str, Any] = {
        "kind": "dev25_provisional_conjunto",
        "dataset_folder": published.folder.relative_to(data).as_posix(),
        "dataset_id": stored.dataset_id,
        "split_id": stored.split_id,
        "protocol_id": stored.protocol_id,
        "rows": published.manifest.counts,
        "excluded": [item.model_dump(mode="json") for item in stored.excluded],
        "inputs": {"vector": stored.vector_inputs, "summary": stored.summary_inputs},
        "outputs": stored.output_order,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
