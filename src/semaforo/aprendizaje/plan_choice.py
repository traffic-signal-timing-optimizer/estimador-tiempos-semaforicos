"""XGBoost que elige un plan completo (ADR13; acta ``2026-11-29-dev25-m1-opcion-a-plan``, A1 a A7).

**Qué hace.** XGBoost de regresión (``boosting.py``) predice cada verde por separado: cuando dos
planes buenos son muy distintos, propone uno intermedio, que puede ser peor que ambos. Este
candidato **elige uno de los planes completos** que fueron etiqueta en las filas de
entrenamiento: un clasificador multiclase (``multi:softprob``) cuyas clases son esos planes. No
inventa planes nuevos.

**Entradas (A2).** Solo el resumen de D11 (b): el flujo que atiende cada tramo variable,
calculado desde ``case.json``. Recibe todas las entradas del conjunto, como los otros
candidatos (misma interfaz), y usa esas.

**Clases (A3).** Los planes distintos de las etiquetas de entrenamiento, ordenados por sus
duraciones. Con un solo plan no se entrena: equivaldría a la mediana. En la validación cruzada,
un bloque que ve un solo plan lo propone sin ajustar nada.

**Configuraciones (A4) y elección (A6).** Cuatro, fijadas antes de entrenar: profundidad 2 o 3 y
50 o 150 rondas; lo demás es igual en todas. Se eligen con los mismos bloques por familia de D15
(``assign_folds``), por el error absoluto medio de los verdes del plan elegido frente a la
etiqueta. A 0,5 s o menos del menor gana la más simple: menos profundidad y luego menos rondas.
**La validación no se usa aquí**, y la prueba ni siquiera está en el conjunto.

**Propuesta (A7).** El plan de mayor probabilidad; ante un empate exacto, el primero del orden
de las clases. La corrección de DEV13 (ADR06) viene después, como para cualquier candidato.

**Reproducible (A5).** Semilla 16, un hilo y CPU. Los árboles se arman con ``hist``, el método
por defecto de la librería y el del análisis que aprobó el PO (el acta explica por qué no
``exact``). El clasificador se guarda en el JSON nativo de XGBoost (ADR08), que se carga sin
ejecutar código; nunca pickle. Entrenar dos veces da los mismos archivos, byte a byte.

``publish_plan_choice`` publica todo de una vez, sin sobrescribir, en
``<datos>/derivados/entrenamientos/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``.
"""

import json
import math
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Self

import numpy as np
import xgboost as xgb
from pydantic import Field, ValidationError, model_validator

from semaforo.aprendizaje.boosting import (
    CROSS_VALIDATION_FILE,
    FOLDS,
    MAX_DEPTH,
    MAX_TREES,
    SEED,
    TIE_S,
    assign_folds,
    native_json,
    output_errors,
)
from semaforo.aprendizaje.dataset_format import Dataset, DatasetRow
from semaforo.aprendizaje.train import (
    ALL,
    MANIFEST_FILE,
    MODEL_FILE,
    TRAINING_FILE,
    TRAININGS,
    OutputError,
    TrainingManifest,
    TrainingRecord,
)
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.fs import publish_files, read_at_most
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "ALGORITHM",
    "DEPTHS",
    "PLAN_BOOSTER_FILE",
    "ROUNDS",
    "PlanChoiceConfig",
    "PlanChoiceModel",
    "PlanChoicePredictor",
    "PlanConfigScore",
    "PlanCrossValidation",
    "PlanFoldScore",
    "PublishedPlanChoice",
    "StoredPlanChoice",
    "TrainedPlanChoice",
    "choose_plan_configuration",
    "cross_validate_plans",
    "fit_plan_choice",
    "load_plan_predictor",
    "plan_choice_model_id",
    "plan_configuration_grid",
    "publish_plan_choice",
    "read_plan_choice",
    "train_plan_choice",
    "training_plans",
]

ALGORITHM: Literal["xgboost_plan"] = "xgboost_plan"
DEPTHS = (2, 3)
ROUNDS = (50, 150)
PLAN_BOOSTER_FILE: Literal["xgb_plan.json"] = "xgb_plan.json"
MIN_CLASSES = 2
SHORT_HASH_CHARS = 8
ID_HASH_CHARS = 16
MAX_FILE_BYTES = 16 * 1024 * 1024


class PlanChoiceConfig(FrozenModel):
    """Una configuración de A4: lo que cambia entre las 4 y lo que es igual en todas.

    Los topes son los de XGBoost de regresión (DEV17 F5, S2): una configuración leída de un
    archivo no deja al equipo entrenando sin fin.
    """

    config_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    max_depth: int = Field(ge=1, le=MAX_DEPTH)
    n_estimators: int = Field(ge=1, le=MAX_TREES)
    learning_rate: float = Field(default=0.1, gt=0, le=1)
    min_child_weight: float = Field(default=2.0, ge=0)
    subsample: float = Field(default=1.0, gt=0, le=1)
    colsample_bytree: float = Field(default=1.0, gt=0, le=1)
    reg_lambda: float = Field(default=1.0, ge=0)
    objective: Literal["multi:softprob"] = "multi:softprob"
    tree_method: Literal["hist"] = "hist"

    def params(self, seed: int, classes: int) -> dict[str, object]:
        """Los parámetros de ``xgboost.train``: un hilo y CPU para que el resultado se repita."""
        return {
            "max_depth": self.max_depth,
            "eta": self.learning_rate,
            "min_child_weight": self.min_child_weight,
            "subsample": self.subsample,
            "colsample_bytree": self.colsample_bytree,
            "lambda": self.reg_lambda,
            "objective": self.objective,
            "num_class": classes,
            "tree_method": self.tree_method,
            "seed": seed,
            "nthread": 1,
            "device": "cpu",
            "validate_parameters": True,
        }


def plan_configuration_grid() -> list[PlanChoiceConfig]:
    """Las 4 configuraciones de A4, siempre en el mismo orden."""
    return [
        PlanChoiceConfig(
            config_id=f"plan-d{depth}-n{rounds:03d}", max_depth=depth, n_estimators=rounds
        )
        for depth in DEPTHS
        for rounds in ROUNDS
    ]


class PlanFoldScore(FrozenModel):
    """Un bloque: qué escenarios midió, cuántos planes vio al ajustar, sus aciertos y su error."""

    fold: int = Field(ge=0)
    held_out: list[str]
    classes: int = Field(ge=1)
    hits: int = Field(ge=0)
    mae_s: dict[str, float]


class PlanConfigScore(FrozenModel):
    """Una configuración con su error en cada bloque y en todos juntos."""

    config: PlanChoiceConfig
    folds: list[PlanFoldScore]
    hits: int = Field(ge=0)
    rows: int = Field(ge=1)
    cv_mae_s: dict[str, float]


class PlanCrossValidation(FrozenModel):
    """Todos los intentos de A6 y la configuración elegida, con su motivo (D21)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    dataset_id: str
    seed: int
    folds: int = Field(ge=2)
    tie_s: float = Field(ge=0)
    fold_of_group: dict[str, int]
    used_inputs: list[str]
    plans: list[list[float]]
    scores: list[PlanConfigScore]
    median_cv_mae_s: dict[str, float]
    chosen_config_id: str
    reason: str


class PlanChoiceModel(FrozenModel):
    """Los datos del modelo: qué entradas usa, entre qué planes elige y la huella de su
    clasificador."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    algorithm: Literal["xgboost_plan"] = ALGORITHM
    model_id: str
    dataset_id: str
    case_id: str
    case_version: str
    split_id: str
    input_order: list[str]
    used_inputs: list[str] = Field(min_length=1)
    output_order: list[str] = Field(min_length=1)
    fixed_s: float = Field(ge=0)
    plans: list[list[float]] = Field(min_length=MIN_CLASSES)
    configuration: PlanChoiceConfig
    seed: int
    library_version: str
    booster_file: Literal["xgb_plan.json"] = PLAN_BOOSTER_FILE
    booster_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    cross_validation_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    fit_partitions: list[Literal["train"]]
    fit_scenarios: list[str]
    fit_rows_sha256: str

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if any(len(plan) != len(self.output_order) for plan in self.plans):
            raise ValueError("un plan no trae un valor por cada tramo variable")
        if len({tuple(plan) for plan in self.plans}) != len(self.plans):
            raise ValueError("hay planes repetidos")
        if self.plans != sorted(self.plans):
            raise ValueError("los planes no están en el orden de sus duraciones")
        if not all(math.isfinite(value) and value > 0 for plan in self.plans for value in plan):
            raise ValueError("un plan tiene una duración que no es un número positivo")
        if not set(self.used_inputs) <= set(self.input_order):
            raise ValueError("una entrada usada no está en el orden de entradas")
        return self


@dataclass(frozen=True)
class PlanChoicePredictor:
    """El modelo listo para proponer: sus datos y el clasificador cargado."""

    model: PlanChoiceModel
    booster: xgb.Booster

    def predict(self, features: Sequence[float]) -> list[float]:
        """El plan elegido para una demanda, en ``output_order``.

        Recibe todas las entradas del conjunto (``input_order``) y usa solo las del resumen, así
        que tiene la misma interfaz que la mediana y XGBoost de regresión.

        Raises:
            OutputError: si la demanda no trae exactamente las entradas del conjunto, o alguna no
                es un número finito (no se imputa nada).
        """
        if len(features) != len(self.model.input_order):
            raise OutputError(
                f"se esperaban {len(self.model.input_order)} entradas y llegaron {len(features)}",
                "features",
            )
        if not all(math.isfinite(value) for value in features):
            raise OutputError("hay entradas que no son números finitos", "features")
        index = _choose(self.booster, _matrix([features], _columns(self.model)))[0]
        return list(self.model.plans[index])

    def cycle_s(self, greens: Sequence[float]) -> float:
        """El ciclo de una propuesta: los tramos variables y los fijos del caso."""
        return math.fsum(greens) + self.model.fixed_s


@dataclass(frozen=True)
class TrainedPlanChoice:
    """Resultado de entrenar: el modelo, su clasificador, la validación cruzada y el registro."""

    model: PlanChoiceModel
    booster: bytes
    cross_validation: PlanCrossValidation
    record: TrainingRecord

    def predictor(self) -> PlanChoicePredictor:
        """El modelo cargado desde los mismos bytes que se publican."""
        return load_plan_predictor(self.model, self.booster)


@dataclass(frozen=True)
class PublishedPlanChoice:
    """El entrenamiento recién publicado."""

    folder: Path
    manifest: TrainingManifest
    trained: TrainedPlanChoice


@dataclass(frozen=True)
class StoredPlanChoice:
    """Un entrenamiento del clasificador de planes leído y verificado."""

    manifest: TrainingManifest
    model: PlanChoiceModel
    cross_validation: PlanCrossValidation
    record: TrainingRecord
    predictor: PlanChoicePredictor


# --- ayudas ---------------------------------------------------------------------------------------


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


def _digest(fields: Mapping[str, object]) -> str:
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(text.encode("utf-8"))


def _summary_inputs(dataset: Dataset) -> list[str]:
    """Las entradas del resumen de D11 (b); sin ellas este candidato no se entrena (A2)."""
    if len(dataset.input_order) != dataset.vector_inputs + dataset.summary_inputs:
        raise OutputError("el orden de entradas no es el vector y después el resumen", "inputs")
    if dataset.summary_inputs < 1:
        raise OutputError(
            "el conjunto no trae el resumen por tramo: el clasificador de planes no se entrena",
            "summary_inputs",
        )
    return dataset.input_order[dataset.vector_inputs :]


def _columns(model: PlanChoiceModel) -> list[int]:
    position = {name: index for index, name in enumerate(model.input_order)}
    return [position[name] for name in model.used_inputs]


def _matrix(features: Sequence[Sequence[float]], columns: Sequence[int]) -> np.ndarray:
    return np.asarray([[row[index] for index in columns] for row in features], dtype=np.float64)


def _train_rows(dataset: Dataset) -> list[DatasetRow]:
    rows = dataset.rows_of("train")
    if not rows:
        raise OutputError("el conjunto no tiene filas de entrenamiento con referencia", "rows")
    if any(len(row.targets) != len(dataset.output_order) for row in rows):
        raise OutputError("una fila no trae un valor por cada tramo variable", "targets")
    return rows


def training_plans(rows: Sequence[DatasetRow]) -> list[list[float]]:
    """Los planes distintos de las etiquetas de ``rows``, en el orden de sus duraciones (A3)."""
    return [list(plan) for plan in sorted({tuple(row.targets) for row in rows})]


def _fit(
    config: PlanChoiceConfig,
    seed: int,
    features: np.ndarray,
    labels: Sequence[int],
    classes: int,
) -> xgb.Booster:
    data = xgb.DMatrix(features, label=np.asarray(labels, dtype=np.float64), nthread=1)
    return xgb.train(config.params(seed, classes), data, num_boost_round=config.n_estimators)


def _choose(booster: xgb.Booster, features: np.ndarray) -> list[int]:
    """El índice del plan de mayor probabilidad de cada fila; ante un empate, el primero (A7)."""
    probabilities = np.asarray(booster.predict(xgb.DMatrix(features, nthread=1)))
    return [int(np.argmax(row)) for row in probabilities.reshape(features.shape[0], -1)]


def _proposals(
    config: PlanChoiceConfig,
    seed: int,
    fit: Sequence[DatasetRow],
    held_out: Sequence[DatasetRow],
    columns: Sequence[int],
) -> tuple[list[list[float]], int]:
    """Lo que propone una configuración ajustada con ``fit`` para ``held_out``, y cuántos planes
    vio al ajustar. Con un solo plan, lo propone sin ajustar nada (A3)."""
    plans = training_plans(fit)
    if len(plans) < MIN_CLASSES:
        return [list(plans[0]) for _ in held_out], len(plans)
    index = {tuple(plan): position for position, plan in enumerate(plans)}
    booster = _fit(
        config,
        seed,
        _matrix([row.features for row in fit], columns),
        [index[tuple(row.targets)] for row in fit],
        len(plans),
    )
    chosen = _choose(booster, _matrix([row.features for row in held_out], columns))
    return [list(plans[position]) for position in chosen], len(plans)


# --- validación cruzada (A6) ----------------------------------------------------------------------


def _splits(
    rows: Sequence[DatasetRow], fold_of: Mapping[str, int], folds: int
) -> list[tuple[list[DatasetRow], list[DatasetRow]]]:
    return [
        (
            [row for row in rows if fold_of[row.group_id] != fold],
            [row for row in rows if fold_of[row.group_id] == fold],
        )
        for fold in range(folds)
    ]


def _score(
    dataset: Dataset,
    config: PlanChoiceConfig,
    splits: Sequence[tuple[list[DatasetRow], list[DatasetRow]]],
    seed: int,
) -> PlanConfigScore:
    position = {name: index for index, name in enumerate(dataset.input_order)}
    columns = [position[name] for name in _summary_inputs(dataset)]
    scores: list[PlanFoldScore] = []
    all_predictions: list[list[float]] = []
    all_targets: list[list[float]] = []
    for fold, (fit, held_out) in enumerate(splits):
        predictions, classes = _proposals(config, seed, fit, held_out, columns)
        targets = [row.targets for row in held_out]
        scores.append(
            PlanFoldScore(
                fold=fold,
                held_out=[row.scenario_id for row in held_out],
                classes=classes,
                hits=sum(p == t for p, t in zip(predictions, targets, strict=True)),
                mae_s=output_errors(dataset.output_order, predictions, targets),
            )
        )
        all_predictions.extend(predictions)
        all_targets.extend(targets)
    return PlanConfigScore(
        config=config,
        folds=scores,
        hits=sum(score.hits for score in scores),
        rows=len(all_targets),
        cv_mae_s=output_errors(dataset.output_order, all_predictions, all_targets),
    )


def _median_score(
    dataset: Dataset, splits: Sequence[tuple[list[DatasetRow], list[DatasetRow]]]
) -> dict[str, float]:
    predictions: list[list[float]] = []
    targets: list[list[float]] = []
    for fit, held_out in splits:
        medians = [
            float(statistics.median(row.targets[index] for row in fit))
            for index in range(len(dataset.output_order))
        ]
        predictions.extend([medians] * len(held_out))
        targets.extend(row.targets for row in held_out)
    return output_errors(dataset.output_order, predictions, targets)


def choose_plan_configuration(
    scores: Sequence[PlanConfigScore], tie_s: float = TIE_S
) -> tuple[PlanConfigScore, str]:
    """La configuración de A6: el menor error y, a ``tie_s`` o menos de él, la más simple."""
    if not scores:
        raise OutputError("no hay configuraciones que comparar", "configurations")
    best = min(score.cv_mae_s[ALL] for score in scores)
    near = [score for score in scores if score.cv_mae_s[ALL] <= best + tie_s]
    chosen = min(
        near,
        key=lambda score: (
            score.config.max_depth,
            score.config.n_estimators,
            score.cv_mae_s[ALL],
            score.config.config_id,
        ),
    )
    reason = (
        f"menor error de validación cruzada: {best:.3f} s; {len(near)} configuraciones quedan a "
        f"{tie_s} s o menos y gana la más simple (menos profundidad y luego menos rondas), con "
        f"{chosen.cv_mae_s[ALL]:.3f} s y {chosen.hits} de {chosen.rows} planes acertados"
    )
    return chosen, reason


def cross_validate_plans(
    dataset: Dataset,
    grid: Sequence[PlanChoiceConfig] | None = None,
    *,
    seed: int = SEED,
    folds: int = FOLDS,
    tie_s: float = TIE_S,
) -> PlanCrossValidation:
    """Prueba cada configuración en los bloques de entrenamiento y elige una (A6).

    Raises:
        OutputError: si falta el resumen, no hay filas de entrenamiento, las etiquetas tienen un
            solo plan o los bloques no se pueden armar.
    """
    rows = _train_rows(dataset)
    used = _summary_inputs(dataset)
    plans = training_plans(rows)
    if len(plans) < MIN_CLASSES:
        raise OutputError(
            "las etiquetas de entrenamiento tienen un solo plan: el clasificador equivaldría a "
            "la mediana",
            "targets",
        )
    fold_of = assign_folds(dataset, folds, seed)
    splits = _splits(rows, fold_of, folds)
    scores = [
        _score(dataset, config, splits, seed) for config in (grid or plan_configuration_grid())
    ]
    chosen, reason = choose_plan_configuration(scores, tie_s)
    return PlanCrossValidation(
        dataset_id=dataset.dataset_id,
        seed=seed,
        folds=folds,
        tie_s=tie_s,
        fold_of_group=fold_of,
        used_inputs=used,
        plans=plans,
        scores=scores,
        median_cv_mae_s=_median_score(dataset, splits),
        chosen_config_id=chosen.config.config_id,
        reason=reason,
    )


# --- modelo final ---------------------------------------------------------------------------------


def plan_choice_model_id(model: PlanChoiceModel) -> str:
    """El identificador que le corresponde a ``model``: la huella de su contenido."""
    content = model.model_dump(mode="json")
    del content["model_id"], content["schema_version"], content["algorithm"]
    return f"model-xgboost-plan-{_digest(content)[:ID_HASH_CHARS]}"


def _learner_shape(data: bytes, name: str) -> tuple[int, int]:
    """Cuántas clases y cuántas entradas declara el JSON nativo del clasificador."""
    try:
        parsed = json.loads(data)
        params = parsed["learner"]["learner_model_param"]
        return int(params["num_class"]), int(params["num_feature"])
    except (KeyError, TypeError, ValueError) as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el clasificador no declara sus clases y entradas", name
        ) from error


def load_plan_predictor(model: PlanChoiceModel, booster: bytes) -> PlanChoicePredictor:
    """El modelo listo para proponer, desde el JSON nativo del clasificador (nunca pickle).

    Raises:
        TrazabilidadError: INPUT_SCHEMA si el clasificador no es el JSON nativo de XGBoost, o si
            no tiene una clase por plan y una entrada por cada entrada usada.
    """
    raw = native_json(booster, model.booster_file)
    classes, inputs = _learner_shape(booster, model.booster_file)
    if (classes, inputs) != (len(model.plans), len(model.used_inputs)):
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA,
            "el clasificador no tiene una clase por plan y una entrada por cada entrada usada",
            model.booster_file,
        )
    loaded = xgb.Booster(params={"nthread": 1})
    # La firma de la librería declara un PathLike sin tipo; aquí siempre llegan bytes.
    loaded.load_model(raw)  # pyright: ignore[reportUnknownMemberType]
    return PlanChoicePredictor(model, loaded)


def fit_plan_choice(
    dataset: Dataset, cross_validation: PlanCrossValidation, seed: int = SEED
) -> tuple[PlanChoiceModel, bytes]:
    """Ajusta la configuración elegida con **todas** las filas de entrenamiento (D23: nunca con
    validación). Devuelve los datos del modelo y el JSON nativo del clasificador."""
    rows = _train_rows(dataset)
    config = next(
        score.config
        for score in cross_validation.scores
        if score.config.config_id == cross_validation.chosen_config_id
    )
    used = _summary_inputs(dataset)
    plans = training_plans(rows)
    if len(plans) < MIN_CLASSES:
        raise OutputError("las etiquetas de entrenamiento tienen un solo plan", "targets")
    position = {name: index for index, name in enumerate(dataset.input_order)}
    columns = [position[name] for name in used]
    index = {tuple(plan): number for number, plan in enumerate(plans)}
    booster = _fit(
        config,
        seed,
        _matrix([row.features for row in rows], columns),
        [index[tuple(row.targets)] for row in rows],
        len(plans),
    )
    data = bytes(booster.save_raw("json"))
    fields: dict[str, object] = {
        "dataset_id": dataset.dataset_id,
        "case_id": dataset.case_id,
        "case_version": dataset.case_version,
        "split_id": dataset.split_id,
        "input_order": dataset.input_order,
        "used_inputs": used,
        "output_order": dataset.output_order,
        "fixed_s": dataset.fixed_s,
        "plans": plans,
        "configuration": config.model_dump(mode="json"),
        "seed": seed,
        "library_version": xgb.__version__,
        "booster_file": PLAN_BOOSTER_FILE,
        "booster_sha256": sha256_bytes(data),
        "cross_validation_sha256": sha256_bytes(_json_bytes(cross_validation)),
        "fit_partitions": ["train"],
        "fit_scenarios": [row.scenario_id for row in rows],
        "fit_rows_sha256": _digest(
            {"rows": [[row.scenario_id, row.label_id, row.targets] for row in rows]}
        ),
    }
    model_id = f"model-xgboost-plan-{_digest(fields)[:ID_HASH_CHARS]}"
    return PlanChoiceModel.model_validate({"model_id": model_id, **fields}), data


def train_plan_choice(  # noqa: PLR0913  (cada parámetro de A5 y A6 queda a la vista)
    dataset: Dataset,
    environment: Mapping[str, str],
    *,
    grid: Sequence[PlanChoiceConfig] | None = None,
    seed: int = SEED,
    folds: int = FOLDS,
    tie_s: float = TIE_S,
    clock: Callable[[], datetime] = utc_now,
    timer: Callable[[], float] = time.perf_counter,
) -> TrainedPlanChoice:
    """Validación cruzada, elección y modelo final con entrenamiento, y su registro."""
    started, tick = clock(), timer()
    cross_validation = cross_validate_plans(dataset, grid, seed=seed, folds=folds, tie_s=tie_s)
    model, booster = fit_plan_choice(dataset, cross_validation, seed)
    predictor = load_plan_predictor(model, booster)
    rows = dataset.rows_of("train")
    errors = output_errors(
        model.output_order,
        [predictor.predict(row.features) for row in rows],
        [row.targets for row in rows],
    )
    duration = max(0.0, timer() - tick)
    finished = clock()
    stamp = _digest({"model": model.model_id, "at": started.isoformat()})
    record = TrainingRecord(
        training_id=f"training-{stamp[:ID_HASH_CHARS]}",
        model_id=model.model_id,
        dataset_id=dataset.dataset_id,
        algorithm=ALGORITHM,
        configuration=model.configuration.model_dump(mode="json"),
        seed=seed,
        fit_partitions=["train"],
        library_version=model.library_version,
        environment=dict(environment),
        started_at=started,
        finished_at=finished,
        duration_s=duration,
        train_rows=len(rows),
        train_mae_s=errors,
    )
    return TrainedPlanChoice(model, booster, cross_validation, record)


# --- publicar y leer ------------------------------------------------------------------------------


def publish_plan_choice(
    workspace: Path,
    trained: TrainedPlanChoice,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> PublishedPlanChoice:
    """Publica el modelo, su clasificador, la validación cruzada y el registro, en una carpeta
    nueva y de solo lectura.

    Raises:
        DomainError: PATH_NOT_ALLOWED si el caso no sirve como nombre de carpeta; RUN_EXISTS si
            la carpeta ya existe.
    """
    model, record = trained.model, trained.record
    if SAFE_FOLDER.fullmatch(model.case_id) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            "el identificador del caso no sirve como nombre de carpeta",
            "case_id",
        )
    contents = {
        MODEL_FILE: _json_bytes(model),
        TRAINING_FILE: _json_bytes(record),
        CROSS_VALIDATION_FILE: _json_bytes(trained.cross_validation),
        model.booster_file: trained.booster,
    }
    created = clock()
    manifest = TrainingManifest(
        created_at=created,
        training_id=record.training_id,
        model_id=model.model_id,
        dataset_id=model.dataset_id,
        case_id=model.case_id,
        algorithm=ALGORITHM,
        files={name: sha256_bytes(data) for name, data in sorted(contents.items())},
    )
    name = f"{created:%Y%m%dT%H%M%SZ}_{manifest.files[TRAINING_FILE][:SHORT_HASH_CHARS]}"
    folder = workspace / TRAININGS / model.case_id / name
    try:
        publish_files(folder, {**contents, MANIFEST_FILE: _json_bytes(manifest)})
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return PublishedPlanChoice(folder, manifest, trained)


def _read(folder: Path, name: str, manifest: TrainingManifest) -> bytes:
    try:
        with (folder / name).open("rb") as stream:
            data = read_at_most(stream, MAX_FILE_BYTES + 1)
    except OSError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no se puede leer ({type(error).__name__})", name
        ) from error
    if len(data) > MAX_FILE_BYTES:
        raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "es demasiado grande", name)
    if sha256_bytes(data) != manifest.files[name]:
        raise TrazabilidadError(ErrorCode.HASH_MISMATCH, "un archivo fue modificado", name)
    return data


def _parsed[M: FrozenModel](
    folder: Path, name: str, manifest: TrainingManifest, kind: type[M]
) -> M:
    data = _read(folder, name, manifest)
    try:
        return kind.model_validate_json(data)
    except ValidationError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no es válido ({error.error_count()} problemas)", name
        ) from error


def _inconsistent(message: str) -> TrazabilidadError:
    return TrazabilidadError(ErrorCode.INPUT_SCHEMA, message, MANIFEST_FILE)


def read_plan_choice(folder: Path) -> StoredPlanChoice:
    """El entrenamiento de ``folder``, después de verificar la carpeta, las huellas, el manifiesto
    y el clasificador, que se carga desde su JSON nativo (no ejecuta código).

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si hay enlaces; INPUT_SCHEMA si falta algo, no es
            válido o no coincide con su manifiesto; HASH_MISMATCH si un archivo cambió.
    """
    manifest = read_verified(folder, MANIFEST_FILE, TrainingManifest, lambda m: m.files)
    expected = {MODEL_FILE, TRAINING_FILE, CROSS_VALIDATION_FILE, PLAN_BOOSTER_FILE}
    if manifest.algorithm != ALGORITHM or set(manifest.files) != expected:
        raise _inconsistent("el manifiesto no es de un clasificador de planes completo")
    model = _parsed(folder, MODEL_FILE, manifest, PlanChoiceModel)
    record = _parsed(folder, TRAINING_FILE, manifest, TrainingRecord)
    cross_validation = _parsed(folder, CROSS_VALIDATION_FILE, manifest, PlanCrossValidation)
    if plan_choice_model_id(model) != model.model_id:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH, "el modelo no corresponde a su identificador", MODEL_FILE
        )
    booster = _read(folder, model.booster_file, manifest)
    same = (
        model.model_id == manifest.model_id == record.model_id
        and record.training_id == manifest.training_id
        and model.dataset_id
        == manifest.dataset_id
        == record.dataset_id
        == cross_validation.dataset_id
        and record.algorithm == ALGORITHM
        and model.cross_validation_sha256 == manifest.files[CROSS_VALIDATION_FILE]
        and model.booster_sha256 == manifest.files[model.booster_file]
        and model.plans == cross_validation.plans
        and model.used_inputs == cross_validation.used_inputs
    )
    if not same:
        raise _inconsistent("el modelo, su clasificador, su registro y el manifiesto no coinciden")
    return StoredPlanChoice(
        manifest, model, cross_validation, record, load_plan_predictor(model, booster)
    )
