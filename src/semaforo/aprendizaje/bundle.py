"""Paquete del modelo (DEV17 F1 y F2; HU09, HU10, HU14, QA20 y QA29; ADR08).

Un paquete junta en una carpeta, de solo lectura, lo que hace falta para proponer tiempos sin SUMO:
``<datos>/derivados/paquetes/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/`` con

- ``model_manifest.json``: el contrato ``model_manifest`` (``schemas/``). Su ``model_id`` es el
  identificador del **paquete** (``bundle-…``), la huella de su contenido. La mediana y XGBoost de
  regresión se arman en la versión 1.0.0, sin cambios; el clasificador que elige un plan completo
  (``xgboost_plan_choice``, ADR13) exige la 1.1.0, la única que lo admite;
- ``dominio.json`` (ver abajo);
- los archivos del modelo, copiados **byte a byte** de su entrenamiento: ``modelo.json`` y, para
  XGBoost, un ``xgb_<tramo>.json`` por tramo (o ``xgb_plan.json`` para el clasificador) en el JSON
  nativo de la librería (nunca pickle);
- ``manifiesto.json``: la huella de cada archivo (DEV08), la huella del paquete completo y quién lo
  armó y cuándo. Es lo único que cambia si se arma dos veces.

Armar dos veces el mismo paquete da los mismos bytes en todo lo demás (D16 de DEV16). El entorno del
contrato es el del **entrenamiento**, no el de quien arma el paquete: así el identificador no
depende del equipo.

Al **abrir** un paquete se comprueba todo y lo primero que no cuadra lo rechaza:

- carpeta, enlaces, archivos de más o de menos y huellas (``read_verified``): ``HASH_MISMATCH``,
  ``PATH_NOT_ALLOWED`` o ``INPUT_SCHEMA``;
- los identificadores del modelo y del paquete, recalculados desde el contenido: ``HASH_MISMATCH``;
- que el paquete sea del caso vigente: versión, reglas, límites y orden de entradas y salidas
  (``MODEL_INCOMPATIBLE``);
- los regresores y el clasificador, solo si son JSON nativo; un pickle no se carga y no se
  ejecuta.

**Congelar** (D3 de F0) publica un paquete nuevo con ``status = frozen`` y los mismos archivos del
modelo. Solo se admite con el protocolo del conjunto **congelado** (``PROTOCOL_NOT_FROZEN`` si no):
el modelo se congela después del protocolo y antes de abrir la prueba (ADR07).

El dominio:

- ``dominio.json``: qué demandas conoce el modelo (D1 de F0):
- ``dominio.json``: qué demandas conoce el modelo (D1 de F0):

  - los **límites del caso** por movimiento, copiados de ``case.json``. Una demanda fuera de ellos
    se rechaza (``OUT_OF_DOMAIN``);
  - lo **aprendido**: el mínimo y el máximo de cada entrada en las filas de **entrenamiento**
    (nunca validación ni prueba, QA15). Fuera de eso la demanda **no se rechaza**: recibe su
    propuesta con un aviso que nombra las entradas, porque ahí el modelo extrapola.

Una demanda que no es válida (falta o sobra un movimiento, una composición que no suma 1) se
rechaza con ``INPUT_SCHEMA``, igual que al armar el conjunto (``features.demand_inputs``). Un
dominio de otro caso u otro orden de entradas da ``MODEL_INCOMPATIBLE``.

No depende de SUMO: la consulta (DEV18) lo usa sin el adaptador de simulación.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, ValidationError, model_validator

from semaforo.aprendizaje.boosting import (
    StoredXGBoost,
    XGBoostModel,
    XGBoostPredictor,
    load_predictor,
    xgboost_model_id,
)
from semaforo.aprendizaje.dataset_format import Dataset
from semaforo.aprendizaje.features import demand_inputs, input_order, output_order
from semaforo.aprendizaje.plan_choice import (
    PlanChoiceModel,
    PlanChoicePredictor,
    load_plan_predictor,
    plan_choice_model_id,
)
from semaforo.aprendizaje.train import (
    MANIFEST_FILE,
    MODEL_FILE,
    MedianModel,
    StoredTraining,
    TrainingRecord,
    median_model_id,
)
from semaforo.aprendizaje.trainings import read_any_training
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.case_rules import EPSILON
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import prepare
from semaforo.dominio.protocol import Protocol
from semaforo.dominio.scenario import DemandRow
from semaforo.trazabilidad.fs import publish_files, read_at_most
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "BUNDLES",
    "DOMAIN_FILE",
    "MODEL_MANIFEST_FILE",
    "Bundle",
    "BundleArtifact",
    "BundleManifest",
    "DemandCheck",
    "InputRange",
    "ModelDomain",
    "ModelManifest",
    "MovementLimit",
    "OutsideInput",
    "Predictor",
    "PublishedBundle",
    "StoredBundle",
    "build_bundle",
    "build_domain",
    "check_compatible",
    "check_demand",
    "freeze_bundle",
    "publish_bundle",
    "read_bundle",
]

ManifestAlgorithm = Literal["median", "xgboost_per_output", "xgboost_plan_choice"]
ContractVersion = Literal["1.0.0", "1.1.0"]
BUNDLES = "derivados/paquetes"
MODEL_MANIFEST_FILE = "model_manifest.json"
DOMAIN_FILE = "dominio.json"
SHORT_HASH_CHARS = 8
ID_HASH_CHARS = 16
MAX_FILE_BYTES = 16 * 1024 * 1024
TRAINING_ALGORITHMS: dict[str, ManifestAlgorithm] = {
    "median": "median",
    "xgboost": "xgboost_per_output",
    "xgboost_plan": "xgboost_plan_choice",
}
# La versión del contrato con la que se arma cada algoritmo: la 1.1.0 solo hace falta para el
# clasificador de planes (ADR13); la mediana y XGBoost de regresión siguen con los mismos bytes.
CONTRACT_OF: dict[ManifestAlgorithm, ContractVersion] = {
    "median": "1.0.0",
    "xgboost_per_output": "1.0.0",
    "xgboost_plan_choice": "1.1.0",
}
BUNDLE_PREFIX: dict[ManifestAlgorithm, str] = {
    "median": "median",
    "xgboost_per_output": "xgboost",
    "xgboost_plan_choice": "xgboost-plan",
}
type ModelData = MedianModel | XGBoostModel | PlanChoiceModel


# --- contrato model_manifest v1.0.0 --------------------------------------------------------------


class BundleArtifact(FrozenModel):
    """Un archivo del paquete con su huella (``Artifact`` del contrato)."""

    artifact_id: str
    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ModelManifest(FrozenModel):
    """El contrato ``model_manifest``, tal como está en ``schemas/``: la 1.0.0 y la 1.1.0, que
    solo agrega el algoritmo ``xgboost_plan_choice`` (ADR13)."""

    schema_version: ContractVersion = "1.0.0"
    model_id: str
    status: Literal["draft", "frozen"]
    case_id: str
    case_version: str
    algorithm: ManifestAlgorithm
    feature_order: list[str] = Field(min_length=1)
    variable_slot_order: list[str] = Field(min_length=1)
    rules_version: str
    split_id: str
    dataset_id: str
    training_run_id: str
    training_partitions: list[Literal["train", "validation"]] = Field(min_length=1)
    artifacts: list[BundleArtifact]
    environment: dict[str, str]

    @model_validator(mode="after")
    def _ready(self) -> Self:
        if self.algorithm == "xgboost_plan_choice" and self.schema_version != "1.1.0":
            raise ValueError("xgboost_plan_choice solo existe desde la versión 1.1.0 del contrato")
        if self.status == "frozen" and not self.artifacts:
            raise ValueError("un modelo congelado necesita sus archivos")
        if len(set(self.feature_order)) != len(self.feature_order):
            raise ValueError("hay entradas repetidas en feature_order")
        if len(set(self.variable_slot_order)) != len(self.variable_slot_order):
            raise ValueError("hay tramos repetidos en variable_slot_order")
        if len({a.path for a in self.artifacts}) != len(self.artifacts):
            raise ValueError("hay archivos repetidos en artifacts")
        return self


# --- dominio --------------------------------------------------------------------------------------


class MovementLimit(FrozenModel):
    """Los límites de flujo de un movimiento, copiados del caso."""

    movement_id: str
    min_vph: float = Field(ge=0)
    max_vph: float = Field(ge=0)


class InputRange(FrozenModel):
    """El menor y el mayor valor de una entrada en las filas de entrenamiento."""

    name: str
    min: float
    max: float


class ModelDomain(FrozenModel):
    """``dominio.json``: los límites del caso y lo que el modelo vio al aprender."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: str
    case_version: str
    dataset_id: str
    learned_from: Literal["train"] = "train"
    learned_rows: int = Field(ge=1)
    case_limits: list[MovementLimit] = Field(min_length=1)
    learned: list[InputRange] = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if len({limit.movement_id for limit in self.case_limits}) != len(self.case_limits):
            raise ValueError("hay movimientos repetidos en case_limits")
        if len({item.name for item in self.learned}) != len(self.learned):
            raise ValueError("hay entradas repetidas en learned")
        for limit in self.case_limits:
            if limit.min_vph > limit.max_vph:
                raise ValueError(f"«{limit.movement_id}»: el mínimo supera al máximo")
        for item in self.learned:
            if item.min > item.max:
                raise ValueError(f"«{item.name}»: el mínimo supera al máximo")
        return self


def _incompatible(message: str, field: str | None = None) -> DomainError:
    return DomainError(ErrorCode.MODEL_INCOMPATIBLE, message, field)


def _case_limits(case: Case) -> list[MovementLimit]:
    return [
        MovementLimit(
            movement_id=movement.id,
            min_vph=movement.flow_domain_vph.min,
            max_vph=movement.flow_domain_vph.max,
        )
        for movement in case.movements
    ]


def build_domain(case: Case, dataset: Dataset) -> ModelDomain:
    """El dominio de un modelo entrenado con ``dataset``: solo sus filas de entrenamiento.

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE`` si el conjunto es de otro caso o tiene otro orden de
            entradas o de salidas; ``INPUT_SCHEMA`` si no tiene filas de entrenamiento.
    """
    if (dataset.case_id, dataset.case_version) != (case.case_id, case.case_version):
        raise _incompatible(
            f"el conjunto es del caso {dataset.case_id} {dataset.case_version}, "
            f"no de {case.case_id} {case.case_version}",
            "case",
        )
    names = input_order(case)
    if dataset.input_order != names:
        raise _incompatible("el conjunto no tiene el orden de entradas del caso", "input_order")
    if dataset.output_order != output_order(case):
        raise _incompatible("el conjunto no tiene el orden de salidas del caso", "output_order")
    train = [row.features for row in dataset.rows if row.assignment == "train"]
    if not train:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el conjunto no tiene filas de entrenamiento")
    learned = [
        InputRange(name=name, min=min(row[i] for row in train), max=max(row[i] for row in train))
        for i, name in enumerate(names)
    ]
    return ModelDomain(
        case_id=case.case_id,
        case_version=case.case_version,
        dataset_id=dataset.dataset_id,
        learned_rows=len(train),
        case_limits=_case_limits(case),
        learned=learned,
    )


def check_compatible(domain: ModelDomain, case: Case) -> None:
    """Exige que el dominio sea de este caso: versión, límites y orden de entradas.

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE``, con lo primero que no coincide.
    """
    if (domain.case_id, domain.case_version) != (case.case_id, case.case_version):
        raise _incompatible(
            f"el modelo es del caso {domain.case_id} {domain.case_version}, "
            f"no de {case.case_id} {case.case_version}",
            "case",
        )
    if domain.case_limits != _case_limits(case):
        raise _incompatible("los límites de flujo del modelo no son los del caso", "case_limits")
    if [item.name for item in domain.learned] != input_order(case):
        raise _incompatible("el modelo no tiene el orden de entradas del caso", "learned")


@dataclass(frozen=True)
class OutsideInput:
    """Una entrada fuera de lo que el modelo vio al aprender."""

    name: str
    value: float
    min: float
    max: float


@dataclass(frozen=True)
class DemandCheck:
    """Una demanda aceptada: sus entradas y las que quedan fuera de lo aprendido."""

    inputs: list[float]
    outside: list[OutsideInput]

    @property
    def learned(self) -> bool:
        """Verdadero si todas las entradas están dentro de lo que el modelo vio al aprender."""
        return not self.outside

    def warning(self) -> str | None:
        """El aviso para la respuesta, o ``None`` si no hace falta."""
        if not self.outside:
            return None
        names = ", ".join(item.name for item in self.outside)
        return (
            "la demanda está fuera de lo que el modelo vio al aprender en "
            f"{len(self.outside)} entrada(s): {names}. La propuesta es menos confiable"
        )


def check_demand(case: Case, domain: ModelDomain, demand: Sequence[DemandRow]) -> DemandCheck:
    """Comprueba una demanda contra el caso y el dominio del modelo (D1 de F0).

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE`` si el dominio es de otro caso; ``INPUT_SCHEMA`` si la
            demanda no es válida (``features.FeatureError``); ``OUT_OF_DOMAIN`` si un flujo queda
            fuera de los límites del caso.
    """
    check_compatible(domain, case)
    inputs = demand_inputs(case, demand)
    flows = {row.movement_id: row.flow_vph for row in demand}
    for limit in domain.case_limits:
        flow = flows[limit.movement_id]
        if flow < limit.min_vph - EPSILON or flow > limit.max_vph + EPSILON:
            raise DomainError(
                ErrorCode.OUT_OF_DOMAIN,
                f"el flujo {flow} veh/h de «{limit.movement_id}» queda fuera de los límites del "
                f"caso: de {limit.min_vph} a {limit.max_vph} veh/h",
                f"demand.{limit.movement_id}.flow_vph",
            )
    outside = [
        OutsideInput(name=item.name, value=value, min=item.min, max=item.max)
        for item, value in zip(domain.learned, inputs, strict=True)
        if value < item.min - EPSILON or value > item.max + EPSILON
    ]
    return DemandCheck(inputs=inputs, outside=outside)


# --- el paquete -----------------------------------------------------------------------------------


type Predictor = MedianModel | XGBoostPredictor | PlanChoicePredictor


class BundleManifest(FrozenModel):
    """``manifiesto.json`` del paquete: huellas, huella del paquete y quién lo armó y cuándo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    bundle_id: str
    status: Literal["draft", "frozen"]
    case_id: str
    algorithm: ManifestAlgorithm
    package_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    packaged_by: dict[str, str]
    files: dict[str, str]


@dataclass(frozen=True)
class Bundle:
    """Un paquete armado y sin publicar: su contrato, su dominio y los archivos del modelo."""

    manifest: ModelManifest
    domain: ModelDomain
    model_files: dict[str, bytes]

    def contents(self) -> dict[str, bytes]:
        """Todos los archivos del paquete menos ``manifiesto.json``."""
        return {
            MODEL_MANIFEST_FILE: _json_bytes(self.manifest),
            DOMAIN_FILE: _json_bytes(self.domain),
            **self.model_files,
        }


@dataclass(frozen=True)
class PublishedBundle:
    """El paquete recién publicado."""

    folder: Path
    manifest: BundleManifest
    bundle: Bundle


@dataclass(frozen=True)
class StoredBundle:
    """Un paquete abierto y verificado contra el caso vigente, listo para proponer."""

    folder: Path
    manifest: BundleManifest
    bundle: Bundle
    model: ModelData
    predictor: Predictor

    def check(self, case: Case, demand: Sequence[DemandRow]) -> DemandCheck:
        """Comprueba una demanda contra el caso y el dominio del paquete (D1 de F0)."""
        return check_demand(case, self.bundle.domain, demand)

    def predict(self, features: Sequence[float]) -> list[float]:
        """Los verdes que propone el modelo, en el orden de ``variable_slot_order``."""
        return self.predictor.predict(features)


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


def _digest(fields: Mapping[str, object]) -> str:
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(text.encode("utf-8"))


def _package_sha256(files: Mapping[str, str]) -> str:
    """La huella del paquete completo: la de la lista ordenada de sus archivos y sus huellas."""
    return _digest({"files": dict(sorted(files.items()))})


def _bundle_id(manifest: ModelManifest) -> str:
    content = manifest.model_dump(mode="json")
    del content["model_id"], content["schema_version"]
    prefix = BUNDLE_PREFIX[manifest.algorithm]
    return f"bundle-{prefix}-{_digest(content)[:ID_HASH_CHARS]}"


def _assemble(
    base: ModelManifest,
    domain: ModelDomain,
    model_files: Mapping[str, bytes],
    status: Literal["draft", "frozen"],
) -> Bundle:
    """Arma el contrato con sus archivos y su identificador, a partir de ``base``."""
    files = {DOMAIN_FILE: _json_bytes(domain), **model_files}
    artifacts = [
        BundleArtifact(artifact_id=Path(name).stem, path=name, sha256=sha256_bytes(data))
        for name, data in sorted(files.items())
    ]
    draft = base.model_copy(update={"status": status, "artifacts": artifacts})
    manifest = ModelManifest.model_validate({**draft.model_dump(), "model_id": _bundle_id(draft)})
    return Bundle(manifest, domain, dict(model_files))


def _read_file(folder: Path, name: str, expected: str) -> bytes:
    """Un archivo de ``folder`` con tope de bytes y la huella esperada."""
    try:
        with (folder / name).open("rb") as stream:
            data = read_at_most(stream, MAX_FILE_BYTES + 1)
    except OSError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no se puede leer ({type(error).__name__})", name
        ) from error
    if len(data) > MAX_FILE_BYTES:
        raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "es demasiado grande", name)
    if sha256_bytes(data) != expected:
        raise TrazabilidadError(ErrorCode.HASH_MISMATCH, "un archivo fue modificado", name)
    return data


def _trained(folder: Path) -> tuple[ModelData, TrainingRecord, dict[str, bytes]]:
    """El modelo de un entrenamiento publicado, su registro y sus archivos, ya verificados."""
    stored = read_any_training(folder)
    if isinstance(stored, StoredTraining):
        names = [MODEL_FILE]
    elif isinstance(stored, StoredXGBoost):
        names = [MODEL_FILE, *sorted(stored.model.booster_files.values())]
    else:
        names = [MODEL_FILE, stored.model.booster_file]
    hashes = stored.manifest.files
    files = {name: _read_file(folder, name, hashes[name]) for name in names}
    return stored.model, stored.record, files


def _check_case(case: Case, order: AdjustOrder | None, model: ModelData, rules: str) -> None:
    """Exige que el modelo sea del caso vigente (``MODEL_INCOMPATIBLE`` si no).

    Las reglas incluyen el orden de ajuste del caso (I3 de DEV17): un paquete armado con otro orden,
    o sin el orden que el caso tiene, no se abre.
    """
    if (model.case_id, model.case_version) != (case.case_id, case.case_version):
        raise _incompatible(
            f"el modelo es del caso {model.case_id} {model.case_version}, "
            f"no de {case.case_id} {case.case_version}",
            "case",
        )
    if model.input_order != input_order(case):
        raise _incompatible("el modelo no tiene el orden de entradas del caso", "feature_order")
    if model.output_order != output_order(case):
        raise _incompatible(
            "el modelo no tiene el orden de salidas del caso", "variable_slot_order"
        )
    if rules != prepare(case, order).rules_version:
        raise _incompatible(
            "el modelo es de otras reglas de tiempos o de otro orden de ajuste", "rules_version"
        )


def build_bundle(
    case: Case, dataset: Dataset, training_folder: Path, order: AdjustOrder | None = None
) -> Bundle:
    """Arma el paquete (``draft``) del entrenamiento publicado en ``training_folder``.

    ``order`` es el orden de ajuste del caso; la versión de las reglas del paquete lo incluye.

    Raises:
        TrazabilidadError: si el entrenamiento no pasa su propia verificación.
        DomainError: ``MODEL_INCOMPATIBLE`` si el entrenamiento, el conjunto y el caso no son los
            mismos; ``INPUT_SCHEMA`` si el conjunto no tiene filas de entrenamiento.
    """
    model, record, files = _trained(training_folder)
    if model.dataset_id != dataset.dataset_id:
        raise _incompatible("el modelo no se entrenó con este conjunto", "dataset_id")
    rules = prepare(case, order).rules_version
    _check_case(case, order, model, rules)
    domain = build_domain(case, dataset)
    environment = dict(record.environment)
    if isinstance(model, XGBoostModel | PlanChoiceModel):
        environment["xgboost"] = model.library_version
    algorithm = TRAINING_ALGORITHMS[model.algorithm]
    base = ModelManifest(
        schema_version=CONTRACT_OF[algorithm],
        model_id="pendiente",
        status="draft",
        case_id=case.case_id,
        case_version=case.case_version,
        algorithm=algorithm,
        feature_order=model.input_order,
        variable_slot_order=model.output_order,
        rules_version=rules,
        split_id=model.split_id,
        dataset_id=model.dataset_id,
        training_run_id=record.training_id,
        training_partitions=list(model.fit_partitions),
        artifacts=[],
        environment=environment,
    )
    return _assemble(base, domain, files, "draft")


def freeze_bundle(stored: StoredBundle, dataset: Dataset, protocol: Protocol) -> Bundle:
    """El mismo paquete con ``status = frozen`` (D3 de F0; ADR07).

    Raises:
        DomainError: ``PROTOCOL_NOT_FROZEN`` si el protocolo del conjunto no está congelado;
            ``MODEL_INCOMPATIBLE`` si el conjunto o el protocolo no son los del paquete;
            ``INPUT_SCHEMA`` si el paquete ya está congelado.
    """
    manifest = stored.bundle.manifest
    if manifest.status == "frozen":
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el paquete ya está congelado", "status")
    if dataset.dataset_id != manifest.dataset_id:
        raise _incompatible("el conjunto no es el del paquete", "dataset_id")
    if protocol.protocol_id != dataset.protocol_id:
        raise _incompatible("el protocolo no es el del conjunto", "protocol_id")
    if protocol.status != "frozen":
        raise DomainError(
            ErrorCode.PROTOCOL_NOT_FROZEN,
            f"el protocolo {protocol.protocol_id} no está congelado: el modelo se congela después",
            "protocol",
        )
    return _assemble(manifest, stored.bundle.domain, stored.bundle.model_files, "frozen")


def publish_bundle(
    workspace: Path,
    bundle: Bundle,
    packaged_by: Mapping[str, str],
    *,
    clock: Callable[[], datetime] = utc_now,
) -> PublishedBundle:
    """Publica el paquete en una carpeta nueva y de solo lectura.

    Raises:
        DomainError: PATH_NOT_ALLOWED si el caso o un archivo no sirven como nombre; RUN_EXISTS si
            la carpeta ya existe.
    """
    manifest = bundle.manifest
    if SAFE_FOLDER.fullmatch(manifest.case_id) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            "el identificador del caso no sirve como nombre de carpeta",
            "case_id",
        )
    contents = bundle.contents()
    unsafe = [
        name
        for name in contents
        if Path(name).name != name
        or Path(name).suffix != ".json"
        or SAFE_FOLDER.fullmatch(Path(name).stem) is None
    ]
    if MANIFEST_FILE in contents or unsafe:
        raise DomainError(ErrorCode.PATH_NOT_ALLOWED, "un archivo no sirve como nombre", "files")
    files = {name: sha256_bytes(data) for name, data in sorted(contents.items())}
    created = clock()
    stored = BundleManifest(
        created_at=created,
        bundle_id=manifest.model_id,
        status=manifest.status,
        case_id=manifest.case_id,
        algorithm=manifest.algorithm,
        package_sha256=_package_sha256(files),
        packaged_by=dict(packaged_by),
        files=files,
    )
    name = f"{created:%Y%m%dT%H%M%SZ}_{stored.package_sha256[:SHORT_HASH_CHARS]}"
    folder = workspace / BUNDLES / manifest.case_id / name
    try:
        publish_files(folder, {**contents, MANIFEST_FILE: _json_bytes(stored)})
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return PublishedBundle(folder, stored, bundle)


def _parsed[M: FrozenModel](name: str, data: bytes, kind: type[M]) -> M:
    try:
        return kind.model_validate_json(data)
    except ValidationError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no es válido ({error.error_count()} problemas)", name
        ) from error


def _forged(message: str, name: str) -> TrazabilidadError:
    return TrazabilidadError(ErrorCode.HASH_MISMATCH, message, name)


def _missing(message: str) -> TrazabilidadError:
    return TrazabilidadError(ErrorCode.INPUT_SCHEMA, message, MANIFEST_FILE)


def _inner_model(manifest: ModelManifest, data: bytes) -> ModelData:
    """``modelo.json`` del paquete, con su identificador recalculado."""
    if manifest.algorithm == "median":
        median = _parsed(MODEL_FILE, data, MedianModel)
        if median_model_id(median) != median.model_id:
            raise _forged("el modelo no corresponde a su identificador", MODEL_FILE)
        return median
    if manifest.algorithm == "xgboost_plan_choice":
        chooser = _parsed(MODEL_FILE, data, PlanChoiceModel)
        if plan_choice_model_id(chooser) != chooser.model_id:
            raise _forged("el modelo no corresponde a su identificador", MODEL_FILE)
        return chooser
    boosted = _parsed(MODEL_FILE, data, XGBoostModel)
    if xgboost_model_id(boosted) != boosted.model_id:
        raise _forged("el modelo no corresponde a su identificador", MODEL_FILE)
    return boosted


def _model_files(manifest: ModelManifest, model: ModelData) -> list[str]:
    if isinstance(model, MedianModel):
        return [MODEL_FILE]
    if isinstance(model, PlanChoiceModel):
        return [MODEL_FILE, model.booster_file]
    if set(model.booster_files) != set(manifest.variable_slot_order):
        raise _forged("los regresores no son uno por tramo", MODEL_FILE)
    return [MODEL_FILE, *sorted(model.booster_files.values())]


def _consistent(
    stored: BundleManifest,
    manifest: ModelManifest,
    domain: ModelDomain,
    model: ModelData,
) -> None:
    """Exige que el manifiesto, el contrato, el dominio y el modelo digan lo mismo."""
    same = (
        stored.bundle_id == manifest.model_id
        and stored.status == manifest.status
        and stored.case_id == manifest.case_id == domain.case_id == model.case_id
        and manifest.case_version == domain.case_version == model.case_version
        and stored.algorithm == manifest.algorithm == TRAINING_ALGORITHMS[model.algorithm]
        and manifest.dataset_id == domain.dataset_id == model.dataset_id
        and manifest.split_id == model.split_id
        and manifest.feature_order == model.input_order == [item.name for item in domain.learned]
        and manifest.variable_slot_order == model.output_order
    )
    if not same:
        raise _missing("el manifiesto, el contrato, el dominio y el modelo no coinciden")


def _predictor(model: ModelData, files: Mapping[str, bytes]) -> Predictor:
    if isinstance(model, MedianModel):
        return model
    if isinstance(model, PlanChoiceModel):
        if sha256_bytes(files[model.booster_file]) != model.booster_sha256:
            raise _forged("el clasificador no es el del modelo", model.booster_file)
        return load_plan_predictor(model, files[model.booster_file])
    for slot, file in model.booster_files.items():
        if sha256_bytes(files[file]) != model.booster_sha256[slot]:
            raise _forged("un regresor no es el del modelo", file)
    return load_predictor(model, files)


def read_bundle(folder: Path, case: Case, order: AdjustOrder | None = None) -> StoredBundle:
    """Abre el paquete de ``folder`` para el caso vigente ``case`` y su orden de ajuste ``order``.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si hay enlaces o rutas fuera; INPUT_SCHEMA si falta,
            sobra o no es válido algo, o un regresor no es JSON nativo; HASH_MISMATCH si un
            archivo o un identificador no corresponden a su contenido.
        DomainError: ``MODEL_INCOMPATIBLE`` si el paquete no es del caso vigente.
    """
    stored = read_verified(folder, MANIFEST_FILE, BundleManifest, lambda m: m.files)
    if _package_sha256(stored.files) != stored.package_sha256:
        raise _forged("la huella del paquete no corresponde a sus archivos", MANIFEST_FILE)
    data = {name: _read_file(folder, name, digest) for name, digest in stored.files.items()}
    if not {MODEL_MANIFEST_FILE, DOMAIN_FILE, MODEL_FILE} <= set(data):
        raise _missing("falta el contrato, el dominio o el modelo")
    manifest = _parsed(MODEL_MANIFEST_FILE, data[MODEL_MANIFEST_FILE], ModelManifest)
    if _bundle_id(manifest) != manifest.model_id:
        raise _forged("el paquete no corresponde a su identificador", MODEL_MANIFEST_FILE)
    listed = {artifact.path: artifact.sha256 for artifact in manifest.artifacts}
    if listed != {name: sha for name, sha in stored.files.items() if name != MODEL_MANIFEST_FILE}:
        raise _forged("el contrato no lista los archivos del paquete", MODEL_MANIFEST_FILE)
    domain = _parsed(DOMAIN_FILE, data[DOMAIN_FILE], ModelDomain)
    model = _inner_model(manifest, data[MODEL_FILE])
    names = _model_files(manifest, model)
    if set(data) != {MODEL_MANIFEST_FILE, DOMAIN_FILE, *names}:
        raise _missing("los archivos no son los del modelo")
    _consistent(stored, manifest, domain, model)
    _check_case(case, order, model, manifest.rules_version)
    check_compatible(domain, case)
    model_files = {name: data[name] for name in names}
    predictor = _predictor(model, model_files)
    return StoredBundle(folder, stored, Bundle(manifest, domain, model_files), model, predictor)
