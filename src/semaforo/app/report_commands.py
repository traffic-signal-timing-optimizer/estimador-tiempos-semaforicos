"""Casos de uso de ``report case``, ``data``, ``build`` y ``query`` (DEV09 F4, D12; DEV21 F1).

Cada uno lee sus entradas con verificación, publica el informe y devuelve un resumen. Un caso
inválido sí genera informe (``case_status`` dice cómo quedó); un caso que no se puede leer, un
reporte de calidad alterado o de otro caso no generan nada y lanzan un error con su código de
salida.

``report build`` (Construcción) y ``report query`` (Consulta) son de DEV21 F1. La consulta debe
estar publicada en ``derivados/consultas``: no se hace la vista de una carpeta cualquiera con las
huellas en orden (como S2 de DEV20 F5).
"""

from datetime import datetime
from pathlib import Path
from typing import Literal

from semaforo.app.plan_commands import read_current_program
from semaforo.app.report_build import collect_build
from semaforo.app.report_build_view import phase_state, render_build
from semaforo.app.report_inputs import load_case_inputs, load_data_inputs
from semaforo.app.report_query_view import STATES, QueryViewContext, render_query
from semaforo.app.reports import (
    INDEX_FILE,
    publish_build_report,
    publish_case_report,
    publish_data_report,
    publish_query_report,
)
from semaforo.caso.case_names import NAMES_FILE, read_case_names
from semaforo.caso.case_report_models import ReportStatus
from semaforo.caso.case_validation import read_case
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.store import QUERIES, QueryManifest, read_query
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.store import utc_now

__all__ = [
    "ReportResult",
    "ViewResult",
    "report_build",
    "report_case",
    "report_data",
    "report_query",
]


class ReportResult(FrozenModel):
    """Resumen de un informe publicado. Las rutas son relativas al espacio de trabajo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    kind: Literal["caso", "datos"]
    case_id: str | None
    case_status: ReportStatus
    folder: str
    index: str


def report_case(workspace: Path, case_path: Path, now: datetime | None = None) -> ReportResult:
    """Publica el informe del caso de ``case_path``.

    Raises:
        DomainError: CasoError si el archivo no se puede leer (PATH_NOT_ALLOWED o INPUT_SCHEMA) o
            cambió mientras se leía (HASH_MISMATCH); TrazabilidadError RUN_EXISTS si el informe ya
            existe.
    """
    inputs = load_case_inputs(case_path)
    folder = publish_case_report(workspace, inputs, now)
    return _result("caso", inputs.report.case_id, inputs.report.status, workspace, folder)


def report_data(
    workspace: Path, case_path: Path, quality_folder: Path, now: datetime | None = None
) -> ReportResult:
    """Publica el informe de los datos del reporte de calidad ``quality_folder``.

    Raises:
        DomainError: lo de ``report_case``; además, TrazabilidadError si el reporte de calidad no
            existe o no es válido (INPUT_SCHEMA), está alterado (HASH_MISMATCH), tiene enlaces
            (PATH_NOT_ALLOWED) o no es de este caso (INPUT_SCHEMA o HASH_MISMATCH).
    """
    inputs = load_data_inputs(case_path, quality_folder)
    folder = publish_data_report(workspace, inputs, now)
    report = inputs.case.report
    return _result("datos", report.case_id, report.status, workspace, folder)


def _result(
    kind: Literal["caso", "datos"],
    case_id: str | None,
    case_status: ReportStatus,
    workspace: Path,
    folder: Path,
) -> ReportResult:
    return ReportResult(
        kind=kind,
        case_id=case_id,
        case_status=case_status,
        folder=folder.relative_to(workspace).as_posix(),
        index=(folder / INDEX_FILE).relative_to(workspace).as_posix(),
    )


class ViewResult(FrozenModel):
    """Resumen de una vista publicada de DEV21 (construcción o consulta)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    kind: Literal["construccion", "consulta"]
    case_id: str
    state: str
    """El estado en palabras: de cada fase (construcción) o de la consulta."""
    folder: str
    index: str


def _view(
    kind: Literal["construccion", "consulta"],
    case_id: str,
    state: str,
    workspace: Path,
    folder: Path,
) -> ViewResult:
    return ViewResult(
        kind=kind,
        case_id=case_id,
        state=state,
        folder=folder.relative_to(workspace).as_posix(),
        index=(folder / INDEX_FILE).relative_to(workspace).as_posix(),
    )


def report_build(workspace: Path, case_path: Path, now: datetime | None = None) -> ViewResult:
    """Publica la vista de la construcción del caso de ``case_path``.

    Raises:
        DomainError: CasoError si el caso no se puede leer; TrazabilidadError RUN_EXISTS si el
            informe ya existe.
    """
    moment = utc_now() if now is None else now
    case, phases = collect_build(workspace, case_path)
    html = render_build(case, phases, moment)
    inputs = {"case_sha256": sha256_bytes(case_path.read_bytes())}
    for phase in phases:
        inputs[f"carpetas/{phase.key}"] = str(len(phase.folders))
    folder = publish_build_report(workspace, case.case_id, html, inputs, moment)
    tones = [(p.title, phase_state(p)[0]) for p in phases]
    pending = [title for title, tone in tones if tone in {"none", "bad"}]
    warned = [title for title, tone in tones if tone == "warn"]
    state = "todas las fases hechas" if not pending else "sin terminar: " + ", ".join(pending)
    if warned:
        state += "; con aviso: " + ", ".join(warned)
    return _view("construccion", case.case_id, state, workspace, folder)


def report_query(
    workspace: Path, query: Path, now: datetime | None = None, case_path: Path | None = None
) -> ViewResult:
    """Publica la vista de la consulta publicada en ``query``.

    Con ``case_path`` la página dice qué pasa en cada tramo, el ámbar y el rojo de cada sentido y
    el plan actual de la consulta; con el ``nombres.json`` del caso, además, los nombres de las
    calles. Sin él, la página se arma con los identificadores.

    Raises:
        DomainError: PATH_NOT_ALLOWED si la carpeta no está en ``derivados/consultas``; lo que
            lanza ``read_query`` (alterada, incompleta o fuera de contrato); INPUT_SCHEMA si el
            caso o sus nombres son de otro caso o versión que la consulta; TrazabilidadError
            RUN_EXISTS si el informe ya existe.
    """
    published = (workspace / QUERIES).resolve()
    if not query.resolve().is_relative_to(published):
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED, f"la consulta debe estar publicada en {QUERIES}", "query"
        )
    moment = utc_now() if now is None else now
    stored = read_query(query)
    context, case_inputs = _query_context(workspace, stored.manifest, case_path)
    html = render_query(stored, moment, context)
    inputs = {f"consulta/{name}": digest for name, digest in sorted(stored.manifest.files.items())}
    inputs["consulta"] = query.resolve().relative_to(workspace.resolve()).as_posix()
    inputs.update(case_inputs)
    folder = publish_query_report(workspace, stored.manifest.case_id, html, inputs, moment)
    state = STATES[stored.response.status][1]
    return _view("consulta", stored.manifest.case_id, state, workspace, folder)


def _query_context(
    workspace: Path, manifest: QueryManifest, case_path: Path | None
) -> tuple[QueryViewContext, dict[str, str]]:
    """El caso, sus nombres y el plan actual de la consulta, con las huellas que se usaron."""
    bundle = (workspace / manifest.bundle_folder).resolve()
    if case_path is None:
        return QueryViewContext(bundle_path=str(bundle)), {}
    case = read_case(case_path)
    if (case.case_id, case.case_version) != (manifest.case_id, manifest.case_version):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el caso no es el de la consulta (caso o versión)", "case"
        )
    names = read_case_names(case_path, case)
    inputs = {"caso": sha256_bytes(case_path.read_bytes())}
    if names is not None:
        inputs["nombres"] = sha256_bytes((case_path.parent / NAMES_FILE).read_bytes())
    current, note = None, None
    if manifest.current_program is not None:
        try:
            current = read_current_program(workspace / manifest.current_program, case)
        except DomainError as error:
            note = f"No se muestra el plan actual: no se pudo leer ({error.code})."
    else:
        note = "La consulta no usó un plan actual: no hay con qué comparar."
    context = QueryViewContext(
        case=case, names=names, current=current, current_note=note, bundle_path=str(bundle)
    )
    return context, inputs
