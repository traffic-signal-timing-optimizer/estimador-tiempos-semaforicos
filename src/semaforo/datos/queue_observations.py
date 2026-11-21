"""Colas contadas en el video al terminar el rojo (DEV23 F1; D1 de F0, respuesta del PO).

El software de video no da tiempos por vehículo, así que el desempeño se compara por cola: en
algunos ciclos, el PO cuenta cuántos vehículos esperan detenidos en un acceso en el instante en
que termina su rojo. La hoja «Colas» (guardada como CSV) tiene, por fila: el video, el número de
ciclo, la línea de entrada del acceso, la hora del fin del rojo en el reloj del video, los
vehículos detenidos y si la cola seguía más allá de la imagen.

Una cola que sale de la imagen es mayor que la contada: se informa aparte y **no entra** al
promedio, que solo usa los ciclos con la cola completa a la vista.

Con el inventario (hora de inicio de cada video) cada fin de rojo se pasa a hora de Lima y se
asigna al periodo de aforo que lo contiene. Lo que no cae en ningún periodo se informa.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from statistics import fmean

from semaforo.datos.importer import CountImportError, CountIssue, read_records
from semaforo.datos.video_inventory import column_key, nfc

__all__ = [
    "QueueAggregate",
    "QueueCycle",
    "aggregate_queues",
    "read_queue_cycles",
]

MAX_QUEUE_BYTES = 1024 * 1024
SUBJECT = "las colas observadas"
CLOCK = re.compile(r"^(\d{1,2}):([0-5]\d):([0-5]\d)$")
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
COLUMNS = (
    "video_id",
    "ciclo n.º",
    "línea de entrada",
    "fin del rojo",
    "vehículos detenidos",
    "la cola sale de la imagen",
)
YES_NO = {"sí": True, "si": True, "no": False}


@dataclass(frozen=True)
class QueueCycle:
    """Una cola contada: video, ciclo, línea, segundo del video, vehículos y si se salía."""

    line: int
    video_id: str
    cycle: int
    entry_line: str
    clock_s: int
    vehicles: int
    beyond_view: bool


@dataclass(frozen=True)
class QueueAggregate:
    """Cola media por (periodo, línea) con los ciclos completos, y lo que quedó fuera."""

    means: dict[tuple[str, str], float]
    cycles: dict[tuple[str, str], int]
    beyond_view: dict[tuple[str, str], int]
    unassigned: tuple[str, ...]


def read_queue_cycles(path: Path, entry_lines: set[str]) -> tuple[bytes, list[QueueCycle]]:
    """Los bytes leídos y las colas validadas; las filas vacías se saltan.

    Raises:
        CountImportError: si la hoja no se puede leer o tiene problemas; lleva todos.
    """
    data, records = read_records(path, MAX_QUEUE_BYTES)
    if not records:
        raise CountImportError([CountIssue(1, None, "la hoja está vacía")], SUBJECT)
    columns = {column_key(name): index for index, name in enumerate(records[0])}
    absent = [name for name in COLUMNS if name not in columns]
    if absent:
        raise CountImportError(
            [CountIssue(1, None, f"faltan las columnas {absent} en el encabezado")], SUBJECT
        )
    issues: list[CountIssue] = []
    cycles: list[QueueCycle] = []
    seen: dict[tuple[str, int, str], int] = {}
    for number, record in enumerate(records[1:], start=2):
        values = {
            name: (nfc(record[columns[name]]).strip() if columns[name] < len(record) else "")
            for name in COLUMNS
        }
        if not any(values.values()):
            continue
        cycle = _cycle(number, values, entry_lines, issues)
        if cycle is None:
            continue
        key = (cycle.video_id, cycle.cycle, cycle.entry_line)
        if key in seen:
            issues.append(
                CountIssue(number, "línea de entrada", f"esa cola ya está en la línea {seen[key]}")
            )
            continue
        seen[key] = number
        cycles.append(cycle)
    if issues:
        raise CountImportError(issues, SUBJECT)
    if not cycles:
        raise CountImportError([CountIssue(None, None, "no hay ninguna cola")], SUBJECT)
    return data, cycles


def aggregate_queues(
    cycles: Sequence[QueueCycle],
    video_starts: Mapping[str, datetime],
    periods: Mapping[str, tuple[datetime, datetime]],
) -> QueueAggregate:
    """Cola media por (periodo, línea), con los ciclos cuya cola se ve completa.

    ``video_starts`` da la hora de Lima del segundo 0 de cada video (del inventario) y
    ``periods`` el inicio y el fin de cada periodo de aforo.
    """
    counts: dict[tuple[str, str], list[int]] = {}
    beyond: dict[tuple[str, str], int] = {}
    unassigned: list[str] = []
    for cycle in cycles:
        start = video_starts.get(cycle.video_id)
        if start is None:
            unassigned.append(
                f"línea {cycle.line}: el video {cycle.video_id} no está en el inventario"
            )
            continue
        moment = start + timedelta(seconds=cycle.clock_s)
        period = next((p for p, (a, b) in sorted(periods.items()) if a <= moment < b), None)
        if period is None:
            unassigned.append(f"línea {cycle.line}: {moment.isoformat()} no cae en ningún periodo")
            continue
        key = (period, cycle.entry_line)
        if cycle.beyond_view:
            beyond[key] = beyond.get(key, 0) + 1
        else:
            counts.setdefault(key, []).append(cycle.vehicles)
    return QueueAggregate(
        means={key: fmean(values) for key, values in sorted(counts.items())},
        cycles={key: len(values) for key, values in sorted(counts.items())},
        beyond_view=dict(sorted(beyond.items())),
        unassigned=tuple(unassigned),
    )


def _cycle(
    number: int, values: dict[str, str], entry_lines: set[str], issues: list[CountIssue]
) -> QueueCycle | None:
    before = len(issues)
    for name in COLUMNS:
        if not values[name]:
            issues.append(CountIssue(number, name, "campo obligatorio vacío"))
    if len(issues) != before:
        return None
    video, line = values["video_id"], values["línea de entrada"]
    if SAFE_ID.fullmatch(video) is None:
        issues.append(CountIssue(number, "video_id", "código de video no válido"))
    if line not in entry_lines:
        issues.append(
            CountIssue(
                number,
                "línea de entrada",
                f"{line!r} no es una línea de entrada del conteo de campo "
                f"({', '.join(sorted(entry_lines))})",
            )
        )
    cycle_text, vehicles_text = values["ciclo n.º"], values["vehículos detenidos"]
    if not cycle_text.isdigit() or int(cycle_text) < 1:
        issues.append(CountIssue(number, "ciclo n.º", "el ciclo es un número entero desde 1"))
    if not vehicles_text.isdigit():
        issues.append(
            CountIssue(number, "vehículos detenidos", "un número entero de 0 en adelante")
        )
    match = CLOCK.fullmatch(values["fin del rojo"])
    if match is None:
        issues.append(CountIssue(number, "fin del rojo", "hora no válida; se espera hh:mm:ss"))
    beyond = YES_NO.get(values["la cola sale de la imagen"].lower())
    if beyond is None:
        issues.append(CountIssue(number, "la cola sale de la imagen", "se espera «sí» o «no»"))
    if len(issues) != before or match is None or beyond is None:
        return None
    clock = int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3])
    return QueueCycle(number, video, int(cycle_text), line, clock, int(vehicles_text), beyond)
