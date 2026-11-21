"""Aforos por pares de líneas del software de video (DEV22 F1; decisiones D11 y D12 del PO).

El software de análisis de video no ve carriles: entrega, por periodo y clase, cuántos vehículos
entraron por una línea y salieron por otra. Este módulo valida ese archivo con las mismas reglas
que el de movimientos (DEV04) y lo convierte en filas por movimiento, repartiendo cada par entre
sus carriles con la regla del conteo de campo del caso. El resultado es un ``CountsFile`` que lleva
la huella del archivo **original** por pares, así que todo lo que sigue (normalización, calidad,
cobertura) se puede rastrear hasta lo que entregó el PO.

Formato: CSV UTF-8 con encabezado exacto ``PAIR_HEADER``; fechas ISO 8601 con zona; ``end``
posterior a ``start``; la clave lógica es ``observation_id``, ``linea_entrada``,
``linea_salida`` y ``vehicle_class``. Un par que no existe en el conteo de campo es un error de
conteo y rechaza el archivo (no hay vueltas en U ni giros prohibidos que contar). Como en DEV04,
una sola fila mala rechaza el archivo entero y el error dice todas las filas con problemas; un
par que falta en un periodo deja ese periodo incompleto, nunca se rellena con cero.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from semaforo.datos.importer import (
    MAX_COUNTS_BYTES,
    CountImportError,
    CountIssue,
    CountRow,
    CountsFile,
    parse_count,
    parse_instant,
    read_records,
)
from semaforo.dominio.case import Case
from semaforo.dominio.field_count import CountPair, FieldCount, count_pairs, split_equally

__all__ = [
    "PAIR_HEADER",
    "PairCountsFile",
    "PairRow",
    "is_pair_file",
    "read_pair_counts",
]

PAIR_HEADER = (
    "case_id",
    "observation_id",
    "source_id",
    "start",
    "end",
    "linea_entrada",
    "linea_salida",
    "vehicle_class",
    "count",
)


@dataclass(frozen=True)
class PairRow:
    """Una fila validada del archivo por pares."""

    line: int
    observation_id: str
    source_id: str
    start: datetime
    end: datetime
    entry: str
    exit: str
    vehicle_class: str
    count: int


@dataclass(frozen=True)
class PairCountsFile:
    """El archivo por pares validado y su conversión a filas por movimiento."""

    pairs: tuple[CountPair, ...]
    rows: tuple[PairRow, ...]
    counts: CountsFile
    split_rule: str


def is_pair_file(path: Path, max_bytes: int = MAX_COUNTS_BYTES) -> bool:
    """True si el encabezado de ``path`` es el del formato por pares.

    Raises:
        CountImportError: si el archivo no se puede leer como CSV.
    """
    _, records = read_records(path, max_bytes)
    return bool(records) and tuple(records[0]) == PAIR_HEADER


def read_pair_counts(
    path: Path, case: Case, field_count: FieldCount, max_bytes: int = MAX_COUNTS_BYTES
) -> PairCountsFile:
    """Lee, valida y reparte ``path`` frente a ``case`` y su conteo de campo.

    Raises:
        FieldCountInvalidError: si el conteo de campo no sirve para el caso.
        CountImportError: si el archivo no se puede leer, tiene otro encabezado o alguna fila no
            cumple las reglas. Lleva todos los problemas.
    """
    pairs = count_pairs(case, field_count)
    data, records = read_records(path, max_bytes)
    if not records or tuple(records[0]) != PAIR_HEADER:
        found = records[0] if records else []
        missing = [name for name in PAIR_HEADER if name not in found]
        extra = [name for name in found if name not in PAIR_HEADER]
        raise CountImportError(
            [
                CountIssue(
                    1,
                    None,
                    "el encabezado no es el del formato por pares de líneas; faltan "
                    f"{missing} y sobran {extra}",
                )
            ]
        )
    known = {(pair.entry, pair.exit): pair for pair in pairs}
    issues: list[CountIssue] = []
    rows: list[PairRow] = []
    windows: dict[str, tuple[datetime, datetime]] = {}
    keys: dict[tuple[str, str, str, str], int] = {}
    for number, record in enumerate(records[1:], start=2):
        if not record:
            continue
        row = _row(number, record, case, known, issues)
        if row is None:
            continue
        window = windows.setdefault(row.observation_id, (row.start, row.end))
        if window != (row.start, row.end):
            issues.append(
                CountIssue(
                    number,
                    "start",
                    f"el periodo {row.observation_id!r} tiene otro inicio o fin que en su "
                    "primera fila",
                )
            )
            continue
        key = (row.observation_id, row.entry, row.exit, row.vehicle_class)
        if key in keys:
            issues.append(
                CountIssue(
                    number,
                    "observation_id",
                    f"la clave {key} ya aparece en la línea {keys[key]}; un duplicado no se "
                    "suma en silencio",
                )
            )
            continue
        keys[key] = number
        rows.append(row)
    if issues:
        raise CountImportError(issues)
    counts = CountsFile(
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        case_id=case.case_id,
        rows=tuple(item for row in rows for item in _split(row, known[row.entry, row.exit])),
    )
    return PairCountsFile(
        pairs=pairs, rows=tuple(rows), counts=counts, split_rule=field_count.split_rule
    )


def _split(row: PairRow, pair: CountPair) -> tuple[CountRow, ...]:
    shares = split_equally(row.count, len(pair.movements))
    return tuple(
        CountRow(
            line=row.line,
            observation_id=row.observation_id,
            source_id=row.source_id,
            start=row.start,
            end=row.end,
            movement_id=movement,
            vehicle_class=row.vehicle_class,
            count=share,
        )
        for movement, share in zip(pair.movements, shares, strict=True)
    )


def _row(
    number: int,
    record: list[str],
    case: Case,
    known: dict[tuple[str, str], CountPair],
    issues: list[CountIssue],
) -> PairRow | None:
    """La fila validada, o None si tiene problemas (que se agregan a ``issues``)."""
    if len(record) != len(PAIR_HEADER):
        issues.append(
            CountIssue(
                number, None, f"la fila tiene {len(record)} campos y se esperan {len(PAIR_HEADER)}"
            )
        )
        return None
    values = dict(zip(PAIR_HEADER, record, strict=True))
    before = len(issues)
    for name in PAIR_HEADER:
        if not values[name].strip():
            issues.append(CountIssue(number, name, "campo obligatorio vacío"))
    if values["case_id"] and values["case_id"] != case.case_id:
        issues.append(
            CountIssue(
                number,
                "case_id",
                f"el aforo es del caso {values['case_id']!r} y se importa en {case.case_id!r}",
            )
        )
    entry, exit_ = values["linea_entrada"], values["linea_salida"]
    if entry and exit_ and (entry, exit_) not in known:
        issues.append(
            CountIssue(
                number,
                "linea_salida",
                f"el par {entry!r} a {exit_!r} no existe en el conteo de campo del caso; "
                "es un error de conteo (por ejemplo, una vuelta en U o un giro prohibido)",
            )
        )
    if values["vehicle_class"] and values["vehicle_class"] not in case.vehicle_classes:
        issues.append(
            CountIssue(
                number,
                "vehicle_class",
                f"la clase {values['vehicle_class']!r} no existe en el caso",
            )
        )
    start = parse_instant(number, "start", values["start"], issues)
    end = parse_instant(number, "end", values["end"], issues)
    if start is not None and end is not None and end <= start:
        issues.append(CountIssue(number, "end", "el fin debe ser posterior al inicio"))
    count = parse_count(number, values["count"], issues)
    if len(issues) != before or start is None or end is None or count is None:
        return None
    return PairRow(
        line=number,
        observation_id=values["observation_id"],
        source_id=values["source_id"],
        start=start,
        end=end,
        entry=entry,
        exit=exit_,
        vehicle_class=values["vehicle_class"],
        count=count,
    )
