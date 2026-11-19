"""Entradas del modelo a partir de la demanda y del caso (DEV16 F2, decisión D11 de F0; HU09).

Dos bloques, siempre en el mismo orden y leídos del caso, no del código:

- **vector** (D11 a): por cada movimiento, en el orden de ``case.json``, su flujo (veh/h) y la
  proporción de cada clase de vehículo, en el orden de ``vehicle_classes``;
- **resumen** (D11 b): por cada tramo verde **variable**, en el orden de ``slots``, la suma de los
  flujos de los movimientos que tienen luz verde (``G`` o ``g``) en ese tramo. No se aprende nada
  de los datos: se calcula igual para cualquier cruce con su ``case.json``.

Las salidas son los tramos variables, en el orden de ``slots``. **No se imputa nada** (documento
01): un movimiento que falta, o con flujo y sin composición, es un error. Dos casos no son datos
faltantes y se codifican sin estimar nada:

- un movimiento con flujo 0 no trae composición (SCEN-C03): sus proporciones valen 0, porque no
  hay vehículos de ninguna clase;
- una clase que no aparece en una composición que suma 1 tiene, por fuerza, proporción 0.
"""

import math
from collections.abc import Sequence

from semaforo.dominio.case import Case
from semaforo.dominio.case_rules import EPSILON
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import DemandRow

__all__ = [
    "GREEN",
    "FeatureError",
    "demand_inputs",
    "input_order",
    "output_order",
    "served_movements",
    "summary_order",
    "vector_order",
]

GREEN = frozenset("Gg")
SHARE_TOLERANCE = EPSILON  # la misma de SCEN-C03


class FeatureError(DomainError):
    """La demanda no sirve como entrada del modelo (falta algo o sobra algo)."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(ErrorCode.INPUT_SCHEMA, message, field)


def output_order(case: Case) -> list[str]:
    """Los tramos variables que predice el modelo, en el orden del caso."""
    return [slot.id for slot in case.slots if slot.kind == "variable"]


def vector_order(case: Case) -> list[str]:
    """Nombres del bloque vector: ``<movimiento>.flow_vph`` y ``<movimiento>.share.<clase>``."""
    names: list[str] = []
    for movement in case.movements:
        names.append(f"{movement.id}.flow_vph")
        names.extend(f"{movement.id}.share.{kind}" for kind in case.vehicle_classes)
    return names


def summary_order(case: Case) -> list[str]:
    """Nombres del bloque resumen: ``<tramo>.served_flow_vph`` por tramo variable."""
    return [f"{slot}.served_flow_vph" for slot in output_order(case)]


def input_order(case: Case) -> list[str]:
    """Todas las entradas: el vector y después el resumen."""
    return [*vector_order(case), *summary_order(case)]


def served_movements(case: Case) -> dict[str, list[str]]:
    """Por tramo variable, los movimientos que tienen luz verde en él (en el orden del caso)."""
    served: dict[str, list[str]] = {}
    for slot in case.slots:
        if slot.kind != "variable":
            continue
        states = {state.tls_id: state.state for state in slot.states}
        served[slot.id] = [
            movement.id
            for movement in case.movements
            if movement.tls_id in states
            and any(
                index < len(states[movement.tls_id]) and states[movement.tls_id][index] in GREEN
                for index in movement.link_indices
            )
        ]
    return served


def _rows_by_movement(case: Case, demand: Sequence[DemandRow]) -> dict[str, DemandRow]:
    known = {movement.id for movement in case.movements}
    rows: dict[str, DemandRow] = {}
    for row in demand:
        if row.movement_id not in known:
            raise FeatureError(f"el movimiento «{row.movement_id}» no es del caso", "demand")
        if row.movement_id in rows:
            raise FeatureError(f"el movimiento «{row.movement_id}» está repetido", "demand")
        rows[row.movement_id] = row
    missing = [movement.id for movement in case.movements if movement.id not in rows]
    if missing:
        raise FeatureError(f"faltan movimientos y no se imputan: {', '.join(missing)}", "demand")
    return rows


def _shares(case: Case, row: DemandRow) -> list[float]:
    composition = row.composition
    if composition is None:
        if row.flow_vph > 0:
            raise FeatureError(
                f"el movimiento «{row.movement_id}» tiene flujo y no trae su composición; "
                "no se imputa",
                "demand",
            )
        # Sin vehículos no hay composición que medir (SCEN-C03): ninguna clase tiene vehículos.
        return [0.0] * len(case.vehicle_classes)
    unknown = sorted(set(composition) - set(case.vehicle_classes))
    if unknown:
        raise FeatureError(
            f"la composición de «{row.movement_id}» tiene clases que el caso no tiene: "
            f"{', '.join(unknown)}",
            "demand",
        )
    total = math.fsum(composition.values())
    if not math.isclose(total, 1.0, abs_tol=SHARE_TOLERANCE):
        raise FeatureError(
            f"las proporciones de «{row.movement_id}» suman {total} y deben sumar 1", "demand"
        )
    # Las proporciones suman 1, así que una clase que no aparece tiene proporción 0: no se imputa.
    return [float(composition.get(kind, 0.0)) for kind in case.vehicle_classes]


def demand_inputs(case: Case, demand: Sequence[DemandRow]) -> list[float]:
    """Las entradas de una demanda, en el orden de ``input_order(case)``.

    Raises:
        FeatureError: si falta o sobra un movimiento, falta una composición o una clase, o algún
            valor no es finito.
    """
    rows = _rows_by_movement(case, demand)
    values: list[float] = []
    for movement in case.movements:
        row = rows[movement.id]
        values.append(float(row.flow_vph))
        values.extend(_shares(case, row))
    for movements in served_movements(case).values():
        values.append(math.fsum(float(rows[movement].flow_vph) for movement in movements))
    if not all(math.isfinite(value) for value in values):
        raise FeatureError("la demanda tiene valores que no son números finitos", "demand")
    return values
