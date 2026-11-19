"""DEV16 F3: validación cruzada de las 12 configuraciones de XGBoost y modelo final (D14 a D16).

Lee el conjunto de desarrollo que publicó F2 (verificando sus huellas), prueba las 12
configuraciones con validación cruzada por familias **solo con entrenamiento**, ajusta la elegida
con todo el entrenamiento y publica el modelo, sus regresores, la validación cruzada y el registro.
Después lo vuelve a entrenar y comprueba que los archivos salen idénticos, byte a byte (D16).

No lee la validación para nada: queda para F4. No toca SUMO ni la base. Escribe un resumen en
``datos/evidencia/dev16-f3/``.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev16_xgboost.py
"""

import json
import sys
from pathlib import Path

from semaforo.aprendizaje.boosting import publish_xgboost, read_xgboost, train_xgboost
from semaforo.aprendizaje.dataset import read_dataset
from semaforo.simulacion.environment import capture_environment

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
DATASET = DATA / "derivados/conjuntos/caso-001/20261119T053015Z_5b3a6aac"
EVIDENCE = DATA / "evidencia/dev16-f3"


def main() -> int:
    environment = capture_environment(ROOT)
    if environment.get("code_modified") != "false":
        print("El código tiene cambios sin confirmar: confírmelos antes de publicar.")
        return 2
    dataset = read_dataset(DATASET).dataset
    trained = train_xgboost(dataset, environment)
    published = publish_xgboost(DATA, trained)
    stored = read_xgboost(published.folder)
    again = train_xgboost(dataset, environment)
    reproducible = {
        "modelo": again.model.model_dump_json() == stored.model.model_dump_json(),
        "regresores": again.boosters == trained.boosters,
        "validacion_cruzada": again.cross_validation == stored.cross_validation,
    }
    model, record, cross = stored.model, stored.record, stored.cross_validation
    proposal = stored.predictor.predict(dataset.rows_of("train")[0].features)
    summary = {
        "kind": "dev16_f3_xgboost",
        "dataset_folder": DATASET.relative_to(DATA).as_posix(),
        "dataset_id": dataset.dataset_id,
        "training_folder": published.folder.relative_to(DATA).as_posix(),
        "training_id": record.training_id,
        "model_id": model.model_id,
        "library_version": model.library_version,
        "seed": model.seed,
        "fold_of_group": cross.fold_of_group,
        "scores": {
            score.config.config_id: {
                "cv_mae_s": score.cv_mae_s,
                "fold_all_mae_s": [fold.mae_s["all"] for fold in score.folds],
            }
            for score in cross.scores
        },
        "median_cv_mae_s": cross.median_cv_mae_s,
        "chosen_config_id": cross.chosen_config_id,
        "reason": cross.reason,
        "used_inputs": len(model.used_inputs),
        "train_mae_s": record.train_mae_s,
        "first_train_proposal_s": dict(zip(model.output_order, proposal, strict=True)),
        "booster_sha256": model.booster_sha256,
        "reproducible": reproducible,
        "duration_s": record.duration_s,
        "environment": record.environment,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    target = EVIDENCE / f"resumen_{record.training_id}.json"
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if all(reproducible.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
