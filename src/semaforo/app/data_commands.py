"""Comandos de datos de campo: ``data prepare`` y ``data quality`` (DEV22 F1; DEV04 y DEV05).

``prepare`` lee un archivo de aforos, sea por movimiento (DEV04) o por pares de líneas del
software de video (DEV22), y publica la tabla por movimiento y los periodos normalizados en
``derivados/aforos/<caso>/<fecha>_<huella>/`` del espacio de trabajo. Así se cierra la desviación
de DEV04: la tabla normalizada ahora se publica, con la huella del archivo original.

``quality`` compara el conteo con su control y publica el reporte de calidad de DEV05 en
``derivados/calidad/<caso>/``. La herramienta informa; no excluye sola salvo que se le dé un
límite (decisión D9 de DEV22 F0).

En los dos, si el caso tiene conteo de campo (``conteo_de_campo.json``), los movimientos que no
se cuentan en campo no se esperan y quedan nombrados como limitación de los datos.
"""

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from semaforo.app.video_commands import read_inventory_spans
from semaforo.caso.case_validation import read_case
from semaforo.caso.field_count_file import FIELD_COUNT_FILE, read_case_field_count
from semaforo.datos.coverage import assess_coverage, list_missing
from semaforo.datos.importer import HEADER, CountsFile, read_counts
from semaforo.datos.normalizer import PeriodCounts, PreparedCounts, normalize
from semaforo.datos.pair_counts import is_pair_file, read_pair_counts
from semaforo.datos.quality import compare_with_control, find_exclusions
from semaforo.datos.quality_report import ReportInputs, publish_quality
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case, canonical_sha256
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.field_count import FieldCount
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.store import TrazabilidadError, utc_now

__all__ = [
    "COUNTS_ROOT",
    "QUALITY_ROOT",
    "LoadedCounts",
    "PrepareResult",
    "QualityResult",
    "load_counts",
    "prepare_data",
    "quality_data",
]

COUNTS_ROOT = Path("derivados") / "aforos"
QUALITY_ROOT = Path("derivados") / "calidad"
COUNTS_FILE = "aforos_por_movimiento.csv"
PERIODS_FILE = "periodos.json"
MANIFEST_FILE = "manifiesto.json"
SHORT_HASH_CHARS = 8
SAFE_TEXT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
"""Códigos de periodo y de fuente que se escriben en una planilla: sin nada que Excel lea como
fórmula (``=``, ``+``, ``-``, ``@``) al principio."""
SAFE_FOLDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
WHO = re.compile(r"^[^\W\d_][\w .-]{0,79}$")


@dataclass(frozen=True)
class LoadedCounts:
    """Un archivo de aforos leído y validado, con su formato y lo que el caso no cuenta."""

    counts: CountsFile
    file_format: Literal["movimientos", "pares"]
    not_counted: frozenset[str]
    field_count_sha256: str | None
    split_rule: str | None


class PrepareResult(FrozenModel):
    """Resumen de ``data prepare``. Las rutas son relativas al espacio de trabajo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    case_id: str
    file_format: Literal["movimientos", "pares"]
    source_sha256: str
    periods_complete: int
    periods_incomplete: int
    not_counted: list[str]
    folder: str


class QualityResult(FrozenModel):
    """Resumen de ``data quality``. Las rutas son relativas al espacio de trabajo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    case_id: str
    windows_comparable: int
    windows_not_comparable: int
    windows_unpaired: int
    exclusions: int
    not_counted: list[str]
    folder: str


def load_counts(case_path: Path, case: Case, counts_path: Path) -> LoadedCounts:
    """Lee el archivo de aforos en el formato que tenga (por movimiento o por pares).

    Raises:
        CountImportError: si el archivo no es válido (todas las filas con problemas).
        DomainError: INPUT_SCHEMA si el archivo es por pares y el caso no tiene conteo de campo;
            lo que lance la lectura del conteo de campo.
    """
    field_count = read_case_field_count(case_path)
    field_sha = _field_sha(case_path) if field_count is not None else None
    not_counted = _not_counted(field_count)
    if is_pair_file(counts_path):
        if field_count is None:
            raise DomainError(
                ErrorCode.INPUT_SCHEMA,
                f"el archivo es por pares de líneas y el caso no tiene {FIELD_COUNT_FILE}",
                "counts",
            )
        pairs = read_pair_counts(counts_path, case, field_count)
        loaded = LoadedCounts(pairs.counts, "pares", not_counted, field_sha, pairs.split_rule)
    else:
        counts = read_counts(counts_path, case)
        loaded = LoadedCounts(counts, "movimientos", not_counted, field_sha, None)
    _check_codes(loaded.counts)
    return loaded


def prepare_data(  # noqa: PLR0913  (las opciones de trazabilidad van por nombre)
    workspace: Path,
    case_path: Path,
    counts_path: Path,
    now: datetime | None = None,
    *,
    inventory_folder: Path | None = None,
    counted_by: str | None = None,
) -> PrepareResult:
    """Valida, reparte y normaliza ``counts_path`` y publica el resultado.

    Raises:
        CountImportError: si el archivo de aforos no es válido.
        DomainError: si el caso o su conteo de campo no se pueden leer, o si un código de periodo
            o de fuente no es seguro para una planilla.
        TrazabilidadError: RUN_EXISTS si la carpeta ya existe (nunca se sobrescribe).

    Con ``inventory_folder`` (un inventario publicado con ``data videos``), cada conteo debe ser
    de un video del inventario y su periodo debe caer dentro de las horas de ese video (DEV22,
    condición 2). ``counted_by`` dice quién contó y queda en el manifiesto.
    """
    case = read_case(case_path)
    _check_folder_name(case.case_id)
    loaded = load_counts(case_path, case, counts_path)
    who = _counted_by(counted_by)
    inventory = (
        None if inventory_folder is None else _check_inventory(inventory_folder, case, loaded)
    )
    prepared = normalize(loaded.counts, case, loaded.not_counted)
    moment = utc_now() if now is None else now
    table = _movement_csv(loaded.counts, case)
    periods = _periods_json(prepared)
    files = {COUNTS_FILE: table, PERIODS_FILE: periods}
    manifest = {
        "schema_version": "1.0.0",
        "created_at": moment.astimezone(UTC).isoformat(),
        "case_id": case.case_id,
        "case_version": case.case_version,
        "case_sha256": canonical_sha256(case),
        "source": {
            "name": counts_path.name,
            "sha256": loaded.counts.sha256,
            "size_bytes": loaded.counts.size_bytes,
            "format": loaded.file_format,
        },
        "field_count_sha256": loaded.field_count_sha256,
        "split_rule": loaded.split_rule,
        "not_counted": list(prepared.not_counted),
        "counted_by": who,
        "inventory": inventory,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
    }
    files[MANIFEST_FILE] = _json(manifest)
    stamp = moment.astimezone(UTC)
    key = f"{stamp:%Y%m%dT%H%M%SZ}_{loaded.counts.sha256[:SHORT_HASH_CHARS]}"
    final = workspace / COUNTS_ROOT / case.case_id / key
    _published(final, files)
    return PrepareResult(
        case_id=case.case_id,
        file_format=loaded.file_format,
        source_sha256=loaded.counts.sha256,
        periods_complete=sum(p.status == "complete" for p in prepared.periods),
        periods_incomplete=sum(p.status == "incomplete" for p in prepared.periods),
        not_counted=list(prepared.not_counted),
        folder=final.relative_to(workspace).as_posix(),
    )


def quality_data(  # noqa: PLR0913  (las opciones del reporte van por nombre)
    workspace: Path,
    case_path: Path,
    counts_path: Path,
    control_path: Path,
    *,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    max_relative_error: float | None = None,
    min_coverage: float | None = None,
    now: datetime | None = None,
) -> QualityResult:
    """Compara el conteo con su control y publica el reporte de calidad (DEV05).

    Raises:
        CountImportError: si alguno de los dos archivos no es válido.
        QualityError: si no se pueden comparar (fuente compartida, ventanas ambiguas) o si un
            límite no es válido.
        DomainError: INPUT_SCHEMA si la ventana tiene inicio sin fin o al revés; lo que lance la
            lectura del caso o de su conteo de campo.
        TrazabilidadError: RUN_EXISTS si el reporte ya existe.
    """
    if (window_start is None) != (window_end is None):
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la ventana necesita inicio y fin", "window")
    window = None if window_start is None or window_end is None else (window_start, window_end)
    case = read_case(case_path)
    observed = load_counts(case_path, case, counts_path)
    control = load_counts(case_path, case, control_path)
    not_counted = observed.not_counted
    comparison = compare_with_control(observed.counts, control.counts, case, not_counted)
    prepared = normalize(observed.counts, case, not_counted)
    exclusions = find_exclusions(comparison, max_relative_error)
    inputs = ReportInputs(
        comparison=comparison,
        coverage=assess_coverage(prepared, case, window, min_coverage),
        exclusions=exclusions,
        missing=list_missing(prepared),
        case=case,
        max_relative_error=max_relative_error,
        not_counted=prepared.not_counted,
    )
    try:
        folder = publish_quality(workspace / QUALITY_ROOT, inputs, now)
    except FileExistsError as error:
        raise TrazabilidadError(
            ErrorCode.RUN_EXISTS,
            "ya existe un reporte con ese nombre o se publica otro igual: repita el comando",
            case.case_id,
        ) from error
    statuses = [w.status for w in comparison.windows]
    return QualityResult(
        case_id=case.case_id,
        windows_comparable=statuses.count("comparable"),
        windows_not_comparable=statuses.count("not_comparable"),
        windows_unpaired=statuses.count("only_observed") + statuses.count("only_control"),
        exclusions=len(exclusions),
        not_counted=list(prepared.not_counted),
        folder=folder.relative_to(workspace).as_posix(),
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


def _counted_by(text: str | None) -> str | None:
    if text is None:
        return None
    value = text.strip()
    if WHO.fullmatch(value) is None:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA,
            "quién contó: un nombre de hasta 80 letras, números, espacios, punto o guion, que "
            "empiece con letra",
            "counted_by",
        )
    return value


def _check_inventory(folder: Path, case: Case, loaded: LoadedCounts) -> dict[str, object]:
    """Cada conteo es de un video del inventario y cae dentro de sus horas."""
    inventory_case, spans = read_inventory_spans(folder)
    if inventory_case != case.case_id:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el inventario es de otro caso", "inventory")
    problems: dict[str, str] = {}
    for row in loaded.counts.rows:
        span = spans.get(row.source_id)
        if span is None:
            message = f"{row.observation_id}: el video {row.source_id} no está en el inventario"
            problems.setdefault(row.observation_id, message)
        elif row.start < span.start or row.end > span.end:
            message = (
                f"{row.observation_id}: el periodo cae fuera de las horas del video {row.source_id}"
            )
            problems.setdefault(row.observation_id, message)
    if problems:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA,
            "los aforos no calzan con el inventario: " + "; ".join(sorted(problems.values())),
            "source_id",
        )
    used = sorted({row.source_id for row in loaded.counts.rows})
    return {
        "folder": folder.name,
        "manifest_sha256": sha256_file(folder / MANIFEST_FILE),
        "videos": {video: spans[video].sha256 for video in used},
    }


def _field_sha(case_path: Path) -> str:
    return sha256_file(case_path.parent / FIELD_COUNT_FILE)


def _not_counted(field_count: FieldCount | None) -> frozenset[str]:
    if field_count is None:
        return frozenset()
    return frozenset(item.movement_id for item in field_count.not_counted)


def _check_codes(counts: CountsFile) -> None:
    """Los códigos de periodo y de fuente se publican en una planilla: deben ser seguros."""
    for row in counts.rows:
        for field, value in (("observation_id", row.observation_id), ("source_id", row.source_id)):
            if SAFE_TEXT.fullmatch(value) is None:
                raise DomainError(
                    ErrorCode.INPUT_SCHEMA,
                    f"línea {row.line}: el código {field} debe empezar con letra o número y "
                    "llevar solo letras, números, punto, dos puntos, guion y guion bajo "
                    "(hasta 64)",
                    field,
                )


def _check_folder_name(case_id: str) -> None:
    if SAFE_FOLDER.fullmatch(case_id) is None:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA,
            "el ID del caso no sirve como nombre de carpeta",
            "case_id",
        )


def _movement_csv(counts: CountsFile, case: Case) -> bytes:
    """La tabla por movimiento en el formato de DEV04, que ``read_counts`` vuelve a aceptar."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADER)
    for row in counts.rows:
        writer.writerow(
            [
                case.case_id,
                row.observation_id,
                row.source_id,
                case.origin,
                row.start.isoformat(),
                row.end.isoformat(),
                row.movement_id,
                row.vehicle_class,
                str(row.count),
                "observed",
            ]
        )
    return buffer.getvalue().encode("utf-8")


def _periods_json(prepared: PreparedCounts) -> bytes:
    return _json(
        {
            "schema_version": "1.0.0",
            "case_id": prepared.case_id,
            "source_sha256": prepared.source_sha256,
            "not_counted": list(prepared.not_counted),
            "periods": [_period(period) for period in prepared.periods],
        }
    )


def _period(period: PeriodCounts) -> dict[str, object]:
    return {
        "observation_id": period.observation_id,
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "duration_s": period.duration_s,
        "status": period.status,
        "missing": [{"movement_id": m, "vehicle_class": c} for m, c in period.missing],
        "movements": [
            {
                "movement_id": flow.movement_id,
                "flow_vph": flow.flow_vph,
                "composition": dict(flow.composition),
            }
            for flow in period.movements
        ],
    }


def _json(data: object) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
