"""Comparar alternativas en las mismas condiciones (DEV20 F1; HU12 y HU13; D1 a D7 de F0).

Núcleo puro: no lee archivos ni lanza procesos. Recibe los planes de cada alternativa y lo medido
en cada corrida, y devuelve las tablas de la comparación. El comando ``evaluate`` (F2) arma las
entradas y publica el resultado.

1. ``check_seeds`` (QA18): las semillas de una comparación de desarrollo no se repiten ni
   coinciden con las de búsqueda, finalistas o prueba final del protocolo; las de la prueba final
   (DEV26) son exactamente las de su etapa. Si no, ``SPLIT_LEAKAGE``.
2. ``comparison_rows``: una fila por escenario, alternativa y semilla. Una alternativa que no
   aplica (Webster) queda con su motivo; una corrida que falta o falló queda así: **no se
   reemplaza** (HU12, D7).
3. ``check_same_demand`` (QA18, D4): en cada escenario y semilla, todas las alternativas medidas
   usan la misma demanda materializada y la misma red (sus huellas). Si no, ``HASH_MISMATCH``.
4. ``paired_differences``: la diferencia de A menos B por escenario y semilla, en una métrica
   (demora, cola o detenciones) y un alcance (total o un acceso). El veredicto no usa nunca la
   media de los vehículos que terminaron (QA26): si un lado está censurado, solo gana el otro
   cuando su media completa queda por debajo de la cota inferior censurada.
5. ``summarize`` (QA28, D6): primero las semillas de cada escenario, después los escenarios de
   cada familia y al final las familias, todas con el mismo peso. Intervalo por remuestreo de
   **familias**, con semilla fija: se repite igual. Informa, no decide.

Una semilla censurada (cohorte incompleta) **cuenta con su cota inferior** (regla C de DEC06) y la
diferencia queda marcada ``censored``. Los pares sin valor se cuentan como faltantes, no se
esconden.
"""

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal, Self

from pydantic import Field, model_validator

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import ErrorCode
from semaforo.dominio.protocol import Protocol
from semaforo.evaluacion.cohort import DelaySummary
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.metrics import QueueSummary, StopsSummary
from semaforo.evaluacion.run_metrics import RunMetrics

__all__ = [
    "AGGREGATION",
    "ALTERNATIVES",
    "METRICS",
    "TOTAL",
    "UNITS",
    "Alternative",
    "AlternativePlan",
    "ComparisonRow",
    "Difference",
    "Measure",
    "Metric",
    "PairedSummary",
    "SeedRun",
    "Verdict",
    "check_same_demand",
    "check_seeds",
    "comparison_rows",
    "failed_seed_run",
    "paired_differences",
    "seed_run",
    "summarize",
    "verdict",
]

Alternative = Literal["model", "median", "current_plan", "webster", "search", "xgboost"]
ALTERNATIVES: tuple[Alternative, ...] = Alternative.__args__
Metric = Literal["delay", "queue", "stops"]
METRICS: tuple[Metric, ...] = Metric.__args__
UNITS: dict[Metric, str] = {"delay": "s/veh", "queue": "veh", "stops": "detenciones/veh"}
TOTAL = "total"
AGGREGATION = "semillas, luego escenarios de la familia, luego familias con el mismo peso"
MeasureStatus = Literal["complete", "censored", "missing"]
Verdict = Literal["a_lower", "b_lower", "equal", "undetermined", "not_comparable"]
SUCCEEDED = "succeeded"
MISSING_RUN = "missing"


def _error(code: ErrorCode, message: str, field: str | None = None) -> EvaluacionError:
    return EvaluacionError(code, message, field)


# --- 1. semillas ---------------------------------------------------------------------------------


def check_seeds(
    protocol: Protocol,
    seeds: Sequence[int],
    *,
    kind: Literal["development", "final"] = "development",
) -> None:
    """Las semillas de la comparación (QA18, D3 de DEV20; E3 de DEV26).

    - De desarrollo: nuevas, ni repetidas ni de ninguna etapa del protocolo.
    - Final: exactamente las de la etapa final del protocolo, sin repetir.

    Raises:
        EvaluacionError: INPUT_SCHEMA si no hay semillas o alguna es negativa; SPLIT_LEAKAGE si se
            repiten, si una de desarrollo es de búsqueda, finalistas o prueba final, o si las de
            una prueba final no son las de su etapa.
    """
    if not seeds or any(seed < 0 for seed in seeds):
        raise _error(ErrorCode.INPUT_SCHEMA, "hace falta al menos una semilla, ninguna negativa")
    repeated = sorted({seed for seed in seeds if list(seeds).count(seed) > 1})
    if repeated:
        raise _error(
            ErrorCode.SPLIT_LEAKAGE, f"semillas repetidas en la comparación: {repeated}", "seeds"
        )
    if kind == "final":
        if sorted(seeds) != sorted(protocol.seeds.final):
            raise _error(
                ErrorCode.SPLIT_LEAKAGE,
                "una prueba final usa exactamente las semillas de la etapa final del protocolo: "
                f"{sorted(protocol.seeds.final)}",
                "seeds",
            )
        return
    stages = {
        "búsqueda": protocol.seeds.search,
        "finalistas": protocol.seeds.finalists,
        "prueba final": protocol.seeds.final,
    }
    for stage, used in stages.items():
        shared = sorted(set(seeds) & set(used))
        if shared:
            raise _error(
                ErrorCode.SPLIT_LEAKAGE,
                f"semillas de la comparación que ya son de {stage}: {shared}",
                "seeds",
            )


# --- 2. lo medido en cada corrida ----------------------------------------------------------------


class Measure(FrozenModel):
    """Una métrica en un alcance: la media completa, la cota inferior o nada (con su motivo)."""

    status: MeasureStatus
    value: float | None
    reason: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.status == "complete" and self.value is None:
            raise ValueError("una medida completa lleva su valor")
        if self.status == "missing" and (self.value is not None or not self.reason):
            raise ValueError("una medida que falta no lleva valor y dice por qué")
        return self


class SeedRun(FrozenModel):
    """Una corrida de un plan en un escenario con una semilla, y lo que midió.

    ``measures[métrica][alcance]``: el alcance es ``total`` o un acceso. Los conteos de la cohorte
    (QA25) son del total: pedidos, terminados, sin terminar y no insertados.
    """

    scenario_id: str
    plan_key: str
    seed: int
    run_id: str | None
    run_status: str
    reason: str | None = None
    routes_sha256: str | None
    network_sha256: str | None
    incident_class: str | None = None
    teleports: int = Field(default=0, ge=0)
    collisions: int = Field(default=0, ge=0)
    requested: int | None = Field(default=None, ge=0)
    finished: int | None = Field(default=None, ge=0)
    unfinished: int | None = Field(default=None, ge=0)
    not_inserted: int | None = Field(default=None, ge=0)
    measures: dict[str, dict[str, Measure]] = Field(default_factory=dict[str, dict[str, Measure]])

    @property
    def measured(self) -> bool:
        return self.run_status == SUCCEEDED


def _delay(summary: DelaySummary) -> Measure:
    if summary.status == "complete":
        return Measure(status="complete", value=summary.mean_delay_s)
    if summary.status == "censored":
        return Measure(status="censored", value=summary.lower_bound_mean_delay_s)
    return Measure(status="missing", value=None, reason="el grupo no tiene vehículos pedidos")


def _stops(summary: StopsSummary) -> Measure:
    if summary.status == "complete":
        return Measure(status="complete", value=summary.mean_stops)
    if summary.status == "censored":
        return Measure(status="censored", value=summary.lower_bound_mean_stops)
    return Measure(status="missing", value=None, reason="el grupo no tiene vehículos pedidos")


def _queue(summary: QueueSummary) -> Measure:
    if summary.status == "complete":
        return Measure(status="complete", value=summary.mean_vehicles)
    if summary.status == "incomplete":
        return Measure(
            status="missing", value=None, reason="la cola tiene ticks faltantes: no se completa"
        )
    return Measure(status="missing", value=None, reason="no hay ticks de cola en la ventana")


def _no_zone(reason: str, accesses: Iterable[str]) -> dict[str, Measure]:
    gone = Measure(status="missing", value=None, reason=reason)
    return {TOTAL: gone, **dict.fromkeys(accesses, gone)}


def seed_run(
    metrics: RunMetrics,
    *,
    plan_key: str,
    routes_sha256: str,
    network_sha256: str,
    incident_class: str | None = None,
) -> SeedRun:
    """Lo medido en una corrida terminada (DEV19), listo para comparar."""
    cohort = metrics.cohort
    accesses = sorted(cohort.by_access)
    zone = metrics.zone
    if zone is None:
        reason = metrics.zone_unavailable or "la corrida no tiene la FCD de la zona"
        queue, stops = _no_zone(reason, accesses), _no_zone(reason, accesses)
    else:
        queue = {TOTAL: _queue(zone.queue)} | {
            k: _queue(v) for k, v in zone.queue_by_access.items()
        }
        stops = {TOTAL: _stops(zone.stops)} | {
            k: _stops(v) for k, v in zone.stops_by_access.items()
        }
    total = cohort.total
    return SeedRun(
        scenario_id=metrics.scenario_id,
        plan_key=plan_key,
        seed=metrics.sumo_seed,
        run_id=metrics.run_id,
        run_status=SUCCEEDED,
        routes_sha256=routes_sha256,
        network_sha256=network_sha256,
        incident_class=incident_class,
        teleports=metrics.teleports_total,
        collisions=metrics.collisions,
        requested=total.requested,
        finished=total.finished,
        unfinished=total.unfinished,
        not_inserted=total.not_inserted,
        measures={
            "delay": {TOTAL: _delay(total)} | {k: _delay(v) for k, v in cohort.by_access.items()},
            "queue": queue,
            "stops": stops,
        },
    )


def failed_seed_run(  # noqa: PLR0913  (cada argumento es una pieza distinta de la corrida)
    scenario_id: str,
    plan_key: str,
    seed: int,
    *,
    run_id: str | None,
    run_status: str,
    reason: str,
) -> SeedRun:
    """Una corrida que falló o no se pudo medir: queda registrada así, sin cifras (D7)."""
    if run_status == SUCCEEDED:
        raise _error(ErrorCode.INPUT_SCHEMA, "una corrida fallida no puede decir succeeded")
    return SeedRun(
        scenario_id=scenario_id,
        plan_key=plan_key,
        seed=seed,
        run_id=run_id,
        run_status=run_status,
        reason=reason,
        routes_sha256=None,
        network_sha256=None,
    )


# --- 3. las filas de la comparación ---------------------------------------------------------------


class AlternativePlan(FrozenModel):
    """El plan que una alternativa da para un escenario, o por qué no da ninguno.

    ``source_id`` es de dónde salió: la consulta (modelo, mediana, XGBoost), la etiqueta
    (búsqueda) o el comparador (plan vigente y Webster).
    """

    scenario_id: str
    family_id: str
    alternative: Alternative
    applicable: bool
    reason: str | None = None
    plan_key: str | None = None
    plan_s: dict[str, float] | None = None
    source_id: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.applicable and (self.plan_key is None or self.plan_s is None):
            raise ValueError("una alternativa que aplica lleva su plan")
        if not self.applicable and (self.plan_key is not None or not self.reason):
            raise ValueError("una alternativa que no aplica no lleva plan y dice por qué")
        return self


class ComparisonRow(FrozenModel):
    """Una alternativa en un escenario con una semilla (tabla ``evaluacion.comparaciones``)."""

    scenario_id: str
    family_id: str
    alternative: Alternative
    seed: int
    applicable: bool
    reason: str | None
    plan_key: str | None
    source_id: str | None
    run_id: str | None
    run_status: str | None
    routes_sha256: str | None
    network_sha256: str | None


def comparison_rows(
    plans: Sequence[AlternativePlan], runs: Sequence[SeedRun], seeds: Sequence[int]
) -> list[ComparisonRow]:
    """Una fila por plan y semilla. Lo que falta queda como faltante, no se reemplaza (D7).

    Raises:
        EvaluacionError: INPUT_SCHEMA si una alternativa se repite en un escenario o una corrida
            se repite.
    """
    seen: set[tuple[str, str]] = set()
    for plan in plans:
        key = (plan.scenario_id, plan.alternative)
        if key in seen:
            raise _error(ErrorCode.INPUT_SCHEMA, f"alternativa repetida: {key}", "plans")
        seen.add(key)
    by_run: dict[tuple[str, str, int], SeedRun] = {}
    for run in runs:
        run_key = (run.scenario_id, run.plan_key, run.seed)
        if run_key in by_run:
            raise _error(ErrorCode.INPUT_SCHEMA, f"corrida repetida: {run_key}", "runs")
        by_run[run_key] = run
    rows: list[ComparisonRow] = []
    for plan in plans:
        for seed in seeds:
            run = (
                None
                if plan.plan_key is None
                else by_run.get((plan.scenario_id, plan.plan_key, seed))
            )
            status = None if not plan.applicable else MISSING_RUN if run is None else run.run_status
            rows.append(
                ComparisonRow(
                    scenario_id=plan.scenario_id,
                    family_id=plan.family_id,
                    alternative=plan.alternative,
                    seed=seed,
                    applicable=plan.applicable,
                    reason=plan.reason if not plan.applicable else None,
                    plan_key=plan.plan_key,
                    source_id=plan.source_id,
                    run_id=None if run is None else run.run_id,
                    run_status=status,
                    routes_sha256=None if run is None else run.routes_sha256,
                    network_sha256=None if run is None else run.network_sha256,
                )
            )
    return rows


def check_same_demand(rows: Sequence[ComparisonRow]) -> None:
    """Todas las alternativas medidas de un escenario y semilla usan la misma demanda y red (D4).

    Raises:
        EvaluacionError: HASH_MISMATCH si difieren las huellas de rutas o de red.
    """
    groups: dict[tuple[str, int], list[ComparisonRow]] = {}
    for row in rows:
        if row.run_status == SUCCEEDED:
            groups.setdefault((row.scenario_id, row.seed), []).append(row)
    for (scenario_id, seed), members in sorted(groups.items()):
        for field in ("routes_sha256", "network_sha256"):
            values = {getattr(row, field) for row in members}
            if len(values) != 1 or None in values:
                raise _error(
                    ErrorCode.HASH_MISMATCH,
                    f"en {scenario_id} con la semilla {seed}, las alternativas no usan "
                    f"{'la misma demanda' if field == 'routes_sha256' else 'la misma red'}",
                    field,
                )


# --- 4. diferencias pareadas ---------------------------------------------------------------------


def verdict(a: Measure, b: Measure, tolerance: float) -> tuple[Verdict, str]:
    """Quién tiene menos, sin usar la media de los que terminaron (QA26).

    - Las dos completas: la diferencia; iguales si cabe en ``tolerance``.
    - Una completa y otra censurada: la completa es menor solo si queda por debajo de la cota
      inferior de la otra; si no, no se sabe.
    - Las dos censuradas, o falta alguna: no se sabe o no se puede comparar.
    """
    if a.status == "missing" or b.status == "missing" or a.value is None or b.value is None:
        return "not_comparable", "falta la medida de un lado"
    if a.status == "complete" and b.status == "complete":
        difference = a.value - b.value
        if abs(difference) <= tolerance:
            return "equal", "las dos completas; iguales dentro de la tolerancia"
        return ("a_lower" if difference < 0 else "b_lower"), "las dos completas"
    sides: tuple[tuple[Measure, Measure, Verdict], ...] = ((a, b, "a_lower"), (b, a, "b_lower"))
    for complete, censored, side in sides:
        if complete.status == "complete" and censored.status == "censored":
            assert complete.value is not None and censored.value is not None  # noqa: S101
            if complete.value < censored.value - tolerance:
                return side, "la otra está censurada, pero su cota inferior ya supera esta media"
            return "undetermined", "una está censurada y su cota inferior no alcanza para decidir"
    return "undetermined", "las dos están censuradas: solo hay cotas inferiores"


class Difference(FrozenModel):
    """A menos B en un escenario y una semilla (tabla ``evaluacion.diferencias``)."""

    scenario_id: str
    family_id: str
    seed: int
    alternative_a: Alternative
    alternative_b: Alternative
    metric: Metric
    scope: str
    value_a: float | None
    value_b: float | None
    difference: float | None
    unit: str
    censored: bool
    verdict: Verdict
    reason: str
    tolerance: float


def _measure_of(
    row: ComparisonRow | None,
    runs: Mapping[tuple[str, str, int], SeedRun],
    metric: Metric,
    scope: str,
) -> Measure:
    if row is None:
        return Measure(
            status="missing", value=None, reason="la alternativa no está en el escenario"
        )
    if not row.applicable:
        return Measure(status="missing", value=None, reason=row.reason or "no aplica")
    if row.run_status != SUCCEEDED or row.plan_key is None:
        return Measure(
            status="missing", value=None, reason=f"la corrida no se pudo medir ({row.run_status})"
        )
    run = runs[(row.scenario_id, row.plan_key, row.seed)]
    found = run.measures.get(metric, {}).get(scope)
    if found is None:
        return Measure(status="missing", value=None, reason=f"la corrida no mide {scope}")
    return found


def paired_differences(  # noqa: PLR0913  (cada argumento es una pieza distinta del par)
    rows: Sequence[ComparisonRow],
    runs: Sequence[SeedRun],
    first: Alternative,
    second: Alternative,
    *,
    metric: Metric,
    scope: str = TOTAL,
    tolerance: float,
) -> list[Difference]:
    """A menos B en cada escenario y semilla donde aparece alguna de las dos (ver el módulo)."""
    if first == second:
        raise _error(ErrorCode.INPUT_SCHEMA, "se comparan dos alternativas distintas")
    by_run = {(run.scenario_id, run.plan_key, run.seed): run for run in runs}
    index = {(row.scenario_id, row.alternative, row.seed): row for row in rows}
    pairs = sorted(
        {
            (row.scenario_id, row.family_id, row.seed)
            for row in rows
            if row.alternative in (first, second)
        }
    )
    found: list[Difference] = []
    for scenario_id, family_id, seed in pairs:
        a = _measure_of(index.get((scenario_id, first, seed)), by_run, metric, scope)
        b = _measure_of(index.get((scenario_id, second, seed)), by_run, metric, scope)
        decided, reason = verdict(a, b, tolerance)
        both = a.value is not None and b.value is not None and decided != "not_comparable"
        found.append(
            Difference(
                scenario_id=scenario_id,
                family_id=family_id,
                seed=seed,
                alternative_a=first,
                alternative_b=second,
                metric=metric,
                scope=scope,
                value_a=a.value,
                value_b=b.value,
                difference=(a.value - b.value)
                if both and a.value is not None and b.value is not None
                else None,
                unit=UNITS[metric],
                censored="censored" in (a.status, b.status),
                verdict=decided,
                reason=reason if decided != "not_comparable" else (a.reason or b.reason or reason),
                tolerance=tolerance,
            )
        )
    return found


# --- 5. resumen con intervalo --------------------------------------------------------------------


class PairedSummary(FrozenModel):
    """El resumen de un par de alternativas en una métrica y un alcance (QA28; D6).

    ``pairs`` son los escenarios y semillas considerados; ``with_value`` los que tienen
    diferencia; ``missing`` los que no (se cuentan, no se esconden); ``censored`` los que usan una
    cota inferior.
    """

    alternative_a: Alternative
    alternative_b: Alternative
    metric: Metric
    scope: str
    unit: str
    pairs: int
    with_value: int
    missing: int
    censored: int
    verdicts: dict[str, int]
    families: int
    mean_difference: float | None
    low: float | None
    high: float | None
    level: float
    replicates: int
    seed: int
    aggregation: str = AGGREGATION


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _percentile(ordered: Sequence[float], share: float) -> float:
    """Percentil por rango más cercano: siempre uno de los valores remuestreados (E5 de DEV16)."""
    index = max(0, min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1))
    return ordered[index]


def summarize(
    differences: Sequence[Difference], *, level: float, replicates: int, seed: int
) -> PairedSummary:
    """Resumen de las diferencias de **un** par, métrica y alcance (ver el módulo).

    Raises:
        EvaluacionError: INPUT_SCHEMA si no hay diferencias, mezclan pares o los parámetros del
            intervalo no sirven.
    """
    if not differences:
        raise _error(ErrorCode.INPUT_SCHEMA, "no hay diferencias que resumir")
    keys = {(d.alternative_a, d.alternative_b, d.metric, d.scope) for d in differences}
    if len(keys) != 1:
        raise _error(ErrorCode.INPUT_SCHEMA, "el resumen es de un solo par, métrica y alcance")
    if not 0 < level < 1 or replicates <= 0:
        raise _error(ErrorCode.INPUT_SCHEMA, "el nivel va entre 0 y 1 y hace falta remuestrear")
    first = differences[0]
    by_scenario: dict[tuple[str, str], list[float]] = {}
    for item in differences:
        if item.difference is not None:
            by_scenario.setdefault((item.family_id, item.scenario_id), []).append(item.difference)
    by_family: dict[str, list[float]] = {}
    for (family_id, _), values in sorted(by_scenario.items()):
        by_family.setdefault(family_id, []).append(_mean(values))
    family_means = [_mean(values) for _, values in sorted(by_family.items())]
    verdicts = {name: 0 for name in Verdict.__args__}
    for item in differences:
        verdicts[item.verdict] += 1
    with_value = sum(1 for item in differences if item.difference is not None)
    mean = low = high = None
    if family_means:
        generator = random.Random(seed)  # noqa: S311  (remuestreo, no criptografía)
        count = len(family_means)
        means = sorted(
            math.fsum(generator.choices(family_means, k=count)) / count for _ in range(replicates)
        )
        tail = (1 - level) / 2
        mean, low, high = (
            _mean(family_means),
            _percentile(means, tail),
            _percentile(means, 1 - tail),
        )
    return PairedSummary(
        alternative_a=first.alternative_a,
        alternative_b=first.alternative_b,
        metric=first.metric,
        scope=first.scope,
        unit=first.unit,
        pairs=len(differences),
        with_value=with_value,
        missing=len(differences) - with_value,
        censored=sum(1 for item in differences if item.censored and item.difference is not None),
        verdicts=verdicts,
        families=len(family_means),
        mean_difference=mean,
        low=low,
        high=high,
        level=level,
        replicates=replicates,
        seed=seed,
    )
