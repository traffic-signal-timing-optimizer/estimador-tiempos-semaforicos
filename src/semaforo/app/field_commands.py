"""Comandos del trabajo de campo que no necesitan datos reales para existir (DEV22, a orden del PO).

- ``data control``: sortea los periodos que se recuentan (D5).
- ``data days propose`` y ``data days freeze``: propone el reparto de días entre ajuste y
  comprobación y lo congela cuando el PO lo aprueba (D8). ``read_day_assignment`` es lo que DEV23
  usará para no calibrar con un día reservado.
- ``data plan``: el plan del semáforo medido en el video frente al programa vigente (D7).
- ``data measures``: las medidas de campo de la geometría frente a la red (D6).

Todo se publica en una carpeta nueva de solo lectura, con su manifiesto y huellas. Lo que se lee
de otra publicación (inventario, aforos, propuesta) se verifica antes con sus huellas.
"""

import hashlib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import ValidationError

from semaforo.app.plan_commands import read_current_program
from semaforo.caso.case_validation import read_case
from semaforo.caso.json_input import read_json
from semaforo.datos.field_design import (
    DEFAULT_CONTROL_FRACTION,
    DEFAULT_CONTROL_MINIMUM,
    DEFAULT_VALIDATION_FRACTION,
    assignment_issues,
    day_kind,
    draw_control,
    propose_days,
)
from semaforo.datos.importer import CountImportError, CountIssue, read_records
from semaforo.datos.observed_plan import Stats, compare, read_observed_plan, summarize
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import canonical_sha256
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.field_measures import FieldMeasures
from semaforo.dominio.timing import reconstruct
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "MEASURES_FILE",
    "FieldResult",
    "draw_control_periods",
    "freeze_days",
    "measure_report",
    "observed_plan_report",
    "propose_day_split",
    "read_day_assignment",
]

MANIFEST_FILE = "manifiesto.json"
MEASURES_FILE = "medidas_de_campo.json"
MAX_MEASURES_BYTES = 64 * 1024
SHORT_HASH_CHARS = 8
SAFE_FOLDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ROOTS = {
    "control": Path("derivados") / "control",
    "dias": Path("derivados") / "dias",
    "plan": Path("derivados") / "plan_observado",
    "medidas": Path("derivados") / "medidas",
}


class FieldResult(FrozenModel):
    """Resumen de un comando de campo. Las rutas son relativas al espacio de trabajo."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["published"] = "published"
    kind: Literal["control", "dias_propuesta", "dias_congelados", "plan", "medidas"]
    case_id: str
    summary: dict[str, object]
    warnings: list[str]
    folder: str


class _Published(FrozenModel):
    """Lo común de los manifiestos publicados por los comandos ``data``."""

    model_config = FrozenModel.model_config | {"extra": "ignore"}

    case_id: str
    files: dict[str, str]


# --- control (D5) --------------------------------------------------------------------------------


def draw_control_periods(  # noqa: PLR0913  (las opciones del sorteo van por nombre)
    workspace: Path,
    counts_folder: Path,
    *,
    seed: int,
    fraction: float = DEFAULT_CONTROL_FRACTION,
    minimum: int = DEFAULT_CONTROL_MINIMUM,
    now: datetime | None = None,
) -> FieldResult:
    """Sortea, entre los periodos completos de unos aforos publicados, los que se recuentan.

    Raises:
        TrazabilidadError: si la carpeta de aforos no está completa o cambió; RUN_EXISTS si el
            sorteo ya existe.
        DomainError: INPUT_SCHEMA si la fracción o el mínimo no son válidos.
    """
    manifest = read_verified(counts_folder, MANIFEST_FILE, _Published, lambda m: m.files)
    periods = _member_json(counts_folder, manifest, "periodos.json")["periods"]
    complete = {p["observation_id"]: p for p in periods if p["status"] == "complete"}
    chosen = draw_control(complete, seed, fraction, minimum)
    body: dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": manifest.case_id,
        "counts_folder": counts_folder.name,
        "counts_manifest_sha256": sha256_file(counts_folder / MANIFEST_FILE),
        "seed": seed,
        "fraction": fraction,
        "minimum": minimum,
        "candidates": sorted(complete),
        "chosen": [
            {"observation_id": i, "start": complete[i]["start"], "end": complete[i]["end"]}
            for i in chosen
        ],
        "rule": "max(minimum, ceil(fraction * N)) periodos completos, sin pasar de N, al azar con "
        "la semilla; la lista se ordena antes del sorteo",
    }
    warnings = [] if chosen else ["no hay periodos completos que sortear"]
    folder = _publish(workspace, "control", manifest.case_id, "sorteo.json", body, now)
    return FieldResult(
        kind="control",
        case_id=manifest.case_id,
        summary={"candidates": len(complete), "chosen": list(chosen)},
        warnings=warnings,
        folder=_relative(workspace, folder),
    )


# --- días (D8) -----------------------------------------------------------------------------------


def propose_day_split(
    workspace: Path,
    inventory_folder: Path,
    *,
    seed: int,
    validation_fraction: float = DEFAULT_VALIDATION_FRACTION,
    now: datetime | None = None,
) -> FieldResult:
    """Propone el reparto de los días del inventario entre ajuste y comprobación.

    Raises:
        TrazabilidadError: si el inventario no está completo o cambió; RUN_EXISTS si ya existe.
        DomainError: INPUT_SCHEMA si la fracción no es válida o no hay días.
    """
    manifest, seconds = _inventory_days(inventory_folder)
    proposal = propose_days(seconds, seed, validation_fraction)
    body: dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": manifest.case_id,
        "status": "propuesta",
        "inventory_folder": inventory_folder.name,
        "inventory_manifest_sha256": sha256_file(inventory_folder / MANIFEST_FILE),
        "seed": seed,
        "validation_fraction": validation_fraction,
        "days": [
            {"date": d.day.isoformat(), "kind": d.kind, "seconds": d.seconds, "group": d.group}
            for d in proposal.days
        ],
        "warnings": list(proposal.warnings),
    }
    folder = _publish(workspace, "dias", manifest.case_id, "propuesta.json", body, now)
    return FieldResult(
        kind="dias_propuesta",
        case_id=manifest.case_id,
        summary=_group_summary([(d.day, d.group) for d in proposal.days]),
        warnings=list(proposal.warnings),
        folder=_relative(workspace, folder),
    )


def freeze_days(  # noqa: PLR0913  (cada dato de la aprobación va por nombre)
    workspace: Path,
    inventory_folder: Path,
    *,
    approved_by: str,
    proposal_folder: Path | None = None,
    assignment_csv: Path | None = None,
    now: datetime | None = None,
) -> FieldResult:
    """Congela el reparto aprobado: la propuesta tal cual o un CSV corregido (fecha, grupo).

    Raises:
        DomainError: INPUT_SCHEMA si no se da exactamente una fuente, falta quién aprueba o el
            reparto tiene problemas (días repetidos, fuera del inventario o sin grupo).
        TrazabilidadError: si el inventario o la propuesta no están completos o cambiaron;
            RUN_EXISTS si ya existe.
        CountImportError: si el CSV no se puede leer.
    """
    if (proposal_folder is None) == (assignment_csv is None):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "se congela una propuesta o un CSV, uno de los dos", "source"
        )
    if not approved_by.strip():
        raise DomainError(ErrorCode.INPUT_SCHEMA, "falta quién aprueba el reparto", "approved_by")
    manifest, seconds = _inventory_days(inventory_folder)
    if proposal_folder is not None:
        proposal = read_verified(proposal_folder, MANIFEST_FILE, _Published, lambda m: m.files)
        data = _member_json(proposal_folder, proposal, "propuesta.json")
        if data.get("inventory_manifest_sha256") != sha256_file(inventory_folder / MANIFEST_FILE):
            raise DomainError(
                ErrorCode.INPUT_SCHEMA, "la propuesta es de otro inventario", "inventory"
            )
        assigned: list[tuple[date, str]] = [
            (date.fromisoformat(d["date"]), str(d["group"])) for d in data["days"]
        ]
        source = {"proposal": proposal_folder.name}
    else:
        csv_path = Path(str(assignment_csv))  # ya se comprobó que es la única fuente
        assigned = _assignment_rows(csv_path)
        source = {"csv": csv_path.name, "csv_sha256": sha256_file(csv_path)}
    issues = assignment_issues(seconds, assigned)
    if issues:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el reparto no se puede congelar: " + "; ".join(issues), "days"
        )
    body: dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": manifest.case_id,
        "status": "congelada",
        "approved_by": approved_by.strip(),
        "inventory_folder": inventory_folder.name,
        "inventory_manifest_sha256": sha256_file(inventory_folder / MANIFEST_FILE),
        "source": source,
        "days": [
            {"date": day.isoformat(), "kind": day_kind(day), "group": group}
            for day, group in sorted(assigned)
        ],
    }
    folder = _publish(workspace, "dias", manifest.case_id, "asignacion.json", body, now)
    return FieldResult(
        kind="dias_congelados",
        case_id=manifest.case_id,
        summary=_group_summary(assigned),
        warnings=[],
        folder=_relative(workspace, folder),
    )


def read_day_assignment(folder: Path) -> dict[date, str]:
    """El reparto congelado de ``folder``, verificado: fecha y grupo («ajuste» o «comprobacion»).

    Raises:
        TrazabilidadError: si la carpeta no está completa o cambió.
        DomainError: INPUT_SCHEMA si no es un reparto congelado.
    """
    manifest = read_verified(folder, MANIFEST_FILE, _Published, lambda m: m.files)
    if "asignacion.json" not in manifest.files:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la carpeta no es un reparto congelado", "days")
    data = _member_json(folder, manifest, "asignacion.json")
    return {date.fromisoformat(d["date"]): str(d["group"]) for d in data["days"]}


# --- plan observado (D7) -------------------------------------------------------------------------


def observed_plan_report(
    workspace: Path,
    case_path: Path,
    plan_csv: Path,
    program_folder: Path,
    now: datetime | None = None,
) -> FieldResult:
    """Publica el plan medido en el video y su diferencia con el programa vigente (DEV03).

    Raises:
        CountImportError: si la hoja no es válida (todas las filas con problemas).
        TrazabilidadError: si el programa no está completo o cambió; RUN_EXISTS si ya existe.
        DomainError: si el caso no se puede leer o el programa es de otro caso.
    """
    case = read_case(case_path)
    data, samples = read_observed_plan(plan_csv, case)
    observed = summarize(samples, case)
    timing = reconstruct(case, read_current_program(program_folder, case))
    differences = compare(observed, timing.greens_s)
    body: dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": case.case_id,
        "case_sha256": canonical_sha256(case),
        "source": {"name": plan_csv.name, "sha256": hashlib.sha256(data).hexdigest()},
        "program_folder": program_folder.name,
        "program": {"cycle_s": timing.cycle_s, "greens_s": timing.greens_s},
        "observed": {
            "cycle_s": None if observed.cycle is None else _stats(observed.cycle),
            "greens_s": {group: _stats(stats) for group, stats in observed.greens.items()},
            "cycles_by_video": observed.cycles_by_video,
        },
        "difference_mean_s": {
            "cycle": None if observed.cycle is None else observed.cycle.mean - timing.cycle_s,
            "greens": differences,
        },
        "out_of_bounds": list(observed.out_of_bounds),
        "short_videos": list(observed.short_videos),
        "note": "Las restricciones peatonales no se modelan (decisión del 2026-11-10).",
    }
    warnings = [*observed.out_of_bounds]
    warnings.extend(
        f"el video {video} tiene menos de 5 ciclos seguidos medidos (D7)"
        for video in observed.short_videos
    )
    missing = sorted(set(timing.greens_s) - set(observed.greens))
    if missing:
        warnings.append(f"grupos sin medir: {', '.join(missing)}")
    folder = _publish(workspace, "plan", case.case_id, "plan_observado.json", body, now)
    return FieldResult(
        kind="plan",
        case_id=case.case_id,
        summary={
            "samples": len(samples),
            "cycle_mean_s": None if observed.cycle is None else observed.cycle.mean,
            "program_cycle_s": timing.cycle_s,
        },
        warnings=warnings,
        folder=_relative(workspace, folder),
    )


# --- medidas de la red (D6) ----------------------------------------------------------------------


def measure_report(workspace: Path, case_path: Path, now: datetime | None = None) -> FieldResult:
    """Publica las medidas de campo del caso frente a la red, sin cambiar la red.

    Raises:
        DomainError: INPUT_SCHEMA si el caso no tiene medidas, no son de este caso o no son
            válidas; lo que lance la lectura del caso.
        TrazabilidadError: RUN_EXISTS si ya existe.
    """
    case = read_case(case_path)
    path = case_path.parent / MEASURES_FILE
    try:
        measures = FieldMeasures.model_validate(read_json(path, "medidas", MAX_MEASURES_BYTES))
    except ValidationError as error:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "las medidas no son válidas", MEASURES_FILE
        ) from error
    if (measures.case_id, measures.case_version) != (case.case_id, case.case_version):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "las medidas son de otro caso o versión", MEASURES_FILE
        )
    rows = [
        {
            **measure.model_dump(mode="json"),
            "difference_m": None
            if measure.network_m is None
            else measure.observed_m - measure.network_m,
        }
        for measure in measures.measures
    ]
    body: dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": case.case_id,
        "case_sha256": canonical_sha256(case),
        "measures_sha256": sha256_file(path),
        "measures": rows,
        "note": "Solo se registra; la red no se cambia en DEV22 (D6). Cambiarla es una versión "
        "nueva del caso (DEV23).",
    }
    pending = [m.id for m in measures.measures if m.status == "por_confirmar"]
    folder = _publish(workspace, "medidas", case.case_id, "medidas.json", body, now)
    return FieldResult(
        kind="medidas",
        case_id=case.case_id,
        summary={"measures": len(rows), "pending": pending},
        warnings=[f"por confirmar: {', '.join(pending)}"] if pending else [],
        folder=_relative(workspace, folder),
    )


# --- ayudas --------------------------------------------------------------------------------------


def _inventory_days(folder: Path) -> tuple[_Published, dict[date, float]]:
    manifest = read_verified(folder, MANIFEST_FILE, _Published, lambda m: m.files)
    if "inventario.json" not in manifest.files:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la carpeta no es un inventario", "inventory")
    data = _member_json(folder, manifest, "inventario.json")
    days = {date.fromisoformat(day): float(s) for day, s in data["seconds_by_day"].items()}
    return manifest, days


def _assignment_rows(path: Path) -> list[tuple[date, str]]:
    _, records = read_records(path, 64 * 1024)
    if not records or [c.strip().lower() for c in records[0][:2]] != ["fecha", "grupo"]:
        raise CountImportError(
            [CountIssue(1, None, "el encabezado debe ser «fecha» y «grupo»")], "el reparto"
        )
    rows: list[tuple[date, str]] = []
    issues: list[CountIssue] = []
    for number, record in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in record):
            continue
        try:
            rows.append((date.fromisoformat(record[0].strip()), record[1].strip().lower()))
        except (ValueError, IndexError):
            issues.append(CountIssue(number, "fecha", "se espera AAAA-MM-DD y un grupo"))
    if issues:
        raise CountImportError(issues, "el reparto")
    return rows


def _member_json(folder: Path, manifest: _Published, name: str) -> dict[str, Any]:
    """Un archivo JSON de una carpeta ya verificada, comprobando otra vez su huella al leerlo."""
    raw = (folder / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest.files.get(name):
        raise TrazabilidadError(ErrorCode.HASH_MISMATCH, "un archivo fue modificado", name)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise DomainError(ErrorCode.INPUT_SCHEMA, f"{name} no es JSON válido", name) from error
    if not isinstance(data, dict):
        raise DomainError(ErrorCode.INPUT_SCHEMA, f"{name} no tiene el formato esperado", name)
    return cast("dict[str, Any]", data)


def _group_summary(assigned: list[tuple[date, str]]) -> dict[str, object]:
    return {
        group: sorted(day.isoformat() for day, g in assigned if g == group)
        for group in ("ajuste", "comprobacion")
    }


def _stats(stats: Stats) -> dict[str, float]:
    return {"count": stats.count, "mean": stats.mean, "min": stats.minimum, "max": stats.maximum}


def _publish(  # noqa: PLR0913, PLR0917  (destino, tipo, caso, archivo, contenido y momento)
    workspace: Path,
    kind: str,
    case_id: str,
    name: str,
    body: dict[str, Any],
    now: datetime | None,
) -> Path:
    if SAFE_FOLDER.fullmatch(case_id) is None:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "el ID del caso no sirve como nombre de carpeta", "case_id"
        )
    content = (json.dumps(body, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    digest = hashlib.sha256(content).hexdigest()
    moment = (utc_now() if now is None else now).astimezone(UTC)
    manifest = {
        "schema_version": "1.0.0",
        "created_at": moment.isoformat(),
        "case_id": case_id,
        "files": {name: digest},
    }
    final = (
        workspace / ROOTS[kind] / case_id / f"{moment:%Y%m%dT%H%M%SZ}_{digest[:SHORT_HASH_CHARS]}"
    )
    files = {name: content, MANIFEST_FILE: (json.dumps(manifest, indent=2) + "\n").encode("utf-8")}
    try:
        publish_files(final, files)
    except FileExistsError as error:
        raise TrazabilidadError(
            ErrorCode.RUN_EXISTS, "ya existe una publicación igual: repita el comando", final.name
        ) from error
    return final


def _relative(workspace: Path, folder: Path) -> str:
    return folder.relative_to(workspace).as_posix()
