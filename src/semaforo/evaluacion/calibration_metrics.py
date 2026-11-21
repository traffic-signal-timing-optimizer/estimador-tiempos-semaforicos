"""Lo que la calibración mide en una corrida de SUMO (DEV23 F1; D1 y D4 de F0).

Se mide **lo mismo que se observa en el video**:

- **Volumen:** los vehículos de cada movimiento que cruzan su línea de parada dentro del intervalo
  de medición. Un vehículo cruza cuando deja de estar en un carril de entrada de su movimiento,
  sea porque pasó a otro carril o porque salió de la zona registrada en la FCD. Los que siguen en
  el carril de entrada al final no cruzaron. Cuentan también los del calentamiento que cruzan en
  el intervalo, como en el video.
- **Cola al terminar el rojo:** los vehículos detenidos del acceso (la serie de cola de DEV19, con
  el umbral de velocidad del protocolo) en el instante en que empieza el verde de su grupo. El
  programa empieza en el segundo 0 de la corrida con desfase 0 (``compile_program``), así que los
  verdes empiezan en ``k·ciclo + inicio de la ventana del grupo``.

Limitación declarada: un vehículo teletransportado desaparece de la FCD y cuenta como cruce; el
resumen de la corrida dice cuántos teletransportes hubo.
"""

from bisect import bisect_left
from collections.abc import Iterable, Mapping
from pathlib import Path
from statistics import fmean

from semaforo.dominio.case import Case
from semaforo.dominio.timing import Timing
from semaforo.evaluacion.fcd import FcdRecord, read_fcd
from semaforo.evaluacion.metrics import MAX_FCD_BYTES, QueueSeries

__all__ = ["count_crossings", "green_starts", "queue_at_greens"]


def green_starts(timing: Timing, group_id: str, start_s: float, end_s: float) -> list[float]:
    """Los instantes en que empieza el verde de ``group_id`` dentro de [start_s, end_s)."""
    group = next(g for g in timing.groups if g.group_id == group_id)
    cycle = timing.cycle_s
    times: list[float] = []
    for window in group.windows:
        first = int((start_s - window.start_s) // cycle) if cycle > 0 else 0
        k = max(first, 0)
        while (moment := window.start_s + k * cycle) < end_s:
            if moment >= start_s:
                times.append(moment)
            k += 1
    return sorted(times)


def queue_at_greens(series: QueueSeries, access: str, times: Iterable[float]) -> float | None:
    """Cola media del acceso en los instantes dados (el primer paso de la FCD en o después de
    cada uno). None si no hay ningún instante con un paso registrado.

    Un acceso que no aparece en la serie no tuvo vehículos detenidos en ningún paso: cuenta 0.
    """
    counts = series.vehicles_by_access.get(access)
    values: list[float] = []
    for moment in times:
        index = bisect_left(series.times_s, moment)
        if index >= len(series.times_s):
            continue
        values.append(0.0 if counts is None else float(counts[index]))
    return fmean(values) if values else None


def count_crossings(
    fcd: Path,
    case: Case,
    movement_of: Mapping[str, str],
    window: tuple[float, float],
    max_bytes: int = MAX_FCD_BYTES,
) -> dict[str, int]:
    """Vehículos de cada movimiento que cruzan su línea de parada en ``window`` [inicio, fin).

    ``movement_of`` da el movimiento de cada vehículo (la cohorte conciliada de la corrida).

    Raises:
        CasoError: lo que lanza ``read_fcd`` si la FCD no se puede leer.
    """
    start_s, end_s = window
    incoming = {m.id: set(m.incoming_lanes) for m in case.movements}
    waiting: set[str] = set()
    counts = {m.id: 0 for m in case.movements}

    def on_step(time_s: float, records: list[FcdRecord]) -> None:
        here = {r.vehicle_id: r.lane for r in records}
        for vehicle in list(waiting):
            movement = movement_of.get(vehicle)
            lane = here.get(vehicle)
            if movement is None or lane in incoming[movement]:
                continue
            waiting.discard(vehicle)
            if start_s <= time_s < end_s:
                counts[movement] += 1
        for vehicle, lane in here.items():
            movement = movement_of.get(vehicle)
            if movement is not None and lane in incoming[movement]:
                waiting.add(vehicle)

    read_fcd(fcd, max_bytes, on_step)
    return counts
