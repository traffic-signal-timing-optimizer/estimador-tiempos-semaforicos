"""Comando ``data videos``: inventario de los videos de campo (DEV22 F1; D1 y D2 de F0).

Lee la planilla de inventario que llena el PO, calcula la huella de cada video y publica el
inventario en ``derivados/videos/<caso>/<fecha>_<huella>/`` del espacio de trabajo.

Privacidad (D1, Ley N.° 29733): los videos se quedan en su carpeta, **fuera del espacio de
trabajo**; si la carpeta está dentro, el comando se niega. Cada video se lee solo como bytes para
su huella: no se decodifica, no se copia y no se abre con ningún reproductor. «Fuera» quiere
decir fuera del espacio de trabajo y fuera del proyecto que lo contiene (la carpeta con ``.git``
o ``pyproject.toml``). Lo publicado lleva
el nombre del archivo, su tamaño y su huella; nunca la carpeta, ni las notas libres de la planilla.
"""

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from semaforo.caso.case_validation import read_case
from semaforo.caso.field_count_file import FIELD_COUNT_FILE, read_case_field_count
from semaforo.datos.video_inventory import Inventory, build_inventory, read_inventory_rows
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import canonical_sha256
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.field_count import count_pairs
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "VIDEOS_ROOT",
    "InventorySpan",
    "VideoResult",
    "inventory_videos",
    "read_inventory_spans",
]

VIDEOS_ROOT = Path("derivados") / "videos"
PROJECT_MARKERS = (".git", "pyproject.toml")
INVENTORY_FILE = "inventario.json"
MANIFEST_FILE = "manifiesto.json"
SHORT_HASH_CHARS = 8


class VideoResult(FrozenModel):
    """Resumen de ``data videos``. Las rutas son relativas al espacio de trabajo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    case_id: str
    videos: int
    seconds: float
    days: list[str]
    repeated: list[list[str]]
    overlaps: list[list[str]]
    gaps: int
    accesses_never_full: list[str]
    folder: str


def inventory_videos(
    workspace: Path,
    case_path: Path,
    inventory_path: Path,
    videos_folder: Path,
    now: datetime | None = None,
) -> VideoResult:
    """Valida la planilla, calcula las huellas y publica el inventario.

    Raises:
        DomainError: PATH_NOT_ALLOWED si la carpeta de videos está dentro del espacio de trabajo,
            es un enlace o una unión, o si un video lo es; INPUT_SCHEMA si el caso no tiene
            conteo de campo, la carpeta no existe o faltan videos.
        CountImportError: si la planilla no es válida (todas las filas con problemas).
        TrazabilidadError: RUN_EXISTS si la carpeta del inventario ya existe.
    """
    case = read_case(case_path)
    field_count = read_case_field_count(case_path)
    if field_count is None:
        raise DomainError(ErrorCode.INPUT_SCHEMA, f"el caso no tiene {FIELD_COUNT_FILE}", "case")
    count_pairs(case, field_count)  # el conteo de campo debe servir para el caso
    folder = _videos_folder(workspace, videos_folder)
    data, rows = read_inventory_rows(inventory_path, field_count)
    missing = [row.file_name for row in rows if not _plain_file(folder, row.file_name)]
    if missing:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA,
            f"no están en la carpeta de videos (o no son archivos comunes): {sorted(missing)}",
            "archivo",
        )
    inventory = build_inventory(rows, case, field_count, lambda name: _fingerprint(folder, name))
    moment = utc_now() if now is None else now
    body = _json(_inventory_data(inventory, case.cycle_s.max))
    files = {INVENTORY_FILE: body}
    manifest = {
        "schema_version": "1.0.0",
        "created_at": moment.astimezone(UTC).isoformat(),
        "case_id": case.case_id,
        "case_sha256": canonical_sha256(case),
        "source": {
            "name": inventory_path.name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        },
        "field_count_sha256": sha256_file(case_path.parent / FIELD_COUNT_FILE),
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    files[MANIFEST_FILE] = _json(manifest)
    stamp = moment.astimezone(UTC)
    key = f"{stamp:%Y%m%dT%H%M%SZ}_{hashlib.sha256(data).hexdigest()[:SHORT_HASH_CHARS]}"
    final = workspace / VIDEOS_ROOT / case.case_id / key
    _published(final, files)
    return VideoResult(
        case_id=case.case_id,
        videos=len(inventory.videos),
        seconds=sum(inventory.seconds_by_day.values()),
        days=sorted(inventory.seconds_by_day),
        repeated=[list(pair) for pair in inventory.repeated],
        overlaps=[list(pair) for pair in inventory.overlaps],
        gaps=len(inventory.gaps),
        accesses_never_full=list(inventory.accesses_never_full),
        folder=final.relative_to(workspace).as_posix(),
    )


def _published(final: Path, files: dict[str, bytes]) -> None:
    """Publica ``files`` en ``final``; si ya existe, es un error de dominio (RUN_EXISTS)."""
    try:
        publish_files(final, files)
    except FileExistsError as error:
        raise TrazabilidadError(
            ErrorCode.RUN_EXISTS,
            "ya existe una publicación con ese nombre o se publica otra igual: repita el comando",
            final.name,
        ) from error


def _videos_folder(workspace: Path, folder: Path) -> Path:
    if folder.is_symlink() or folder.is_junction():
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED, "la carpeta de videos es un enlace o una unión", "videos"
        )
    if not folder.is_dir():
        raise DomainError(ErrorCode.INPUT_SCHEMA, "no existe la carpeta de videos", "videos")
    resolved = folder.resolve()
    if any(resolved.is_relative_to(root) for root in _protected(workspace)):
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            "los videos deben quedarse fuera del proyecto (D1 de DEV22): mueve la carpeta fuera "
            "del espacio de trabajo",
            "videos",
        )
    return resolved


def _protected(workspace: Path) -> list[Path]:
    """El espacio de trabajo y, si está dentro de un proyecto, la carpeta del proyecto."""
    resolved = workspace.resolve()
    roots = [resolved]
    for parent in resolved.parents:
        if any((parent / marker).exists() for marker in PROJECT_MARKERS):
            roots.append(parent)
            break
    return roots


def _plain_file(folder: Path, name: str) -> bool:
    path = folder / name
    if path.is_symlink() or path.is_junction() or not path.is_file():
        return False
    return path.resolve().parent == folder


def _fingerprint(folder: Path, name: str) -> tuple[str, int]:
    """Huella y tamaño leyendo solo bytes: el video no se decodifica ni se copia."""
    path = folder / name
    return sha256_file(path), path.stat().st_size


def _inventory_data(inventory: Inventory, cycle_max_s: float) -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "videos": [
            {
                **{
                    key: value
                    for key, value in asdict(video).items()
                    if key not in {"start", "end"}
                },
                "start": video.start.isoformat(),
                "end": video.end.isoformat(),
                "duration_s": (video.end - video.start).total_seconds(),
            }
            for video in inventory.videos
        ],
        "repeated": [list(pair) for pair in inventory.repeated],
        "overlaps": [list(pair) for pair in inventory.overlaps],
        "gaps": [{"start": a.isoformat(), "end": b.isoformat()} for a, b in inventory.gaps],
        "seconds_by_access": inventory.seconds_by_access,
        "accesses_never_full": list(inventory.accesses_never_full),
        "seconds_by_day": inventory.seconds_by_day,
        "cycle_max_s": cycle_max_s,
        "signal_cycles": inventory.signal_cycles,
    }


def _json(data: object) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


class _InventoryManifest(FrozenModel):
    model_config = FrozenModel.model_config | {"extra": "ignore"}

    case_id: str
    files: dict[str, str]


class InventorySpan(FrozenModel):
    """Un video de un inventario publicado: su código, su huella y sus horas."""

    video_id: str
    sha256: str
    start: datetime
    end: datetime


def read_inventory_spans(folder: Path) -> tuple[str, dict[str, InventorySpan]]:
    """El caso y los videos de un inventario publicado, después de verificar sus huellas.

    Raises:
        TrazabilidadError: si la carpeta no está completa o cambió.
        DomainError: INPUT_SCHEMA si no es un inventario.
    """
    manifest = read_verified(folder, MANIFEST_FILE, _InventoryManifest, lambda m: m.files)
    expected = manifest.files.get(INVENTORY_FILE)
    if expected is None:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la carpeta no es un inventario", "inventory")
    raw = (folder / INVENTORY_FILE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH, "un archivo fue modificado", INVENTORY_FILE
        )
    try:
        videos = json.loads(raw.decode("utf-8"))["videos"]
        spans = {
            v["video_id"]: InventorySpan(
                video_id=v["video_id"],
                sha256=v["sha256"],
                start=datetime.fromisoformat(v["start"]),
                end=datetime.fromisoformat(v["end"]),
            )
            for v in videos
        }
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el inventario no tiene el formato esperado", INVENTORY_FILE
        ) from error
    return manifest.case_id, spans
