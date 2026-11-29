"""Leer cualquier entrenamiento publicado con el lector de su algoritmo (ADR13).

El manifiesto dice qué algoritmo es: la mediana (``train.py``), XGBoost de regresión
(``boosting.py``) o el clasificador que elige un plan completo (``plan_choice.py``). Cada lector
verifica la carpeta, las huellas y el contenido; aquí solo se elige cuál usar, para que quien
necesita «el entrenamiento de esta carpeta» (la selección, el paquete, los reportes o la
evaluación) no repita la lista.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

from semaforo.aprendizaje.boosting import StoredXGBoost, read_xgboost
from semaforo.aprendizaje.plan_choice import StoredPlanChoice, read_plan_choice
from semaforo.aprendizaje.train import (
    MANIFEST_FILE,
    StoredTraining,
    TrainingManifest,
    read_training,
)
from semaforo.trazabilidad.verify import read_verified

__all__ = ["StoredAnyTraining", "read_any_training", "training_predictor"]

type StoredAnyTraining = StoredTraining | StoredXGBoost | StoredPlanChoice


def read_any_training(folder: Path) -> StoredAnyTraining:
    """El entrenamiento de ``folder``, leído y verificado por el lector de su algoritmo.

    Raises:
        TrazabilidadError: lo que lanza el lector (enlaces, huellas, contenido no válido).
    """
    peek = read_verified(folder, MANIFEST_FILE, TrainingManifest, lambda m: m.files)
    if peek.algorithm == "median":
        return read_training(folder)
    if peek.algorithm == "xgboost":
        return read_xgboost(folder)
    return read_plan_choice(folder)


def training_predictor(stored: StoredAnyTraining) -> Callable[[Sequence[float]], list[float]]:
    """La función que propone los verdes de una demanda, con todas las entradas del conjunto."""
    if isinstance(stored, StoredTraining):
        return stored.model.predict
    return stored.predictor.predict
