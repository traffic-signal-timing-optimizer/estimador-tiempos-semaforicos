"""El comando ``plan estimate`` (DEV18 F3; HU10, HU11 y HU14; D3, D4 y D6 de F0).

``estimate_plan`` lee la solicitud, el caso con su orden de ajuste, el paquete del modelo y, si se
pide, el plan vigente; consulta con ``semaforo.estimacion.service.estimate`` (sin SUMO) y publica
la consulta en ``<datos>/derivados/consultas/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``:

- ``solicitud.json``: la solicitud tal como se leyó;
- ``respuesta.json``: la respuesta (contrato ``response`` v1.0.0);
- ``manifiesto.json``: qué paquete, qué reglas, qué plan vigente, qué equipo y las huellas.

**El paquete** (D3): ``--model`` es la carpeta de un paquete o el nombre de un algoritmo
(``median`` o ``xgboost``). Con un nombre se usa el paquete **más reciente** de ese algoritmo que
se abre con el caso vigente y su orden de ajuste; los que son de otras reglas se saltan (los de
DEV17 F4, hallazgo I3). Por defecto, la mediana. Un paquete alterado no se salta: detiene todo.

**Qué se publica:** toda solicitud que cumple su contrato, sea cual sea su estado (aceptada,
corregida, rechazada, fuera de dominio o falla del modelo). Una solicitud que no cumple el contrato
no se publica: no tiene identificador fiable ni se podría cargar en la base. Un ``request_id`` que
ya tiene una consulta publicada del caso no se vuelve a publicar (``RUN_EXISTS``): la base lo usa
como clave.

El plan vigente se lee de un programa publicado (``derivados/programas/<caso>/…``) después de
verificar su carpeta. Esa lectura usa ``simulacion.compiler`` sin lanzar ningún proceso; la
consulta en sí (``estimacion``) no depende de la simulación.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import Field, ValidationError

from semaforo.aprendizaje.bundle import BUNDLES, BundleManifest, StoredBundle, read_bundle
from semaforo.aprendizaje.train import MANIFEST_FILE as BUNDLE_MANIFEST
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.caso.json_input import read_json
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import prepare
from semaforo.estimacion.response import PlanResponse
from semaforo.estimacion.service import KeepRule, estimate
from semaforo.estimacion.store import (
    QUERIES,
    QueryContext,
    QueryManifest,
    StoredQuery,
    is_published_folder,
    publish_query,
    read_query,
)
from semaforo.simulacion.compiler import SLOTS_FILE, read_program
from semaforo.simulacion.environment import PROJECT_ROOT, process_environment
from semaforo.trazabilidad.fs import is_plain_folder
from semaforo.trazabilidad.store import utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "ALGORITHMS",
    "QUERIES",
    "EstimateResult",
    "KeepRule",
    "QueryManifest",
    "StoredQuery",
    "estimate_plan",
    "estimate_request",
    "read_query",
]

ALGORITHMS = {"median": "median", "xgboost": "xgboost_per_output"}


@dataclass(frozen=True)
class EstimateResult:
    """Lo que devuelve ``estimate_plan``: la respuesta, la carpeta publicada y el paquete usado."""

    response: PlanResponse
    published: bool
    folder: Path | None
    bundle_id: str
    bundle_folder: str
    keep_current: bool | None


def _relative(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# --- el paquete ----------------------------------------------------------------------------------


def _listed(folder: Path) -> BundleManifest:
    """El manifiesto verificado de una carpeta de paquete.

    Un error de integridad no se calla: un paquete alterado detiene la elección.
    """
    return read_verified(folder, BUNDLE_MANIFEST, BundleManifest, lambda m: m.files)


def _bundle(workspace: Path, model: str, case: Case, order: AdjustOrder | None) -> StoredBundle:
    """El paquete pedido: una carpeta, o el más reciente compatible de un algoritmo (D3)."""
    if model not in ALGORITHMS:
        path = Path(model)
        return read_bundle(path if path.is_absolute() else workspace / path, case, order)
    root = workspace / BUNDLES / case.case_id
    children = sorted(root.iterdir(), reverse=True) if is_plain_folder(root) else []
    for folder in children:
        if not is_published_folder(folder) or _listed(folder).algorithm != ALGORITHMS[model]:
            continue
        try:
            return read_bundle(folder, case, order)
        except DomainError as error:
            if error.code != ErrorCode.MODEL_INCOMPATIBLE:
                raise
    raise DomainError(
        ErrorCode.MODEL_INCOMPATIBLE,
        f"no hay un paquete de {model} compatible con el caso {case.case_id} {case.case_version}",
        "model",
    )


# --- el plan vigente ------------------------------------------------------------------------------


class _Slot(FrozenModel):
    model_config = FrozenModel.model_config | {"extra": "ignore"}

    id: str
    duration_s: float


class _Slots(FrozenModel):
    model_config = FrozenModel.model_config | {"extra": "ignore"}

    slots: list[_Slot] = Field(min_length=1)


def read_current_program(folder: Path, case: Case) -> dict[str, float]:
    """Los tramos del plan vigente de un programa publicado, después de verificar su carpeta.

    Raises:
        TrazabilidadError: si la carpeta del programa no está completa o cambió.
        DomainError: INPUT_SCHEMA si es de otro caso o sus tramos no son los del caso.
    """
    manifest = read_program(folder)
    if (manifest.case_id, manifest.case_version) != (case.case_id, case.case_version):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el programa vigente es de otro caso o versión", "current"
        )
    try:
        parsed = _Slots.model_validate(read_json(folder / SLOTS_FILE, "tramos"), strict=False)
    except ValidationError as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "los tramos del plan vigente no son válidos", SLOTS_FILE
        ) from error
    if [slot.id for slot in parsed.slots] != [slot.id for slot in case.slots]:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "los tramos del plan vigente no son los del caso", SLOTS_FILE
        )
    return {slot.id: slot.duration_s for slot in parsed.slots}


# --- el comando ----------------------------------------------------------------------------------


def estimate_plan(  # noqa: PLR0913  (cada opción de la CLI queda a la vista)
    workspace: Path,
    request_path: Path,
    case_path: Path,
    model: str = "median",
    *,
    current_program: Path | None = None,
    keep_rule: KeepRule | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> EstimateResult:
    """Consulta sin SUMO y publica la consulta (ver el módulo).

    Raises:
        CasoError: si la solicitud, el caso o el orden no se pueden leer.
        DomainError: MODEL_INCOMPATIBLE si no hay paquete compatible; HASH_MISMATCH si un
            paquete o el programa vigente fue alterado; RUN_EXISTS si el ``request_id`` ya tiene
            consulta publicada.
    """
    return estimate_request(
        workspace,
        read_json(request_path, "solicitud"),
        case_path,
        model,
        current_program=current_program,
        keep_rule=keep_rule,
        clock=clock,
    )


def estimate_request(  # noqa: PLR0913  (cada opción de la CLI queda a la vista)
    workspace: Path,
    request_data: object,
    case_path: Path,
    model: str = "median",
    *,
    current_program: Path | None = None,
    keep_rule: KeepRule | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> EstimateResult:
    """Como ``estimate_plan``, con la solicitud ya leída (la usa ``evaluate run``, DEV20).

    Raises:
        Lo mismo que ``estimate_plan``.
    """
    case, order = read_case(case_path), read_case_order(case_path)
    prepared = prepare(case, order)
    stored = _bundle(workspace, model, case, order)
    current = None if current_program is None else read_current_program(current_program, case)
    rule = keep_rule or KeepRule()
    result = estimate(request_data, stored, prepared, current_plan=current, keep_rule=rule)
    folder: Path | None = None
    if result.request is not None:
        context = QueryContext(
            bundle_id=stored.bundle.manifest.model_id,
            bundle_folder=_relative(stored.folder, workspace),
            package_sha256=stored.manifest.package_sha256,
            order_source=prepared.order_source,
            current_program=None
            if current_program is None
            else _relative(current_program, workspace),
            keep_rule={
                "max_slot_change_s": rule.max_slot_change_s,
                "max_cycle_change_s": rule.max_cycle_change_s,
            },
            environment=process_environment(PROJECT_ROOT),
        )
        folder = publish_query(workspace, request_data, result.response, context, clock=clock)
    return EstimateResult(
        response=result.response,
        published=folder is not None,
        folder=folder,
        bundle_id=stored.bundle.manifest.model_id,
        bundle_folder=_relative(stored.folder, workspace),
        keep_current=result.keep_current,
    )
