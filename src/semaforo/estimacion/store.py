"""Consultas publicadas: su formato, publicarlas y leerlas (DEV18 F3 y F4; D4 de F0; HU14).

Una consulta se publica de una vez, sin sobrescribir, en
``<datos>/derivados/consultas/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``:

- ``solicitud.json``: la solicitud tal como se leyó;
- ``respuesta.json``: la respuesta (contrato ``response`` v1.0.0);
- ``manifiesto.json``: qué paquete, qué reglas, qué plan vigente, qué equipo y las huellas.

Está aquí, y no en ``app``, porque también lo lee la carga en la base (``bd``), que no puede
importar ``app``. No lee la simulación: el equipo (``environment``) lo da quien publica.

Un ``request_id`` que ya tiene consulta publicada del caso no se vuelve a publicar
(``RUN_EXISTS``): la base lo usa como clave. Una consulta publicada alterada no se calla al
buscarlos: si se saltara, su ``request_id`` podría repetirse.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.caso.json_input import read_json
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.response import PlanResponse
from semaforo.trazabilidad.fs import INCOMPLETE_DIR, TEMP_PREFIX, is_plain_folder, publish_files
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "QUERIES",
    "QUERY_MANIFEST",
    "REQUEST_FILE",
    "RESPONSE_FILE",
    "QueryContext",
    "QueryManifest",
    "StoredQuery",
    "is_published_folder",
    "publish_query",
    "published_request_ids",
    "read_query",
]

QUERIES = "derivados/consultas"
REQUEST_FILE = "solicitud.json"
RESPONSE_FILE = "respuesta.json"
QUERY_MANIFEST = "manifiesto.json"
SHORT_HASH_CHARS = 8


class QueryManifest(FrozenModel):
    """Manifiesto de una consulta publicada."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    request_id: str
    case_id: str
    case_version: str
    status: str
    bundle_id: str
    bundle_folder: str
    package_sha256: str
    rules_version: str
    order_source: str
    current_program: str | None
    keep_rule: dict[str, float]
    environment: dict[str, str]
    files: dict[str, str] = Field(min_length=2)


@dataclass(frozen=True)
class QueryContext:
    """Con qué se hizo la consulta: lo que va al manifiesto además de la respuesta."""

    bundle_id: str
    bundle_folder: str
    package_sha256: str
    order_source: str
    current_program: str | None
    keep_rule: Mapping[str, float]
    environment: Mapping[str, str]


@dataclass(frozen=True)
class StoredQuery:
    """Una consulta publicada, leída y verificada."""

    folder: Path
    manifest: QueryManifest
    request: object
    response: PlanResponse


def is_published_folder(folder: Path) -> bool:
    """Una carpeta publicada: ni a medio publicar ni oculta."""
    return (
        is_plain_folder(folder)
        and not folder.name.startswith((".", TEMP_PREFIX))
        and folder.name != INCOMPLETE_DIR
    )


def _json_bytes(data: object) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def published_request_ids(workspace: Path, case_id: str) -> set[str]:
    """Los ``request_id`` que ya tienen una consulta publicada del caso.

    Raises:
        TrazabilidadError: si una consulta publicada fue alterada.
    """
    root = workspace / QUERIES / case_id
    found: set[str] = set()
    if not is_plain_folder(root):
        return found
    for folder in sorted(root.iterdir()):
        if is_published_folder(folder):
            manifest = read_verified(folder, QUERY_MANIFEST, QueryManifest, lambda m: m.files)
            found.add(manifest.request_id)
    return found


def publish_query(
    workspace: Path,
    request_data: object,
    response: PlanResponse,
    context: QueryContext,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> Path:
    """Publica la consulta (ver el módulo) y devuelve su carpeta.

    Raises:
        DomainError: PATH_NOT_ALLOWED si el caso no sirve como nombre de carpeta; RUN_EXISTS si
            el ``request_id`` ya tiene consulta publicada o la carpeta existe.
    """
    case_id = response.case_id
    if SAFE_FOLDER.fullmatch(case_id) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED, "el caso no sirve como nombre de carpeta", "case_id"
        )
    if response.request_id in published_request_ids(workspace, case_id):
        raise DomainError(
            ErrorCode.RUN_EXISTS,
            f"ya hay una consulta publicada con request_id «{response.request_id}»",
            "request_id",
        )
    files = {
        REQUEST_FILE: _json_bytes(request_data),
        RESPONSE_FILE: _json_bytes(response.model_dump(mode="json")),
    }
    created = clock()
    manifest = QueryManifest(
        created_at=created,
        request_id=response.request_id,
        case_id=case_id,
        case_version=response.case_version,
        status=response.status,
        bundle_id=context.bundle_id,
        bundle_folder=context.bundle_folder,
        package_sha256=context.package_sha256,
        rules_version=response.rules_version,
        order_source=context.order_source,
        current_program=context.current_program,
        keep_rule=dict(context.keep_rule),
        environment=dict(context.environment),
        files={name: sha256_bytes(data) for name, data in files.items()},
    )
    digest = sha256_bytes(files[RESPONSE_FILE])
    name = f"{created:%Y%m%dT%H%M%SZ}_{digest[:SHORT_HASH_CHARS]}"
    folder = workspace / QUERIES / case_id / name
    data = {**files, QUERY_MANIFEST: (manifest.model_dump_json(indent=2) + "\n").encode("utf-8")}
    try:
        publish_files(folder, data)
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return folder


def read_query(folder: Path) -> StoredQuery:
    """Una consulta publicada, verificando la carpeta, las huellas y que la respuesta sea válida.

    Raises:
        TrazabilidadError: si falta, sobra o cambió algo.
        DomainError: INPUT_SCHEMA si la respuesta no cumple su contrato o no es la del manifiesto.
    """
    manifest = read_verified(folder, QUERY_MANIFEST, QueryManifest, lambda m: m.files)
    if set(manifest.files) != {REQUEST_FILE, RESPONSE_FILE}:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la consulta no tiene sus dos archivos")
    request = read_json(folder / REQUEST_FILE, "solicitud")
    try:
        response = PlanResponse.model_validate(read_json(folder / RESPONSE_FILE, "respuesta"))
    except ValidationError as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "la respuesta no cumple su contrato", RESPONSE_FILE
        ) from error
    same = (
        response.request_id == manifest.request_id
        and (response.case_id, response.case_version) == (manifest.case_id, manifest.case_version)
        and response.status == manifest.status
        and response.model_id == manifest.bundle_id
        and response.rules_version == manifest.rules_version
    )
    if not same:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "la respuesta no coincide con su manifiesto", RESPONSE_FILE
        )
    if not _coherent(response):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el estado de la respuesta no cuadra con su plan", RESPONSE_FILE
        )
    return StoredQuery(folder, manifest, request, response)


def _coherent(response: PlanResponse) -> bool:
    """El estado cuadra con lo que trae la respuesta (hallazgo I1 de DEV18 F5).

    - ``accepted`` y ``corrected``: plan final y propuesta original de cada tramo variable;
    - ``rejected``: propuesta original, sin plan;
    - ``failed``: sin plan (la propuesta, si la hubo, no era un número finito);
    - ``invalid_input`` y ``out_of_domain``: ni plan ni propuesta.
    """
    plan, original = response.plan, response.original_variable_durations_s
    match response.status:
        case "accepted" | "corrected":
            return (
                plan is not None
                and original is not None
                and set(original) <= set(plan.slot_durations_s)
            )
        case "rejected":
            return plan is None and original is not None
        case "failed":
            return plan is None
        case _:
            return plan is None and original is None
