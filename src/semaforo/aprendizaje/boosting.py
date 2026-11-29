"""XGBoost como candidato (DEV16 F3; D14, D15, D16 y D21 de F0; ADR05 y ADR08; QA19).

**Configuraciones (D14).** Doce, fijadas antes de ver un resultado: profundidad 2 o 3; 50, 150 o
300 árboles; y las entradas (a) vector o (a)+(b) vector y resumen (D11). Lo demás es igual en todas:
tasa de aprendizaje 0,05, peso mínimo por hoja 2, sin submuestreo, L2 de 1,0 y pérdida de error
absoluto. Un regresor por tramo variable del caso (D12): el número sale del conjunto, no del código.

**Elección (D15), solo con entrenamiento.** Validación cruzada por familias: las familias de
entrenamiento (también la que quedó sin referencia, para que los bloques sean de familias y no de
filas) se ordenan por la huella de ``<semilla>:<familia>`` y se reparten por turno en 4 bloques. Una
familia nunca está a la vez en el bloque que ajusta y en el que mide. Gana el menor error absoluto
medio de todos los tramos; si otras quedan a 0,5 s o menos, gana la más simple: menos profundidad,
luego menos árboles y luego menos entradas. **La validación no se usa aquí**: queda para F4. La
prueba ni siquiera está en el conjunto.

**Reproducible (D16).** Semilla 16, un hilo, CPU y árboles exactos. Entrenar dos veces da los mismos
archivos, byte a byte. Cada regresor se guarda en el JSON nativo de XGBoost (ADR08), que se carga
sin ejecutar código; nunca pickle.

**Todo se guarda (D21).** ``validacion_cruzada.json`` trae cada configuración con su error por
bloque y por tramo, el reparto de familias, la configuración elegida y su motivo. Trae también el
error de la mediana en los mismos bloques, solo como contexto: **no es un criterio** (la selección
entre la mediana y XGBoost es la de F4, por su desempeño en SUMO).

``publish_xgboost`` publica todo de una vez, sin sobrescribir, en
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
from typing import Literal

import numpy as np
import xgboost as xgb
from pydantic import Field, ValidationError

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
    "CROSS_VALIDATION_FILE",
    "DEPTHS",
    "FOLDS",
    "INPUT_SETS",
    "SEED",
    "TIE_S",
    "TREES",
    "ConfigScore",
    "CrossValidation",
    "FoldScore",
    "PublishedXGBoost",
    "StoredXGBoost",
    "TrainedXGBoost",
    "XGBoostConfig",
    "XGBoostModel",
    "XGBoostPredictor",
    "assign_folds",
    "choose_configuration",
    "configuration_grid",
    "cross_validate",
    "fit_xgboost",
    "load_predictor",
    "native_json",
    "output_errors",
    "publish_xgboost",
    "read_xgboost",
    "train_xgboost",
    "xgboost_model_id",
]

SEED = 16
FOLDS = 4
TIE_S = 0.5
DEPTHS = (2, 3)
TREES = (50, 150, 300)
InputSet = Literal["vector", "vector_summary"]
MAX_DEPTH = 12
MAX_TREES = 2000
INPUT_SETS: tuple[InputSet, ...] = ("vector", "vector_summary")
CROSS_VALIDATION_FILE = "validacion_cruzada.json"
BOOSTER_PREFIX = "xgb_"
SHORT_HASH_CHARS = 8
ID_HASH_CHARS = 16
MAX_FILE_BYTES = 16 * 1024 * 1024


class XGBoostConfig(FrozenModel):
    """Una configuración de D14: lo que cambia entre las 12 y lo que es igual en todas.

    Los topes (DEV17 F5, S2) evitan que una configuración leída de un archivo deje al equipo
    entrenando sin fin; las 12 de D14 quedan muy por debajo y su JSON no cambia.
    """

    config_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    max_depth: int = Field(ge=1, le=MAX_DEPTH)
    n_estimators: int = Field(ge=1, le=MAX_TREES)
    inputs: InputSet
    learning_rate: float = Field(default=0.05, gt=0, le=1)
    min_child_weight: float = Field(default=2.0, ge=0)
    subsample: float = Field(default=1.0, gt=0, le=1)
    colsample_bytree: float = Field(default=1.0, gt=0, le=1)
    reg_lambda: float = Field(default=1.0, ge=0)
    objective: Literal["reg:absoluteerror"] = "reg:absoluteerror"
    tree_method: Literal["exact"] = "exact"

    def params(self, seed: int) -> dict[str, object]:
        """Los parámetros de ``xgboost.train``: un hilo y CPU para que el resultado se repita."""
        return {
            "max_depth": self.max_depth,
            "eta": self.learning_rate,
            "min_child_weight": self.min_child_weight,
            "subsample": self.subsample,
            "colsample_bytree": self.colsample_bytree,
            "lambda": self.reg_lambda,
            "objective": self.objective,
            "tree_method": self.tree_method,
            "seed": seed,
            "nthread": 1,
            "device": "cpu",
            "validate_parameters": True,
        }


def configuration_grid() -> list[XGBoostConfig]:
    """Las 12 configuraciones de D14, siempre en el mismo orden."""
    return [
        XGBoostConfig(
            config_id=f"d{depth}-n{trees:03d}-{inputs}",
            max_depth=depth,
            n_estimators=trees,
            inputs=inputs,
        )
        for inputs in INPUT_SETS
        for depth in DEPTHS
        for trees in TREES
    ]


class FoldScore(FrozenModel):
    """El error de una configuración en un bloque: qué escenarios midió y cuánto erró por tramo."""

    fold: int = Field(ge=0)
    held_out: list[str]
    mae_s: dict[str, float]


class ConfigScore(FrozenModel):
    """Una configuración con su error en cada bloque y en todos juntos."""

    config: XGBoostConfig
    folds: list[FoldScore]
    cv_mae_s: dict[str, float]


class CrossValidation(FrozenModel):
    """Todos los intentos de D15 y la configuración elegida, con su motivo (D21)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    dataset_id: str
    seed: int
    folds: int = Field(ge=2)
    tie_s: float = Field(ge=0)
    fold_of_group: dict[str, int]
    scores: list[ConfigScore]
    median_cv_mae_s: dict[str, float]
    chosen_config_id: str
    reason: str


class XGBoostModel(FrozenModel):
    """Los datos del modelo: qué entradas usa, qué tramos predice y la huella de cada regresor."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    algorithm: Literal["xgboost"] = "xgboost"
    model_id: str
    dataset_id: str
    case_id: str
    case_version: str
    split_id: str
    input_order: list[str]
    used_inputs: list[str]
    output_order: list[str]
    fixed_s: float = Field(ge=0)
    configuration: XGBoostConfig
    seed: int
    library_version: str
    booster_files: dict[str, str]
    booster_sha256: dict[str, str]
    cross_validation_sha256: str
    fit_partitions: list[Literal["train"]]
    fit_scenarios: list[str]
    fit_rows_sha256: str


@dataclass(frozen=True)
class XGBoostPredictor:
    """El modelo listo para proponer: sus datos y un regresor cargado por tramo."""

    model: XGBoostModel
    boosters: tuple[xgb.Booster, ...]

    def predict(self, features: Sequence[float]) -> list[float]:
        """La propuesta para una demanda, en ``output_order``.

        Recibe todas las entradas del conjunto (``input_order``) y usa solo las de su
        configuración, así que la mediana y XGBoost tienen la misma interfaz.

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
        return _predict(self.boosters, _matrix([features], _columns(self.model)))[0]

    def cycle_s(self, greens: Sequence[float]) -> float:
        """El ciclo de una propuesta: los tramos variables y los fijos del caso."""
        return math.fsum(greens) + self.model.fixed_s


@dataclass(frozen=True)
class TrainedXGBoost:
    """Resultado de entrenar: el modelo, sus regresores, la validación cruzada y el registro."""

    model: XGBoostModel
    boosters: dict[str, bytes]
    cross_validation: CrossValidation
    record: TrainingRecord

    def predictor(self) -> XGBoostPredictor:
        """El modelo cargado desde los mismos bytes que se publican."""
        return _load(self.model, self.boosters)


@dataclass(frozen=True)
class PublishedXGBoost:
    """El entrenamiento recién publicado."""

    folder: Path
    manifest: TrainingManifest
    trained: TrainedXGBoost


@dataclass(frozen=True)
class StoredXGBoost:
    """Un entrenamiento de XGBoost leído y verificado."""

    manifest: TrainingManifest
    model: XGBoostModel
    cross_validation: CrossValidation
    record: TrainingRecord
    predictor: XGBoostPredictor


# --- ayudas ---------------------------------------------------------------------------------------


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


def _digest(fields: Mapping[str, object]) -> str:
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(text.encode("utf-8"))


def _used_inputs(dataset: Dataset, inputs: InputSet) -> list[str]:
    if len(dataset.input_order) != dataset.vector_inputs + dataset.summary_inputs:
        raise OutputError("el orden de entradas no es el vector y después el resumen", "inputs")
    if inputs == "vector":
        return dataset.input_order[: dataset.vector_inputs]
    return list(dataset.input_order)


def _columns(model: XGBoostModel) -> list[int]:
    position = {name: index for index, name in enumerate(model.input_order)}
    return [position[name] for name in model.used_inputs]


def _matrix(features: Sequence[Sequence[float]], columns: Sequence[int]) -> np.ndarray:
    return np.asarray([[row[index] for index in columns] for row in features], dtype=np.float64)


def _targets(rows: Sequence[DatasetRow]) -> np.ndarray:
    return np.asarray([row.targets for row in rows], dtype=np.float64)


def _fit(
    config: XGBoostConfig, seed: int, features: np.ndarray, targets: np.ndarray
) -> list[xgb.Booster]:
    params = config.params(seed)
    boosters: list[xgb.Booster] = []
    for output in range(targets.shape[1]):
        data = xgb.DMatrix(features, label=targets[:, output], nthread=1)
        boosters.append(xgb.train(params, data, num_boost_round=config.n_estimators))
    return boosters


def _predict(boosters: Sequence[xgb.Booster], features: np.ndarray) -> list[list[float]]:
    data = xgb.DMatrix(features, nthread=1)
    columns = [booster.predict(data) for booster in boosters]
    return [[float(column[row]) for column in columns] for row in range(features.shape[0])]


def output_errors(
    outputs: Sequence[str],
    predictions: Sequence[Sequence[float]],
    targets: Sequence[Sequence[float]],
) -> dict[str, float]:
    """Error absoluto medio por tramo variable y de todos juntos (``all``), en segundos."""
    if not predictions:
        raise OutputError("no hay filas para medir el error", "rows")
    errors: dict[str, float] = {}
    pooled: list[float] = []
    for index, slot in enumerate(outputs):
        values = [abs(p[index] - t[index]) for p, t in zip(predictions, targets, strict=True)]
        errors[slot] = math.fsum(values) / len(values)
        pooled.extend(values)
    errors[ALL] = math.fsum(pooled) / len(pooled)
    return errors


def _train_rows(dataset: Dataset) -> list[DatasetRow]:
    rows = dataset.rows_of("train")
    if not rows:
        raise OutputError("el conjunto no tiene filas de entrenamiento con referencia", "rows")
    if any(len(row.targets) != len(dataset.output_order) for row in rows):
        raise OutputError("una fila no trae un valor por cada tramo variable", "targets")
    return rows


# --- validación cruzada (D15) ---------------------------------------------------------------------


def assign_folds(dataset: Dataset, folds: int = FOLDS, seed: int = SEED) -> dict[str, int]:
    """El bloque de cada familia de entrenamiento (con referencia o sin ella).

    Las familias se ordenan por la huella de ``<semilla>:<familia>`` y se reparten por turno. No se
    mira ninguna etiqueta: solo los nombres de las familias.

    Raises:
        OutputError: si hay menos familias que bloques o algún bloque queda sin filas que medir.
    """
    groups = {row.group_id for row in dataset.rows_of("train")}
    groups |= {item.group_id for item in dataset.excluded if item.assignment == "train"}
    ordered = sorted(groups, key=lambda group: sha256_bytes(f"{seed}:{group}".encode()))
    if len(ordered) < folds:
        raise OutputError(f"hay {len(ordered)} familias y se piden {folds} bloques", "folds")
    fold_of = {group: index % folds for index, group in enumerate(ordered)}
    measured = {fold_of[row.group_id] for row in dataset.rows_of("train")}
    if measured != set(range(folds)):
        raise OutputError("algún bloque no tiene filas con referencia para medir", "folds")
    return dict(sorted(fold_of.items()))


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
    config: XGBoostConfig,
    splits: Sequence[tuple[list[DatasetRow], list[DatasetRow]]],
    seed: int,
) -> ConfigScore:
    position = {name: index for index, name in enumerate(dataset.input_order)}
    columns = [position[name] for name in _used_inputs(dataset, config.inputs)]
    scores: list[FoldScore] = []
    all_predictions: list[list[float]] = []
    all_targets: list[list[float]] = []
    for fold, (fit, held_out) in enumerate(splits):
        boosters = _fit(config, seed, _matrix([r.features for r in fit], columns), _targets(fit))
        predictions = _predict(boosters, _matrix([r.features for r in held_out], columns))
        targets = [row.targets for row in held_out]
        scores.append(
            FoldScore(
                fold=fold,
                held_out=[row.scenario_id for row in held_out],
                mae_s=output_errors(dataset.output_order, predictions, targets),
            )
        )
        all_predictions.extend(predictions)
        all_targets.extend(targets)
    return ConfigScore(
        config=config,
        folds=scores,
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


def choose_configuration(
    scores: Sequence[ConfigScore], tie_s: float = TIE_S
) -> tuple[ConfigScore, str]:
    """La configuración de D15: el menor error y, a ``tie_s`` o menos de él, la más simple."""
    if not scores:
        raise OutputError("no hay configuraciones que comparar", "configurations")
    best = min(score.cv_mae_s[ALL] for score in scores)
    near = [score for score in scores if score.cv_mae_s[ALL] <= best + tie_s]
    chosen = min(
        near,
        key=lambda score: (
            score.config.max_depth,
            score.config.n_estimators,
            INPUT_SETS.index(score.config.inputs),
            score.cv_mae_s[ALL],
            score.config.config_id,
        ),
    )
    reason = (
        f"menor error de validación cruzada: {best:.3f} s; {len(near)} configuraciones quedan a "
        f"{tie_s} s o menos y gana la más simple (menos profundidad, luego menos árboles y luego "
        f"menos entradas), con {chosen.cv_mae_s[ALL]:.3f} s"
    )
    return chosen, reason


def cross_validate(
    dataset: Dataset,
    grid: Sequence[XGBoostConfig] | None = None,
    *,
    seed: int = SEED,
    folds: int = FOLDS,
    tie_s: float = TIE_S,
) -> CrossValidation:
    """Prueba cada configuración en los bloques de entrenamiento y elige una (D15)."""
    rows = _train_rows(dataset)
    fold_of = assign_folds(dataset, folds, seed)
    splits = _splits(rows, fold_of, folds)
    scores = [_score(dataset, config, splits, seed) for config in (grid or configuration_grid())]
    chosen, reason = choose_configuration(scores, tie_s)
    return CrossValidation(
        dataset_id=dataset.dataset_id,
        seed=seed,
        folds=folds,
        tie_s=tie_s,
        fold_of_group=fold_of,
        scores=scores,
        median_cv_mae_s=_median_score(dataset, splits),
        chosen_config_id=chosen.config.config_id,
        reason=reason,
    )


# --- modelo final ---------------------------------------------------------------------------------


def _booster_file(slot: str) -> str:
    if SAFE_FOLDER.fullmatch(slot) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED, f"el tramo «{slot}» no sirve como nombre de archivo", slot
        )
    return f"{BOOSTER_PREFIX}{slot}.json"


def native_json(data: bytes, name: str) -> bytearray:
    """Los bytes de un regresor (o del clasificador de planes), solo si son el JSON nativo de
    XGBoost (ADR08).

    ``load_model`` también aceptaría el formato binario antiguo o UBJ. Aquí se exige JSON: un
    objeto con ``learner`` y ``version``. Ningún formato ejecuta código, pero así solo entra el
    formato que se publicó.
    """
    try:
        parsed: object = json.loads(data)
    except (UnicodeDecodeError, ValueError) as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el regresor no es JSON nativo de XGBoost", name
        ) from error
    if not isinstance(parsed, dict) or not {"learner", "version"} <= set(parsed):  # pyright: ignore[reportUnknownArgumentType]
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el regresor no es JSON nativo de XGBoost", name
        )
    return bytearray(data)


def xgboost_model_id(model: XGBoostModel) -> str:
    """El identificador que le corresponde a ``model``: la huella de su contenido."""
    content = model.model_dump(mode="json")
    del content["model_id"], content["schema_version"], content["algorithm"]
    return f"model-xgboost-{_digest(content)[:ID_HASH_CHARS]}"


def load_predictor(model: XGBoostModel, boosters: Mapping[str, bytes]) -> XGBoostPredictor:
    """El modelo listo para proponer, desde el JSON nativo de cada regresor (nunca pickle).

    Raises:
        TrazabilidadError: INPUT_SCHEMA si un regresor no es el JSON nativo de XGBoost.
    """
    return _load(model, boosters)


def _load(model: XGBoostModel, boosters: Mapping[str, bytes]) -> XGBoostPredictor:
    loaded: list[xgb.Booster] = []
    for slot in model.output_order:
        name = model.booster_files[slot]
        raw = native_json(boosters[name], name)
        booster = xgb.Booster(params={"nthread": 1})
        # La firma de la librería declara un PathLike sin tipo; aquí siempre llegan bytes.
        booster.load_model(raw)  # pyright: ignore[reportUnknownMemberType]
        loaded.append(booster)
    return XGBoostPredictor(model, tuple(loaded))


def fit_xgboost(
    dataset: Dataset, cross_validation: CrossValidation, seed: int = SEED
) -> tuple[XGBoostModel, dict[str, bytes]]:
    """Ajusta la configuración elegida con **todas** las filas de entrenamiento (D23: nunca con
    validación). Devuelve los datos del modelo y el JSON nativo de cada regresor."""
    rows = _train_rows(dataset)
    config = next(
        score.config
        for score in cross_validation.scores
        if score.config.config_id == cross_validation.chosen_config_id
    )
    used = _used_inputs(dataset, config.inputs)
    position = {name: index for index, name in enumerate(dataset.input_order)}
    columns = [position[name] for name in used]
    fitted = _fit(config, seed, _matrix([r.features for r in rows], columns), _targets(rows))
    files = {slot: _booster_file(slot) for slot in dataset.output_order}
    boosters = {
        files[slot]: bytes(booster.save_raw("json"))
        for slot, booster in zip(dataset.output_order, fitted, strict=True)
    }
    fields: dict[str, object] = {
        "dataset_id": dataset.dataset_id,
        "case_id": dataset.case_id,
        "case_version": dataset.case_version,
        "split_id": dataset.split_id,
        "input_order": dataset.input_order,
        "used_inputs": used,
        "output_order": dataset.output_order,
        "fixed_s": dataset.fixed_s,
        "configuration": config.model_dump(mode="json"),
        "seed": seed,
        "library_version": xgb.__version__,
        "booster_files": files,
        "booster_sha256": {slot: sha256_bytes(boosters[files[slot]]) for slot in files},
        "cross_validation_sha256": sha256_bytes(_json_bytes(cross_validation)),
        "fit_partitions": ["train"],
        "fit_scenarios": [row.scenario_id for row in rows],
        "fit_rows_sha256": _digest(
            {"rows": [[row.scenario_id, row.label_id, row.targets] for row in rows]}
        ),
    }
    model_id = f"model-xgboost-{_digest(fields)[:ID_HASH_CHARS]}"
    return XGBoostModel.model_validate({"model_id": model_id, **fields}), boosters


def train_xgboost(  # noqa: PLR0913  (cada parámetro de D15 y D16 queda a la vista)
    dataset: Dataset,
    environment: Mapping[str, str],
    *,
    grid: Sequence[XGBoostConfig] | None = None,
    seed: int = SEED,
    folds: int = FOLDS,
    tie_s: float = TIE_S,
    clock: Callable[[], datetime] = utc_now,
    timer: Callable[[], float] = time.perf_counter,
) -> TrainedXGBoost:
    """Validación cruzada, elección y modelo final con entrenamiento, y su registro."""
    started, tick = clock(), timer()
    cross_validation = cross_validate(dataset, grid, seed=seed, folds=folds, tie_s=tie_s)
    model, boosters = fit_xgboost(dataset, cross_validation, seed)
    predictor = _load(model, boosters)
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
        algorithm="xgboost",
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
    return TrainedXGBoost(model, boosters, cross_validation, record)


# --- publicar y leer ------------------------------------------------------------------------------


def publish_xgboost(
    workspace: Path,
    trained: TrainedXGBoost,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> PublishedXGBoost:
    """Publica el modelo, sus regresores, la validación cruzada y el registro, en una carpeta nueva
    y de solo lectura.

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
        **trained.boosters,
    }
    created = clock()
    manifest = TrainingManifest(
        created_at=created,
        training_id=record.training_id,
        model_id=model.model_id,
        dataset_id=model.dataset_id,
        case_id=model.case_id,
        algorithm="xgboost",
        files={name: sha256_bytes(data) for name, data in sorted(contents.items())},
    )
    name = f"{created:%Y%m%dT%H%M%SZ}_{manifest.files[TRAINING_FILE][:SHORT_HASH_CHARS]}"
    folder = workspace / TRAININGS / model.case_id / name
    try:
        publish_files(folder, {**contents, MANIFEST_FILE: _json_bytes(manifest)})
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return PublishedXGBoost(folder, manifest, trained)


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


def read_xgboost(folder: Path) -> StoredXGBoost:
    """El entrenamiento de ``folder``, después de verificar la carpeta, las huellas, el manifiesto
    y cada regresor. Los regresores se cargan desde su JSON nativo, que no ejecuta código.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si hay enlaces; INPUT_SCHEMA si falta algo, no es
            válido o no coincide con su manifiesto; HASH_MISMATCH si un archivo cambió.
    """
    manifest = read_verified(folder, MANIFEST_FILE, TrainingManifest, lambda m: m.files)
    required = {MODEL_FILE, TRAINING_FILE, CROSS_VALIDATION_FILE}
    if manifest.algorithm != "xgboost" or not required <= set(manifest.files):
        raise _inconsistent("el manifiesto no es de un entrenamiento de XGBoost completo")
    model = _parsed(folder, MODEL_FILE, manifest, XGBoostModel)
    record = _parsed(folder, TRAINING_FILE, manifest, TrainingRecord)
    cross_validation = _parsed(folder, CROSS_VALIDATION_FILE, manifest, CrossValidation)
    if xgboost_model_id(model) != model.model_id:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH, "el modelo no corresponde a su identificador", MODEL_FILE
        )
    if set(manifest.files) != required | set(model.booster_files.values()) or set(
        model.booster_files
    ) != set(model.output_order):
        raise _inconsistent("los regresores no coinciden con el manifiesto o con los tramos")
    boosters = {name: _read(folder, name, manifest) for name in model.booster_files.values()}
    same = (
        model.model_id == manifest.model_id == record.model_id
        and record.training_id == manifest.training_id
        and model.dataset_id
        == manifest.dataset_id
        == record.dataset_id
        == cross_validation.dataset_id
        and record.algorithm == "xgboost"
        and model.cross_validation_sha256 == manifest.files[CROSS_VALIDATION_FILE]
        and all(
            model.booster_sha256[slot] == manifest.files[file]
            for slot, file in model.booster_files.items()
        )
    )
    if not same:
        raise _inconsistent("el modelo, sus regresores, su registro y el manifiesto no coinciden")
    return StoredXGBoost(manifest, model, cross_validation, record, _load(model, boosters))
