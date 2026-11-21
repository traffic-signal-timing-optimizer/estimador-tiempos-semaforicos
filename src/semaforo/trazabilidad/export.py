"""Exportación autorizada: un paquete con su manifiesto y sus huellas (DEV21 F2; D3 de F0; QA29).

``export_files`` copia una lista de archivos del espacio de trabajo (``datos``) a una carpeta
**nueva** y escribe ``exportacion.json`` con la huella de cada uno. ``read_export`` la vuelve a leer
y verifica que tenga exactamente esos archivos, sin cambios.

**Lista permitida** (exfiltración visual, documento 01; D3 de DEV21 F0): solo se exporta lo que
está bajo ``casos/``, ``escenarios/`` (rutas y tipos de vehículo del caso), ``derivados/`` y, de
cada corrida de ``ejecuciones/<corrida>/``, su ``manifest.json`` y sus entradas (``inputs/``).
Nunca:

- ``originales/`` (videos, aforos crudos y lo recibido sin procesar);
- un video, por su extensión, esté donde esté;
- las salidas completas de SUMO (``ejecuciones/<corrida>/outputs/``): es el «detalle» que el PO
  decidió no exportar (D3). Las cifras medidas viajan en ``derivados/metricas``.

El destino no puede existir (no se sobrescribe) ni estar dentro del espacio de trabajo (sería
recorrido como si fuera de ``datos``). Si algo falla, no queda nada a medias (``publication``).
"""

import shutil
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import Field

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import ErrorCode
from semaforo.trazabilidad.fs import publication
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.paths import check_relative_path
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "EXPORT_MANIFEST",
    "VIDEO_SUFFIXES",
    "ExportManifest",
    "ExportObject",
    "check_exportable",
    "export_files",
    "read_export",
]

EXPORT_MANIFEST = "exportacion.json"
RUNS = "ejecuciones"
ALLOWED_ROOTS = frozenset({"casos", "escenarios", "derivados", RUNS})
RUN_FILES = frozenset({"manifest.json"})
RUN_FOLDERS = frozenset({"inputs"})
VIDEO_SUFFIXES = frozenset(
    {".mp4", ".avi", ".mov", ".mkv", ".wmv", ".m4v", ".mpg", ".mpeg", ".webm", ".3gp", ".h264"}
)
RULES = (
    "Solo casos/, escenarios/, derivados/ y, de cada corrida, manifest.json e inputs/. Nunca "
    "originales/, "
    "videos ni las salidas completas de SUMO (outputs/)."
)


class ExportObject(FrozenModel):
    """Lo que se pidió exportar: su clase y su identificador."""

    kind: Literal["run", "query", "model", "comparison"]
    id: str = Field(min_length=1)


class ExportManifest(FrozenModel):
    """``exportacion.json``: qué se exportó, con qué reglas, qué quedó fuera y cada huella."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    objects: list[ExportObject] = Field(min_length=1)
    rules: str
    left_out: list[str]
    """Lo que se dejó fuera a propósito (por ejemplo, las salidas de una corrida), para que se
    sepa que falta y por qué."""
    environment: dict[str, str]
    files: dict[str, str] = Field(min_length=1)


def _refuse(message: str, field: str) -> TrazabilidadError:
    return TrazabilidadError(ErrorCode.PATH_NOT_ALLOWED, message, field)


def check_exportable(relative: str) -> str:
    """``relative`` si está en la lista permitida (ver el módulo).

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si no es relativa, sale del espacio de trabajo o no
            está en la lista permitida.
    """
    try:
        clean = check_relative_path(relative)
    except ValueError as error:
        raise _refuse(str(error), relative) from error
    parts = PurePosixPath(clean).parts
    if PurePosixPath(clean).suffix.lower() in VIDEO_SUFFIXES:
        raise _refuse("un video nunca se exporta", relative)
    if not parts or parts[0] not in ALLOWED_ROOTS:
        raise _refuse("está fuera de la lista permitida de la exportación", relative)
    if parts[0] == RUNS:
        inside = parts[2:]
        allowed = (len(inside) == 1 and inside[0] in RUN_FILES) or (
            len(inside) > 1 and inside[0] in RUN_FOLDERS
        )
        if len(parts) < 3 or not allowed:  # noqa: PLR2004  (ejecuciones/<corrida>/<archivo>)
            raise _refuse(
                "de una corrida solo se exportan manifest.json e inputs/ (no sus salidas)",
                relative,
            )
    return clean


def _check_destination(workspace: Path, destination: Path) -> None:
    if destination.exists():
        raise TrazabilidadError(
            ErrorCode.RUN_EXISTS,
            "el destino ya existe: la exportación no sobrescribe",
            "destination",
        )
    if destination.resolve().is_relative_to(workspace.resolve()):
        raise _refuse("el destino no puede estar dentro del espacio de trabajo", "destination")


def _linked(workspace: Path, source: Path) -> bool:
    """Si ``source`` o una de sus carpetas dentro del espacio de trabajo es un enlace."""
    path = source
    while path != workspace and workspace in path.parents:
        if path.is_symlink() or path.is_junction():
            return True
        path = path.parent
    return False


def export_files(  # noqa: PLR0913  (los opcionales son de solo palabra clave)
    workspace: Path,
    relatives: Sequence[str],
    destination: Path,
    *,
    objects: Sequence[ExportObject],
    left_out: Sequence[str] = (),
    environment: dict[str, str] | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> ExportManifest:
    """Copia ``relatives`` de ``workspace`` a ``destination`` (nueva) con su manifiesto.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si una ruta no está en la lista permitida, es un enlace
            o el destino está dentro del espacio de trabajo; INPUT_SCHEMA si falta un archivo;
            RUN_EXISTS si el destino ya existe.
    """
    _check_destination(workspace, destination)
    wanted = sorted({check_exportable(relative) for relative in relatives})
    if not wanted:
        raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "no hay nada que exportar", "objects")
    for relative in wanted:
        source = workspace / relative
        if _linked(workspace, source):
            raise _refuse("un enlace no se exporta", relative)
        if not source.is_file():
            raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "falta un archivo", relative)
    files: dict[str, str] = {}
    try:
        with publication(destination) as temporary:
            for relative in wanted:
                target = temporary / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(workspace / relative, target)
                files[relative] = sha256_file(target)
            manifest = ExportManifest(
                created_at=clock(),
                objects=list(objects),
                rules=RULES,
                left_out=sorted(set(left_out)),
                environment=dict(environment or {}),
                files=files,
            )
            (temporary / EXPORT_MANIFEST).write_text(
                manifest.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
    except FileExistsError as error:
        raise TrazabilidadError(
            ErrorCode.RUN_EXISTS,
            "el destino ya existe: la exportación no sobrescribe",
            "destination",
        ) from error
    return manifest


def read_export(destination: Path) -> ExportManifest:
    """El manifiesto de un paquete exportado, después de verificarlo.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si tiene enlaces o lista algo fuera de la lista
            permitida (un video, por ejemplo); INPUT_SCHEMA si falta el manifiesto o no es válido;
            HASH_MISMATCH si sobra, falta o cambió un archivo.
    """
    manifest = read_verified(destination, EXPORT_MANIFEST, ExportManifest, lambda m: m.files)
    for relative in manifest.files:
        check_exportable(relative)
    return manifest
