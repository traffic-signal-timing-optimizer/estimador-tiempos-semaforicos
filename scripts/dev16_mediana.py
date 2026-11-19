"""DEV16 F2: publica el conjunto de desarrollo y entrena la mediana (D11 a D13 de F0).

Lee el caso, el conjunto de escenarios, la partición y las etiquetas del protocolo de desarrollo;
arma el conjunto (entrenamiento y validación, nunca la prueba), lo publica, entrena la mediana solo
con entrenamiento y publica el modelo y su registro. Escribe un resumen en
``datos/evidencia/dev16-f2/``. No toca SUMO ni la base.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev16_mediana.py
"""

import json
import sys
from pathlib import Path

from semaforo.aprendizaje.dataset import build_dataset, publish_dataset, read_dataset
from semaforo.aprendizaje.split_store import read_split
from semaforo.aprendizaje.train import publish_training, read_training, train_median
from semaforo.caso.case_validation import read_case
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.simulacion.environment import capture_environment

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
CASE = DATA / "casos/caso-001/case.json"
SCENARIO_SET = DATA / "derivados/escenarios/caso-001/20261117T163422Z_3db09ef1"
SPLIT = DATA / "derivados/particiones/caso-001/3db09ef1da43c93a"
LABELS = DATA / "derivados/referencias/caso-001"
PROTOCOL_ID = "CASO001_DEV16_DESARROLLO_V2"
EVIDENCE = DATA / "evidencia/dev16-f2"


def main() -> int:
    environment = capture_environment(ROOT)
    if environment.get("code_modified") != "false":
        print("El código tiene cambios sin confirmar: confírmelos antes de publicar.")
        return 2
    case = read_case(CASE)
    dataset = build_dataset(
        case, read_scenario_set(SCENARIO_SET), read_split(SPLIT), LABELS, PROTOCOL_ID
    )
    published_set = publish_dataset(DATA, dataset)
    trained = train_median(read_dataset(published_set.folder).dataset, environment)
    published = publish_training(DATA, trained)
    stored = read_training(published.folder)
    model, record = stored.model, stored.record
    summary = {
        "kind": "dev16_f2_mediana",
        "dataset_folder": published_set.folder.relative_to(DATA).as_posix(),
        "dataset_id": dataset.dataset_id,
        "split_id": dataset.split_id,
        "protocol_id": dataset.protocol_id,
        "inputs": {"vector": dataset.vector_inputs, "summary": dataset.summary_inputs},
        "outputs": dataset.output_order,
        "rows": published_set.manifest.counts,
        "excluded": [item.model_dump(mode="json") for item in dataset.excluded],
        "training_folder": published.folder.relative_to(DATA).as_posix(),
        "training_id": record.training_id,
        "model_id": model.model_id,
        "medians_s": dict(zip(model.output_order, model.medians_s, strict=True)),
        "cycle_s": model.cycle_s(model.medians_s),
        "train_mae_s": record.train_mae_s,
        "duration_s": record.duration_s,
        "environment": record.environment,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    target = EVIDENCE / f"resumen_{record.training_id}.json"
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
