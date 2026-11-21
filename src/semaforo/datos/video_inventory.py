"""Inventario de videos de campo (DEV22 F1; decisiones D1 y D2 de F0).

El PO llena la planilla de inventario y la guarda como CSV UTF-8. Este módulo la valida y arma el
inventario: por cada video, su nombre, tamaño y huella SHA-256, sus horas y qué accesos se ven. La
huella se calcula leyendo los bytes del archivo **sin decodificar ninguna imagen**; el video no se
copia, no se abre con ningún reproductor y su carpeta no se guarda (Ley N.° 29733). Tampoco se
guardan las notas libres de la planilla: solo los campos con valores cerrados.

Con eso informa lo que sirve para planificar el conteo (F2): videos repetidos (misma huella),
videos que se solapan el mismo día, huecos entre videos, los segundos en que se ve cada acceso, los
accesos que ningún video muestra completos y cuántos ciclos del semáforo se pueden medir.

Las columnas se reconocen por su nombre hasta el primer paréntesis, sin distinguir mayúsculas.
Las de los accesos llevan el nombre de su línea de entrada en el conteo de campo del caso.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Literal

from semaforo.datos.importer import CountImportError, CountIssue, read_records
from semaforo.dominio.case import Case
from semaforo.dominio.field_count import FieldCount

__all__ = [
    "MAX_INVENTORY_BYTES",
    "Inventory",
    "InventoryRow",
    "InventoryVideo",
    "build_inventory",
    "column_key",
    "nfc",
    "read_inventory_rows",
]

MAX_INVENTORY_BYTES = 1024 * 1024
SEEN_VALUES = {"sí": "si", "si": "si", "parcial": "parcial", "no": "no"}
YES_NO = {"sí": True, "si": True, "no": False}
QUALITY_VALUES = frozenset({"buena", "regular", "mala"})
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
SAFE_NAME = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]{1,200}$")
TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$")
REQUIRED = ("video_id", "archivo", "fecha", "hora_inicio", "hora_fin", "semáforo visible")
QUALITY_COLUMN = "calidad de imagen"
SUBJECT = "el inventario de videos"

Seen = Literal["si", "parcial", "no"]


@dataclass(frozen=True)
class InventoryVideo:
    """Un video del inventario, con su huella y lo que se ve en él."""

    video_id: str
    file_name: str
    sha256: str
    size_bytes: int
    start: datetime
    end: datetime
    accesses: dict[str, Seen]
    signal_visible: bool
    quality: str | None


@dataclass(frozen=True)
class Inventory:
    """El inventario y lo que se deduce de él."""

    videos: tuple[InventoryVideo, ...]
    repeated: tuple[tuple[str, str], ...]
    overlaps: tuple[tuple[str, str], ...]
    gaps: tuple[tuple[datetime, datetime], ...]
    seconds_by_access: dict[str, dict[str, float]]
    accesses_never_full: tuple[str, ...]
    seconds_by_day: dict[str, float]
    signal_cycles: dict[str, int]


@dataclass(frozen=True)
class InventoryRow:
    line: int
    video_id: str
    file_name: str
    start: datetime
    end: datetime
    accesses: dict[str, Seen]
    signal_visible: bool
    quality: str | None


def nfc(text: str) -> str:
    """El mismo texto con los acentos en una sola forma (los editores varían)."""
    return unicodedata.normalize("NFC", text)


def column_key(name: str) -> str:
    """Nombre de columna comparable: hasta el primer paréntesis, en minúsculas."""
    text = nfc(name).split("(", 1)[0]
    return " ".join(text.lower().split())


def read_inventory_rows(path: Path, field_count: FieldCount) -> tuple[bytes, list[InventoryRow]]:
    """Los bytes leídos y las filas validadas de la planilla; las filas vacías se saltan.

    Raises:
        CountImportError: si el archivo no se puede leer o tiene problemas; lleva todos.
    """
    data, records = read_records(path, MAX_INVENTORY_BYTES)
    if not records:
        raise CountImportError([CountIssue(1, None, "la planilla está vacía")], SUBJECT)
    columns = {column_key(name): index for index, name in enumerate(records[0])}
    labels = {column_key(line.label): line.id for line in field_count.lines if line.kind == "entry"}
    needed = [*REQUIRED, *labels]
    absent = [name for name in needed if name not in columns]
    if absent:
        raise CountImportError(
            [CountIssue(1, None, f"faltan las columnas {absent} en el encabezado")], SUBJECT
        )
    offset = _offset(field_count.utc_offset)
    issues: list[CountIssue] = []
    rows: list[InventoryRow] = []
    for number, record in enumerate(records[1:], start=2):
        values = {
            name: (nfc(record[i]).strip() if i < len(record) else "") for name, i in columns.items()
        }
        if not any(values[name] for name in needed):
            continue  # fila vacía de la planilla (la duración se calcula sola y no cuenta)
        row = _row(number, values, labels, offset, issues)
        if row is not None:
            rows.append(row)
    _unique(rows, issues)
    if issues:
        raise CountImportError(issues, SUBJECT)
    return data, rows


def build_inventory(
    rows: list[InventoryRow],
    case: Case,
    field_count: FieldCount,
    fingerprint: Callable[[str], tuple[str, int]],
) -> Inventory:
    """El inventario; ``fingerprint`` da la huella y el tamaño de un archivo por su nombre."""
    videos: list[InventoryVideo] = []
    for row in rows:
        sha, size = fingerprint(row.file_name)
        videos.append(
            InventoryVideo(
                video_id=row.video_id,
                file_name=row.file_name,
                sha256=sha,
                size_bytes=size,
                start=row.start,
                end=row.end,
                accesses=row.accesses,
                signal_visible=row.signal_visible,
                quality=row.quality,
            )
        )
    videos.sort(key=lambda video: (video.start, video.video_id))
    entries = [line.id for line in field_count.lines if line.kind == "entry"]
    seconds = {line: {"si": 0.0, "parcial": 0.0} for line in entries}
    for video in videos:
        for line, seen in video.accesses.items():
            if seen != "no":
                seconds[line][seen] += _duration(video)
    by_day: dict[str, float] = {}
    for video in videos:
        day = video.start.date().isoformat()
        by_day[day] = by_day.get(day, 0.0) + _duration(video)
    cycle = case.cycle_s.max
    return Inventory(
        videos=tuple(videos),
        repeated=_repeated(videos),
        overlaps=tuple(
            (a.video_id, b.video_id)
            for i, a in enumerate(videos)
            for b in videos[i + 1 :]
            if b.start < a.end and a.start < b.end
        ),
        gaps=_gaps(videos),
        seconds_by_access=seconds,
        accesses_never_full=tuple(line for line in entries if seconds[line]["si"] == 0),
        seconds_by_day=by_day,
        signal_cycles={
            video.video_id: int(_duration(video) // cycle)
            for video in videos
            if video.signal_visible and cycle > 0
        },
    )


def _duration(video: InventoryVideo) -> float:
    return (video.end - video.start).total_seconds()


def _repeated(videos: list[InventoryVideo]) -> tuple[tuple[str, str], ...]:
    first: dict[str, str] = {}
    found: list[tuple[str, str]] = []
    for video in videos:
        if video.sha256 in first:
            found.append((first[video.sha256], video.video_id))
        else:
            first[video.sha256] = video.video_id
    return tuple(found)


def _gaps(videos: list[InventoryVideo]) -> tuple[tuple[datetime, datetime], ...]:
    """Huecos entre videos del mismo día (lo cubierto por alguno no es hueco)."""
    gaps: list[tuple[datetime, datetime]] = []
    reach: datetime | None = None
    for video in videos:  # ordenados por inicio
        if reach is None or video.start.date() != reach.date():
            reach = video.end
            continue
        if video.start > reach:
            gaps.append((reach, video.start))
        reach = max(reach, video.end)
    return tuple(gaps)


def _offset(text: str) -> timezone:
    sign = -1 if text.startswith("-") else 1
    hours, minutes = int(text[1:3]), int(text[4:6])
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _row(
    number: int,
    values: dict[str, str],
    labels: dict[str, str],
    offset: timezone,
    issues: list[CountIssue],
) -> InventoryRow | None:
    before = len(issues)
    for name in REQUIRED:
        if not values[name]:
            issues.append(CountIssue(number, name, "campo obligatorio vacío"))
    video_id, name = values["video_id"], values["archivo"]
    if video_id and SAFE_ID.fullmatch(video_id) is None:
        issues.append(
            CountIssue(
                number,
                "video_id",
                "el código debe empezar con letra o número y llevar solo letras, números, punto, "
                "dos puntos, guion y guion bajo",
            )
        )
    if name and (SAFE_NAME.fullmatch(name) is None or name in {".", ".."} or name.endswith(".")):
        issues.append(
            CountIssue(
                number, "archivo", "va solo el nombre del archivo, sin carpeta ni caracteres raros"
            )
        )
    day = _date(number, values["fecha"], issues)
    start = _time(number, "hora_inicio", values["hora_inicio"], issues)
    end = _time(number, "hora_fin", values["hora_fin"], issues)
    if start is not None and end is not None and end <= start:
        issues.append(CountIssue(number, "hora_fin", "la hora de fin debe ser posterior al inicio"))
    accesses: dict[str, Seen] = {}
    for label, line in labels.items():
        seen = SEEN_VALUES.get(values[label].lower())
        if seen is None:
            issues.append(CountIssue(number, label, "se espera «sí», «parcial» o «no»"))
        else:
            accesses[line] = seen  # type: ignore[assignment]  (valores de SEEN_VALUES)
    signal = YES_NO.get(values["semáforo visible"].lower())
    if values["semáforo visible"] and signal is None:
        issues.append(CountIssue(number, "semáforo visible", "se espera «sí» o «no»"))
    quality = values.get(QUALITY_COLUMN, "").lower() or None
    if quality is not None and quality not in QUALITY_VALUES:
        issues.append(CountIssue(number, QUALITY_COLUMN, "se espera «buena», «regular» o «mala»"))
    if len(issues) != before or day is None or start is None or end is None or signal is None:
        return None
    return InventoryRow(
        line=number,
        video_id=video_id,
        file_name=name,
        start=datetime.combine(day, start, offset),
        end=datetime.combine(day, end, offset),
        accesses=accesses,
        signal_visible=signal,
        quality=quality,
    )


def _date(number: int, text: str, issues: list[CountIssue]) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        issues.append(
            CountIssue(number, "fecha", f"fecha no válida {text!r}; se espera AAAA-MM-DD")
        )
        return None


def _time(number: int, field: str, text: str, issues: list[CountIssue]) -> time | None:
    if not text:
        return None
    match = TIME.fullmatch(text)
    if match is None:
        issues.append(CountIssue(number, field, f"hora no válida {text!r}; se espera hh:mm:ss"))
        return None
    return time(int(match[1]), int(match[2]), int(match[3] or 0))


def _unique(rows: list[InventoryRow], issues: list[CountIssue]) -> None:
    ids: dict[str, int] = {}
    names: dict[str, int] = {}
    for row in rows:
        for field, value, seen in (
            ("video_id", row.video_id, ids),
            ("archivo", row.file_name.casefold(), names),
        ):
            if value in seen:
                issues.append(CountIssue(row.line, field, f"ya aparece en la línea {seen[value]}"))
            else:
                seen[value] = row.line
