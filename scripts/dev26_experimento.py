"""Arma el archivo de la prueba final de DEV26 (E1 a E6 del acta 2026-11-29-dev26-f0-decisiones).

Uso: ``python scripts/dev26_experimento.py`` (escribe ``configs/experimentos/dev26-final.json``).

- **Modelo (E1):** el clasificador de planes elegido por la selección M1, sin reentrenar.
- **Referencias (E2):** plan vigente, mediana, búsqueda y Webster (``webster-solapes-v1``,
  provisional); XGBoost por tramo, exploratorio.
- **Escenarios y semillas (E3):** los 22 de prueba de la partición ``da718bd47f338f99``, con las
  semillas finales del protocolo (3001 a 3013).
- **Pares (E4):** el modelo frente al plan vigente y a la mediana (principales), y frente a la
  búsqueda, Webster y XGBoost (se informan).

De cada etiqueta solo se lee su manifiesto (escenario y protocolo), nunca su plan: la prueba sigue
cerrada.
"""

import json
from pathlib import Path

from semaforo.aprendizaje.split_store import read_split
from semaforo.caso.json_input import read_json
from semaforo.referencias.label import LabelManifest
from semaforo.simulacion.prepare import canonical_json_sha256

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "datos"
OUTPUT = ROOT / "configs" / "experimentos" / "dev26-final.json"
CASE = "caso-001"
PROTOCOL_ID = "CASO001_DEV24_M1"
PROTOCOL = f"derivados/protocolos/{CASE}/dev24-m1.json"
SPLIT = f"derivados/particiones/{CASE}/da718bd47f338f99"
SCENARIOS = f"derivados/escenarios/{CASE}/20261123T070153Z_da718bd4/escenarios"
DATASET = f"derivados/conjuntos/{CASE}/20261129T023618Z_9cd204ac"
SELECTION_CONFIG = ROOT / "configs" / "seleccion" / "dev25-m1-a.json"
BUNDLES = {
    "model": f"derivados/paquetes/{CASE}/20261129T182158Z_20b1473b",
    "median": f"derivados/paquetes/{CASE}/20261129T030800Z_8d2f2caa",
    "xgboost": f"derivados/paquetes/{CASE}/20261129T030803Z_cb09d022",
}
CANDIDATE_OF = {"model": "xgboost_plan", "median": "median", "xgboost": "xgboost"}
COMPARATORS = f"derivados/comparadores/{CASE}/20261105T141416Z_24543b7d"


def _labels() -> dict[str, str]:
    """La carpeta de la etiqueta M1 de cada escenario, leyendo solo los manifiestos."""
    found: dict[str, list[str]] = {}
    for folder in sorted((WORKSPACE / "derivados" / "referencias" / CASE).iterdir()):
        manifest = LabelManifest.model_validate_json(
            (folder / "manifiesto.json").read_text(encoding="utf-8")
        )
        if manifest.protocol_id == PROTOCOL_ID:
            found.setdefault(manifest.scenario_id, []).append(
                folder.relative_to(WORKSPACE).as_posix()
            )
    repeated = {sid: folders for sid, folders in found.items() if len(folders) > 1}
    if repeated:
        raise SystemExit(f"escenarios con más de una etiqueta M1: {sorted(repeated)}")
    return {sid: folders[0] for sid, folders in found.items()}


def main() -> None:
    selection = json.loads(SELECTION_CONFIG.read_text(encoding="utf-8"))
    protocol = read_json(WORKSPACE / PROTOCOL, "protocolo")
    split = read_split(WORKSPACE / SPLIT).split
    test = sorted((a.scenario_id, a.group_id) for a in split.assignments if a.partition == "test")
    labels = _labels()
    missing = [sid for sid, _ in test if sid not in labels]
    if missing:
        raise SystemExit(f"escenarios de prueba sin etiqueta M1: {missing}")
    seeds = protocol["seeds"]["final"]  # type: ignore[index]
    experiment = {
        "schema_version": "1.0.0",
        "experiment_id": "DEV26-FINAL",
        "kind": "final",
        "description": (
            "Prueba final de DEV26 (E1 a E6, acta 2026-11-29): el clasificador de planes de la "
            "selección M1, sin reentrenar, frente al plan vigente y la mediana (principales), y la "
            "búsqueda, Webster (webster-solapes-v1, provisional) y XGBoost por tramo "
            "(exploratorio), en los 22 escenarios de prueba con las semillas finales. Datos "
            "sintéticos; decidido por el PO y Claude, sin asesor."
        ),
        "case_file": f"casos/{CASE}/case.json",
        "protocol_id": PROTOCOL_ID,
        "protocol_sha256": canonical_json_sha256(protocol),
        "split_folder": SPLIT,
        "dataset_folder": DATASET,
        "routes_file": selection["routes"],
        "vehicle_types_file": selection["vehicle_types"],
        "current_program": selection["current_program"],
        "webster_parameters_from": COMPARATORS,
        "bundles": BUNDLES,
        "trainings": {
            name: selection["candidates"][candidate] for name, candidate in CANDIDATE_OF.items()
        },
        "selection_rule": selection["selection_rule"],
        "sumo_options": selection["sumo_options"],
        "scenarios": [
            {
                "scenario_id": sid,
                "family_id": family,
                "role": "validation",
                "scenario_file": f"{SCENARIOS}/{sid}.json",
                "label_folder": labels[sid],
            }
            for sid, family in test
        ],
        "seeds": seeds,
        "tolerances": {"delay": 2.0, "queue": 0.0, "stops": 0.0},
        "bootstrap": {"level": 0.95, "replicates": 2000, "seed": 26},
        "pairs": [
            ["model", "current_plan"],
            ["model", "median"],
            ["model", "search"],
            ["model", "webster"],
            ["model", "xgboost"],
        ],
    }
    OUTPUT.write_text(json.dumps(experiment, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(test)} escenarios de prueba, semillas {seeds}")


if __name__ == "__main__":
    main()
