"""El modelo activo de un caso: un puntero a un paquete inmutable (DEV21 F3; D5 de F0; QA31).

Documento 03, «Rollback»: «usar un puntero active_model.json que referencia un bundle inmutable.
Cambiarlo de forma atómica solo tras verificación. Para revertir, seleccionar una versión
compatible con el mismo caso y reglas [...]. Nunca reescribir métricas históricas con un modelo
nuevo.»

En ``<datos>/derivados/modelo_activo/<caso>/``:

- ``active_model.json``: el paquete activo y el anterior (para volver atrás);
- ``historial.jsonl``: cada cambio, una línea, solo se agrega.

``activate`` abre el paquete con su lector oficial **contra el caso y el orden de ajuste
vigentes** (``read_bundle``: huellas, caso, reglas y orden) y solo entonces cambia el puntero, con
un reemplazo atómico. ``rollback`` vuelve al anterior, después de verificarlo igual: si ya no es
compatible (por ejemplo, el caso cambió), se detiene y el puntero queda como estaba. Ninguno de los
dos toca los paquetes, las consultas ni las métricas ya publicadas.
"""

import json
import os
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from semaforo.aprendizaje.bundle import BUNDLES, StoredBundle, read_bundle
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.paths import SAFE_FOLDER, check_relative_path
from semaforo.trazabilidad.store import utc_now

__all__ = [
    "ACTIVE",
    "HISTORY_FILE",
    "POINTER_FILE",
    "ActivePointer",
    "activate",
    "active_bundle",
    "read_active",
    "rollback",
]

ACTIVE = "derivados/modelo_activo"
POINTER_FILE = "active_model.json"
HISTORY_FILE = "historial.jsonl"
MAX_POINTER_BYTES = 64 * 1024


class ActivePointer(FrozenModel):
    """``active_model.json``: qué paquete está activo, desde cuándo y cuál había antes."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: str
    case_version: str
    bundle_id: str
    bundle_folder: str
    """Relativa al espacio de trabajo, dentro de ``derivados/paquetes/<caso>``."""
    package_sha256: str
    bundle_status: str
    """«draft» o «frozen»: se registra; un borrador también se puede activar, y se dice."""
    action: Literal["activate", "rollback"]
    changed_at: datetime
    previous_bundle_folder: str | None


def _folder(workspace: Path, case: Case) -> Path:
    if SAFE_FOLDER.fullmatch(case.case_id) is None:
        raise DomainError(ErrorCode.PATH_NOT_ALLOWED, "el caso no sirve como nombre de carpeta")
    return workspace / ACTIVE / case.case_id


def _bundle_path(workspace: Path, case: Case, relative: str) -> Path:
    try:
        clean = check_relative_path(relative)
    except ValueError as error:
        raise DomainError(ErrorCode.PATH_NOT_ALLOWED, str(error), "bundle") from error
    path = workspace / clean
    allowed = (workspace / BUNDLES / case.case_id).resolve()
    if path.resolve().parent != allowed:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            f"el paquete debe estar publicado en {BUNDLES}/{case.case_id}",
            "bundle",
        )
    return path


def read_active(workspace: Path, case: Case) -> ActivePointer | None:
    """El puntero del caso, o ``None`` si nunca se activó un modelo.

    Raises:
        DomainError: INPUT_SCHEMA si el puntero no es válido o es de otro caso.
    """
    path = _folder(workspace, case) / POINTER_FILE
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_POINTER_BYTES:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el puntero del modelo activo no es válido")
    try:
        pointer = ActivePointer.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el puntero del modelo activo no es válido", POINTER_FILE
        ) from error
    if pointer.case_id != case.case_id:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el puntero es de otro caso", POINTER_FILE)
    return pointer


def active_bundle(workspace: Path, case: Case, order: AdjustOrder | None) -> StoredBundle | None:
    """El paquete activo, abierto y verificado; ``None`` si no hay modelo activo.

    Raises:
        DomainError: lo de ``read_active``; HASH_MISMATCH si el paquete cambió; MODEL_INCOMPATIBLE
            si ya no es del caso, las reglas o el orden vigentes (el caso cambió).
    """
    pointer = read_active(workspace, case)
    if pointer is None:
        return None
    stored = read_bundle(_bundle_path(workspace, case, pointer.bundle_folder), case, order)
    if stored.manifest.package_sha256 != pointer.package_sha256:
        raise DomainError(
            ErrorCode.HASH_MISMATCH, "el paquete activo no es el que registró el puntero", "bundle"
        )
    return stored


def _write(folder: Path, pointer: ActivePointer) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    line = json.dumps(pointer.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
    with (folder / HISTORY_FILE).open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(line + "\n")
    handle, temporary = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=folder)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(pointer.model_dump_json(indent=2) + "\n")
        os.replace(temporary, folder / POINTER_FILE)  # atómico: nunca queda a medias
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _pointer(  # noqa: PLR0913, PLR0917  (cada dato del puntero)
    workspace: Path,
    stored: StoredBundle,
    case: Case,
    action: Literal["activate", "rollback"],
    previous: str | None,
    moment: datetime,
) -> ActivePointer:
    return ActivePointer(
        case_id=case.case_id,
        case_version=case.case_version,
        bundle_id=stored.manifest.bundle_id,
        bundle_folder=stored.folder.resolve().relative_to(workspace.resolve()).as_posix(),
        package_sha256=stored.manifest.package_sha256,
        bundle_status=stored.manifest.status,
        action=action,
        changed_at=moment,
        previous_bundle_folder=previous,
    )


def activate(
    workspace: Path,
    bundle: Path,
    case: Case,
    order: AdjustOrder | None,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> ActivePointer:
    """Activa ``bundle`` después de verificarlo contra el caso vigente.

    Raises:
        DomainError: PATH_NOT_ALLOWED si no está publicado en ``derivados/paquetes/<caso>``;
            HASH_MISMATCH si está alterado; MODEL_INCOMPATIBLE si es de otro caso, reglas u orden.
            En todos los casos el puntero queda como estaba.
    """
    if not bundle.resolve().is_relative_to(workspace.resolve()):
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            f"el paquete debe estar publicado en {BUNDLES}/{case.case_id}",
            "bundle",
        )
    relative = bundle.resolve().relative_to(workspace.resolve()).as_posix()
    stored = read_bundle(_bundle_path(workspace, case, relative), case, order)
    current = read_active(workspace, case)
    previous = None if current is None else current.bundle_folder
    pointer = _pointer(workspace, stored, case, "activate", previous, clock())
    _write(_folder(workspace, case), pointer)
    return pointer


def rollback(
    workspace: Path,
    case: Case,
    order: AdjustOrder | None,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> ActivePointer:
    """Vuelve al paquete anterior, si sigue siendo compatible con el caso vigente.

    Volver atrás dos veces regresa al de antes: el anterior del nuevo puntero es el que se dejó.

    Raises:
        DomainError: INPUT_SCHEMA si no hay modelo activo o no hay a cuál volver; lo de
            ``activate`` si el anterior ya no se puede abrir (alterado o incompatible). En todos
            los casos el puntero queda como estaba.
    """
    current = read_active(workspace, case)
    if current is None or current.previous_bundle_folder is None:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "no hay un modelo anterior al cual volver")
    stored = read_bundle(_bundle_path(workspace, case, current.previous_bundle_folder), case, order)
    pointer = _pointer(workspace, stored, case, "rollback", current.bundle_folder, clock())
    _write(_folder(workspace, case), pointer)
    return pointer
