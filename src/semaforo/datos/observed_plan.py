"""Plan del semáforo medido en el video (DEV22; D7 de F0 y DEC03).

El PO anota en la hoja «Plan observado» el inicio y el fin del verde de cada grupo, ciclo por
ciclo, con el reloj del video. Este módulo valida esa hoja (guardada como CSV) y calcula:

- el verde de cada grupo en cada ciclo (fin menos inicio);
- el ciclo: lo que pasa entre el inicio del verde de un grupo y su inicio en el ciclo siguiente,
  medido solo entre ciclos con números seguidos del mismo video;
- por grupo, el promedio, el mínimo y el máximo, y si alguna medida cae fuera de los límites del
  caso.

La comparación con el programa vigente (DEV03) la hace el comando. Las notas libres no se leen.
Las restricciones peatonales no se modelan (decisión del 2026-11-10).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from semaforo.datos.importer import CountImportError, CountIssue, read_records
from semaforo.datos.video_inventory import column_key, nfc
from semaforo.dominio.case import Case

__all__ = [
    "MIN_CYCLES",
    "GreenSample",
    "ObservedPlan",
    "Stats",
    "compare",
    "read_observed_plan",
    "summarize",
]

MAX_PLAN_BYTES = 1024 * 1024
MIN_CYCLES = 5
"""Ciclos seguidos que pide D7 por video."""
SUBJECT = "el plan observado"
CLOCK = re.compile(r"^(\d{1,2}):([0-5]\d):([0-5]\d)$")
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
COLUMNS = ("video_id", "ciclo n.º", "grupo de verde", "inicio del verde", "fin del verde")


@dataclass(frozen=True)
class GreenSample:
    """Un verde medido: video, número de ciclo, grupo, inicio y duración (segundos del video)."""

    line: int
    video_id: str
    cycle: int
    group_id: str
    start_s: int
    green_s: int


@dataclass(frozen=True)
class Stats:
    """Promedio, mínimo, máximo y cantidad de medidas."""

    count: int
    mean: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class ObservedPlan:
    """Lo que se deduce de las medidas."""

    greens: dict[str, Stats]
    cycle: Stats | None
    out_of_bounds: tuple[str, ...]
    cycles_by_video: dict[str, int]
    short_videos: tuple[str, ...]


def read_observed_plan(path: Path, case: Case) -> tuple[bytes, list[GreenSample]]:
    """Los bytes leídos y las medidas validadas; las filas vacías se saltan.

    Raises:
        CountImportError: si la hoja no se puede leer o tiene problemas; lleva todos.
    """
    data, records = read_records(path, MAX_PLAN_BYTES)
    if not records:
        raise CountImportError([CountIssue(1, None, "la hoja está vacía")], SUBJECT)
    columns = {column_key(name): index for index, name in enumerate(records[0])}
    absent = [name for name in COLUMNS if name not in columns]
    if absent:
        raise CountImportError(
            [CountIssue(1, None, f"faltan las columnas {absent} en el encabezado")], SUBJECT
        )
    groups = {group.id for group in case.green_groups if group.purpose == "vehicle"}
    issues: list[CountIssue] = []
    samples: list[GreenSample] = []
    seen: dict[tuple[str, int, str], int] = {}
    for number, record in enumerate(records[1:], start=2):
        values = {
            name: (nfc(record[columns[name]]).strip() if columns[name] < len(record) else "")
            for name in COLUMNS
        }
        if not any(values.values()):
            continue
        sample = _sample(number, values, groups, issues)
        if sample is None:
            continue
        key = (sample.video_id, sample.cycle, sample.group_id)
        if key in seen:
            issues.append(
                CountIssue(number, "grupo de verde", f"ese verde ya está en la línea {seen[key]}")
            )
            continue
        seen[key] = number
        samples.append(sample)
    if issues:
        raise CountImportError(issues, SUBJECT)
    if not samples:
        raise CountImportError([CountIssue(None, None, "no hay ninguna medida")], SUBJECT)
    return data, samples


def summarize(samples: list[GreenSample], case: Case) -> ObservedPlan:
    """Verdes y ciclo medidos, por grupo, con lo que sale de los límites del caso."""
    by_group: dict[str, list[float]] = {}
    for sample in samples:
        by_group.setdefault(sample.group_id, []).append(sample.green_s)
    starts: dict[tuple[str, str], dict[int, int]] = {}
    for sample in samples:
        starts.setdefault((sample.video_id, sample.group_id), {})[sample.cycle] = sample.start_s
    cycles: list[float] = []
    for by_cycle in starts.values():
        cycles.extend(
            by_cycle[n + 1] - by_cycle[n]
            for n in sorted(by_cycle)
            if n + 1 in by_cycle and by_cycle[n + 1] > by_cycle[n]
        )
    bounds = {group.id: (group.min_s, group.max_s) for group in case.green_groups}
    out = [
        f"{group}: un verde de {value:g} s está fuera de {low:g} a {high:g} s"
        for group, values in sorted(by_group.items())
        for value in sorted(set(values))
        for low, high in [bounds[group]]
        if not low <= value <= high
    ]
    if cycles:
        out.extend(
            f"ciclo: una medida de {value:g} s está fuera de {case.cycle_s.min:g} a "
            f"{case.cycle_s.max:g} s"
            for value in sorted(set(cycles))
            if not case.cycle_s.min <= value <= case.cycle_s.max
        )
    per_video: dict[str, set[int]] = {}
    for sample in samples:
        per_video.setdefault(sample.video_id, set()).add(sample.cycle)
    counts = {video: _longest_run(numbers) for video, numbers in sorted(per_video.items())}
    return ObservedPlan(
        greens={group: _stats(values) for group, values in sorted(by_group.items())},
        cycle=_stats(cycles) if cycles else None,
        out_of_bounds=tuple(out),
        cycles_by_video=counts,
        short_videos=tuple(video for video, run in counts.items() if run < MIN_CYCLES),
    )


def compare(observed: ObservedPlan, program_greens: Mapping[str, float]) -> dict[str, float]:
    """Diferencia del verde promedio medido menos el del programa, por grupo medido."""
    return {
        group: stats.mean - program_greens[group]
        for group, stats in observed.greens.items()
        if group in program_greens
    }


def _longest_run(numbers: set[int]) -> int:
    """La racha más larga de ciclos con números seguidos."""
    best = run = 0
    previous: int | None = None
    for number in sorted(numbers):
        run = run + 1 if previous is not None and number == previous + 1 else 1
        best = max(best, run)
        previous = number
    return best


def _stats(values: list[float]) -> Stats:
    return Stats(len(values), fmean(values), min(values), max(values))


def _clock(number: int, field: str, text: str, issues: list[CountIssue]) -> int | None:
    match = CLOCK.fullmatch(text)
    if match is None:
        issues.append(CountIssue(number, field, f"hora no válida {text!r}; se espera hh:mm:ss"))
        return None
    return int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3])


def _sample(
    number: int, values: dict[str, str], groups: set[str], issues: list[CountIssue]
) -> GreenSample | None:
    before = len(issues)
    for name in COLUMNS:
        if not values[name]:
            issues.append(CountIssue(number, name, "campo obligatorio vacío"))
    if len(issues) != before:
        return None
    video, group = values["video_id"], values["grupo de verde"]
    if SAFE_ID.fullmatch(video) is None:
        issues.append(CountIssue(number, "video_id", "código de video no válido"))
    if group not in groups:
        issues.append(
            CountIssue(
                number, "grupo de verde", f"el grupo {group!r} no es un grupo vehicular del caso"
            )
        )
    cycle_text = values["ciclo n.º"]
    if not cycle_text.isdigit() or int(cycle_text) < 1:
        issues.append(CountIssue(number, "ciclo n.º", "el ciclo es un número entero desde 1"))
    start = _clock(number, "inicio del verde", values["inicio del verde"], issues)
    end = _clock(number, "fin del verde", values["fin del verde"], issues)
    if start is not None and end is not None and end <= start:
        issues.append(CountIssue(number, "fin del verde", "el fin debe ser posterior al inicio"))
    if len(issues) != before or start is None or end is None:
        return None
    return GreenSample(number, video, int(cycle_text), group, start, end - start)
