"""Calibración de SUMO: parámetros, candidatos, errores y la puerta ENT2 (DEV23 F1).

Reglas puras, sin SUMO ni archivos. Lo que dice la documentación (03 Pruebas, «Calibración y
validación»; HU05; QA11 y QA12) y lo que aprobó el PO en DEV23 F0:

- **Parámetros (D2):** pocos, con rango, valor inicial y fuente. Por omisión, el tiempo de
  reacción, la distancia mínima, la aceleración y la imperfección de autos y motos.
- **Candidatos (D3):** un muestreo por hipercubo latino. Cada rango se parte en tantos tramos
  iguales como candidatos y cada candidato cae en un tramo distinto de cada parámetro, así que
  cubren el rango parejo. Repetible con una semilla. El candidato 0 son los valores iniciales.
- **Error (D4, con P2 aprobada tras el ensayo de F3):**
  - volumen por unidad (par de líneas) y periodo, con el **error ponderado**: la suma de las
    diferencias dividida entre la suma de lo observado. Así un par de 5 vehículos no pesa lo
    mismo que uno de 300. El error relativo medio y el GEH se informan como datos aparte;
  - cola al terminar el rojo, por acceso y periodo, con el error absoluto en vehículos.
  Se combinan en una puntuación con pesos fijados antes de mirar los resultados.
- **Rango en vez de valor (acordado con el PO tras el ensayo sin saturar):** cada parámetro se
  informa con el rango de los equivalentes. Si ese rango cubre más de la mitad del rango de
  búsqueda, el parámetro queda «no identificado con estos datos» (``parameter_ranges``).
- **Empate dentro del ruido (P3):** los candidatos cuya puntuación no se aleja del más bajo más
  que la variación de la puntuación entre realizaciones son **equivalentes**; entre ellos se
  elige el más cercano a los valores iniciales (``choose``).
- **Puerta ENT2 (D5 y D6, QA12):** el cierre se bloquea si un día de comprobación se usó para
  ajustar, si falta la medida de cola en la comprobación o si no hay criterios congelados.
"""

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean
from typing import Literal, Self

from pydantic import Field, model_validator

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Identifier, Version

__all__ = [
    "CALIBRATION_ATTRIBUTES",
    "CalibrationConfig",
    "CalibrationObservations",
    "CalibrationPeriod",
    "Choice",
    "Criteria",
    "DemandFlow",
    "ParameterRange",
    "ParameterSpec",
    "QueuePoint",
    "QueueSummary",
    "ScoreWeights",
    "VolumeSummary",
    "choose",
    "distance_to_initial",
    "ent2_issues",
    "geh",
    "parameter_ranges",
    "parameter_table",
    "queue_summary",
    "sample_candidates",
    "score",
    "volume_summary",
]

CALIBRATION_ATTRIBUTES = frozenset(
    {"tau", "minGap", "accel", "decel", "sigma", "speedFactor", "maxSpeed"}
)
"""Atributos de un tipo de vehículo de SUMO que la calibración puede mover."""


class ParameterSpec(FrozenModel):
    """Un parámetro ajustable: clase, atributo, rango, valor inicial y fuente."""

    vehicle_class: Identifier
    attribute: Literal["tau", "minGap", "accel", "decel", "sigma", "speedFactor", "maxSpeed"]
    min: float = Field(ge=0)
    max: float = Field(gt=0)
    initial: float = Field(ge=0)
    source: str = Field(min_length=1, max_length=400)

    @model_validator(mode="after")
    def _inside(self) -> Self:
        if not self.min < self.max:
            raise ValueError("el mínimo debe ser menor que el máximo")
        if not self.min <= self.initial <= self.max:
            raise ValueError("el valor inicial debe estar dentro del rango")
        return self


class QueuePoint(FrozenModel):
    """Dónde se compara la cola: la línea de entrada, su acceso y el grupo de verde que lo sirve."""

    entry_line: Identifier
    approach_id: Identifier
    green_group: Identifier


class ScoreWeights(FrozenModel):
    """Pesos de la puntuación, fijados antes de mirar los resultados."""

    volume: float = Field(ge=0)
    queue: float = Field(ge=0)

    @model_validator(mode="after")
    def _some(self) -> Self:
        if self.volume + self.queue <= 0:
            raise ValueError("algún peso debe ser mayor que cero")
        return self


class Criteria(FrozenModel):
    """Tolerancias para declarar válida la representación (D5). Las fija el PO con el asesor."""

    max_volume_weighted_error: float = Field(gt=0)
    max_mean_queue_abs_error_veh: float = Field(gt=0)
    approved_by: str = Field(min_length=1, max_length=120)
    approved_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    evidence: str = Field(min_length=1, max_length=400)


class CalibrationConfig(FrozenModel):
    """Configuración de la calibración de un caso (``calibracion.json``, versión 1.0.0)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: Identifier
    case_version: Version
    parameters: list[ParameterSpec] = Field(min_length=1)
    queue_points: list[QueuePoint] = Field(min_length=1)
    weights: ScoreWeights
    candidates: int = Field(ge=1, le=500)
    sumo_seeds: list[int] = Field(min_length=1, max_length=20)
    sample_seed: int = Field(ge=0)
    evidence: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        keys = [(p.vehicle_class, p.attribute) for p in self.parameters]
        if len(set(keys)) != len(keys):
            raise ValueError("un parámetro se repite")
        lines = [q.entry_line for q in self.queue_points]
        if len(set(lines)) != len(lines):
            raise ValueError("una línea de cola se repite")
        if len(set(self.sumo_seeds)) != len(self.sumo_seeds):
            raise ValueError("una semilla de SUMO se repite")
        return self


def sample_candidates(config: CalibrationConfig) -> list[dict[tuple[str, str], float]]:
    """Los candidatos: el 0 con los valores iniciales y los demás por hipercubo latino.

    Cada valor se redondea a 3 decimales para que el archivo de tipos sea legible y repetible.
    """
    count = config.candidates
    generator = random.Random(config.sample_seed)  # noqa: S311  (muestreo, no clave)
    columns: dict[tuple[str, str], list[float]] = {}
    for spec in config.parameters:
        strata = list(range(count - 1))
        generator.shuffle(strata)
        width = (spec.max - spec.min) / max(count - 1, 1)
        columns[spec.vehicle_class, spec.attribute] = [
            round(spec.min + (stratum + generator.random()) * width, 3) for stratum in strata
        ]
    initial = {(p.vehicle_class, p.attribute): p.initial for p in config.parameters}
    return [initial] + [
        {key: values[index] for key, values in columns.items()} for index in range(count - 1)
    ]


def geh(simulated_vph: float, observed_vph: float) -> float:
    """GEH = raíz de 2·(S - O)² / (S + O), con flujos horarios. Vale 0 si los dos son 0."""
    total = simulated_vph + observed_vph
    if total <= 0:
        return 0.0
    return math.sqrt(2 * (simulated_vph - observed_vph) ** 2 / total)


@dataclass(frozen=True)
class VolumeSummary:
    """Error de volumen: ponderado (el que puntúa), medio relativo (sin los observados en 0), GEH
    medio y cuántos se miden."""

    items: int
    weighted_error: float | None
    mean_relative_error: float | None
    mean_geh: float
    zero_observed: int


@dataclass(frozen=True)
class QueueSummary:
    """Error de cola: medio absoluto en vehículos y cuántos pares acceso-periodo se comparan."""

    items: int
    mean_abs_error_veh: float | None
    missing_simulated: tuple[str, ...]


def volume_summary(
    observed: Mapping[tuple[str, str], int],
    simulated: Mapping[tuple[str, str], float],
    hours: Mapping[str, float],
) -> VolumeSummary:
    """Compara vehículos por (periodo, movimiento). ``hours`` da la duración de cada periodo.

    Error ponderado = suma de |simulado - observado| / suma de lo observado (sin observados, no
    hay). Un movimiento observado en 0 no tiene error relativo propio (se cuenta aparte), pero su
    diferencia sí entra al ponderado y al GEH. Un par sin simulación cuenta como 0 simulados.
    """
    relative: list[float] = []
    gehs: list[float] = []
    zero = 0
    differences = 0.0
    total = 0
    for (period, movement), count in sorted(observed.items()):
        sim = simulated.get((period, movement), 0.0)
        gehs.append(geh(sim / hours[period], count / hours[period]))
        differences += abs(sim - count)
        total += count
        if count == 0:
            zero += 1
        else:
            relative.append(abs(sim - count) / count)
    return VolumeSummary(
        items=len(observed),
        weighted_error=differences / total if total > 0 else None,
        mean_relative_error=fmean(relative) if relative else None,
        mean_geh=fmean(gehs) if gehs else 0.0,
        zero_observed=zero,
    )


def queue_summary(
    observed: Mapping[tuple[str, str], float], simulated: Mapping[tuple[str, str], float]
) -> QueueSummary:
    """Compara la cola media al terminar el rojo por (periodo, acceso)."""
    errors = [
        abs(simulated[key] - value) for key, value in sorted(observed.items()) if key in simulated
    ]
    missing = tuple(f"{p}/{a}" for p, a in sorted(observed) if (p, a) not in simulated)
    return QueueSummary(
        items=len(errors),
        mean_abs_error_veh=fmean(errors) if errors else None,
        missing_simulated=missing,
    )


def score(volume: VolumeSummary, queue: QueueSummary, weights: ScoreWeights) -> float | None:
    """Puntuación (menor es mejor): error ponderado de volumen y error de cola en vehículos.

    La cola se divide entre 10 vehículos para que las dos partes pesen en escalas parecidas; el
    divisor es parte de la regla y no se cambia después de ver resultados. Sin alguna de las
    medidas que tiene peso, no hay puntuación.
    """
    parts: list[float] = []
    if weights.volume > 0:
        if volume.weighted_error is None:
            return None
        parts.append(weights.volume * volume.weighted_error)
    if weights.queue > 0:
        if queue.mean_abs_error_veh is None:
            return None
        parts.append(weights.queue * queue.mean_abs_error_veh / QUEUE_SCALE_VEH)
    return sum(parts) / (weights.volume + weights.queue)


QUEUE_SCALE_VEH = 10.0


def distance_to_initial(
    values: Mapping[tuple[str, str], float], specs: Sequence[ParameterSpec]
) -> float:
    """Cuánto se aleja un candidato de los valores iniciales, con cada parámetro llevado a su rango
    (0 a 1): raíz de la suma de los cuadrados."""
    total = 0.0
    for spec in specs:
        value = values[spec.vehicle_class, spec.attribute]
        total += ((value - spec.initial) / (spec.max - spec.min)) ** 2
    return math.sqrt(total)


@dataclass(frozen=True)
class Choice:
    """La elección: el de menor puntuación, el margen de ruido, los equivalentes y el elegido."""

    lowest: int
    band: float
    equivalents: tuple[int, ...]
    chosen: int


def choose(
    scores: Mapping[int, float], distances: Mapping[int, float], band: float
) -> Choice | None:
    """Elige entre candidatos elegibles (índice → puntuación) con el empate dentro del ruido (P3).

    Son equivalentes los que puntúan a no más de ``band`` del más bajo; ``band`` es la variación
    de la puntuación entre realizaciones (la calcula quien llama). Entre ellos gana el más cercano
    a los valores iniciales; si dos están igual de cerca, el de menor puntuación y luego el de
    menor índice. Sin candidatos, ``None``.
    """
    if not scores:
        return None
    lowest = min(scores, key=lambda i: (scores[i], i))
    limit = scores[lowest] + max(band, 0.0)
    equivalents = tuple(sorted(i for i, s in scores.items() if s <= limit))
    chosen = min(equivalents, key=lambda i: (distances[i], scores[i], i))
    return Choice(lowest=lowest, band=max(band, 0.0), equivalents=equivalents, chosen=chosen)


def ent2_issues(  # noqa: PLR0913  (cada condición de la puerta va por nombre)
    *,
    groups: Mapping[date, str],
    calibration_days: Iterable[date],
    validation_days: Iterable[date],
    validation_queue_items: int,
    validation_volume_items: int,
    criteria: Criteria | None,
) -> list[str]:
    """Por qué no se puede cerrar ENT2 (QA12); vacío si la puerta se abre.

    Que la representación cumpla o no los criterios no bloquea la puerta: un incumplimiento se
    declara en el reporte (03 Pruebas, «Puerta ENT2»).
    """
    issues: list[str] = []
    used = set(calibration_days)
    held = set(validation_days)
    leaked = sorted(day for day in used if groups.get(day) != "ajuste")
    if leaked:
        issues.append(
            "se ajustó con días que no son de ajuste: " + ", ".join(d.isoformat() for d in leaked)
        )
    wrong = sorted(day for day in held if groups.get(day) != "comprobacion")
    if wrong:
        issues.append(
            "se comprobó con días que no son de comprobación: "
            + ", ".join(d.isoformat() for d in wrong)
        )
    both = sorted(used & held)
    if both:
        issues.append(
            "un mismo día está en el ajuste y en la comprobación: "
            + ", ".join(d.isoformat() for d in both)
        )
    if not held:
        issues.append("no hay días de comprobación")
    if validation_volume_items == 0:
        issues.append("la comprobación no tiene volúmenes que comparar")
    if validation_queue_items == 0:
        issues.append("la comprobación no tiene una medida de desempeño (cola)")
    if criteria is None:
        issues.append("no hay criterios congelados antes de la comprobación")
    return issues


def parameter_table(specs: Sequence[ParameterSpec]) -> list[dict[str, object]]:
    """La tabla de parámetros para el reporte: clase, atributo, rango, inicial y fuente."""
    return [spec.model_dump(mode="json") for spec in specs]


class DemandFlow(FrozenModel):
    """Flujo observado de un movimiento en un periodo (veh/h) y su composición por clase."""

    movement_id: Identifier
    flow_vph: float = Field(ge=0)
    composition: dict[str, float] | None


class CalibrationPeriod(FrozenModel):
    """Un periodo observado: su demanda, los vehículos que cruzaron y la cola al fin del rojo.

    ``volumes`` va por **unidad de comparación** (ver ``CalibrationObservations.volume_units``).
    """

    period_id: Identifier
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: str
    end: str
    demand: list[DemandFlow] = Field(min_length=1)
    volumes: dict[str, int]
    queues: dict[str, float]


class CalibrationObservations(FrozenModel):
    """Lo observado para ajustar o para comprobar (``observaciones.json``).

    ``origin`` es ``field`` con datos de campo y ``synthetic_truth`` en el ensayo con verdad
    conocida (DEV23 F3), que nunca se presenta como dato de campo.
    """

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: Identifier
    case_version: Version
    origin: Literal["field", "synthetic_truth"]
    purpose: Literal["ajuste", "comprobacion"]
    volume_units: dict[str, list[Identifier]] = Field(min_length=1)
    """Qué movimientos suma cada unidad. En campo, el par de líneas: es lo que mide el software;
    el reparto entre carriles lo hace la herramienta y no es un dato medido (hallazgo de F3)."""
    periods: list[CalibrationPeriod] = Field(min_length=1)
    sources: dict[str, str]


IDENTIFIED_SHARE = 0.5
"""Un parámetro está identificado si sus equivalentes cubren a lo más la mitad del rango buscado."""


class ParameterRange(FrozenModel):
    """El rango de un parámetro entre los candidatos equivalentes y si quedó identificado."""

    parameter: str
    low: float
    high: float
    share_of_search: float
    identified: bool


def parameter_ranges(
    equivalents: Sequence[Mapping[tuple[str, str], float]], specs: Sequence[ParameterSpec]
) -> list[ParameterRange]:
    """Rango de cada parámetro entre los equivalentes. Sin equivalentes, lista vacía."""
    if not equivalents:
        return []
    ranges: list[ParameterRange] = []
    for spec in specs:
        values = [candidate[spec.vehicle_class, spec.attribute] for candidate in equivalents]
        share = (max(values) - min(values)) / (spec.max - spec.min)
        ranges.append(
            ParameterRange(
                parameter=f"{spec.vehicle_class}.{spec.attribute}",
                low=min(values),
                high=max(values),
                share_of_search=round(share, 3),
                identified=share <= IDENTIFIED_SHARE,
            )
        )
    return ranges
