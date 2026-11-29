"""Elegir el estimador con la validación (DEV16 F4; D17 a D22 de F0; ADR05, ADR13; QA19).

Compiten la mediana y XGBoost de regresión (ADR05) y, si se agrega, el clasificador que elige un
plan completo (``xgboost_plan``, ADR13). Tres pasos, los dos de los extremos puros (no leen
archivos ni lanzan procesos):

1. ``propose``: cada candidato propone los verdes de cada escenario de **validación** con
   referencia, y la corrección de DEV13 (ADR06) los vuelve un plan aplicable. El plan actual pasa
   por la misma corrección, pero **no compite** (D18): es el contexto.
2. La simulación de cada plan corregido con las semillas de finalistas (``validation_runs.py``).
3. ``decide``: el orden de D17, sin saltarse ninguno:

   1. **factibilidad**: el 100 % de sus planes de validación son válidos tras la corrección;
   2. **cobertura**: responde al 100 % de los escenarios de validación con referencia;
   3. **desempeño simulado**: demora media por vehículo, pareada (mismo escenario y misma semilla,
      en los pares que tienen todos los que siguen), con la cota inferior de una cohorte
      incompleta (regla C). Siguen los que quedan a 2 s o menos del mejor: con dos candidatos,
      gana el que tenga **más de** 2 s de ventaja;
   4. **precisión** (si hubo empate en 3): error absoluto medio de los verdes finales frente a la
      etiqueta. Igual, con 1 s;
   5. **costo** (si sigue el empate): gana el primero de este orden: la mediana, XGBoost de
      regresión y el clasificador de planes (A8 del acta ``2026-11-29-dev25-m1-opcion-a-plan``:
      el candidato agregado tarde tiene que mostrar su ventaja).

   Con la mediana y XGBoost solos, el resultado y sus textos son los de siempre. El intervalo de
   D20 (remuestreo de familias, 2 000 repeticiones, semilla fija) se informa y **no decide nada**.
   La distancia a la etiqueta favorece a la etiqueta, que se eligió con las mismas semillas (D19).

La prueba no entra: el conjunto no la trae (``dataset.py``) y aquí solo se leen sus filas de
validación. Ganar no es requisito (HU09): si gana la mediana, se informa así.
"""

import json
import math
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.aprendizaje.dataset import Dataset, DatasetRow
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import PreparedCase, correct
from semaforo.trazabilidad.fs import publish_files, read_at_most
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import TrazabilidadError, utc_now
from semaforo.trazabilidad.verify import read_verified

__all__ = [
    "ALL",
    "CANDIDATES",
    "COMPETITORS",
    "CONTEXT",
    "CRITERIA",
    "SELECTIONS",
    "SELECTION_FILE",
    "CandidateInfo",
    "CandidateSummary",
    "CriterionResult",
    "ModelSelection",
    "PairedInterval",
    "Proposal",
    "SeedRecord",
    "SelectionError",
    "SelectionManifest",
    "StoredSelection",
    "competitors_of",
    "decide",
    "paired_interval",
    "plan_key",
    "propose",
    "publish_selection",
    "read_selection",
]

ALL = "all"
MEDIAN = "median"
XGBOOST = "xgboost"
XGBOOST_PLAN = "xgboost_plan"
CONTEXT = "current_plan"
# Los dos de siempre (ADR05): compiten en toda selección.
COMPETITORS: tuple[str, ...] = (MEDIAN, XGBOOST)
# Todos los que pueden competir, en el orden de costo del criterio 5 (ADR13, A8).
CANDIDATES: tuple[str, ...] = (MEDIAN, XGBOOST, XGBOOST_PLAN)
COST_NOTE = "empate en todo lo anterior: gana la mediana por ser más barata"
CRITERIA = ("feasibility", "coverage", "simulated_delay", "precision", "cost")
DELAY_MARGIN_S = 2.0
PRECISION_MARGIN_S = 1.0
BOOTSTRAP_REPLICATES = 2000
BOOTSTRAP_SEED = 16
BOOTSTRAP_LEVEL = 0.95
ID_HASH_CHARS = 16
SELECTIONS = "derivados/selecciones"
SELECTION_FILE = "seleccion.json"
MANIFEST_FILE = "manifiesto.json"
MAX_SELECTION_BYTES = 32 * 1024 * 1024
ProposalStatus = Literal["accepted", "corrected", "rejected", "invalid_input", "failed"]
ADMISSIBLE = ("accepted", "corrected")


class SelectionError(DomainError):
    """La selección no se puede hacer con lo que llegó."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(ErrorCode.INPUT_SCHEMA, message, field)


class CandidateInfo(FrozenModel):
    """Un plan que se simula: un candidato (con su modelo) o el plan actual (sin modelo)."""

    name: str
    model_id: str | None
    training_id: str | None


class Proposal(FrozenModel):
    """Lo que un candidato propuso para un escenario de validación y cómo quedó tras corregir."""

    scenario_id: str
    group_id: str
    label_id: str
    candidate: str
    status: ProposalStatus
    message: str | None = None
    original_s: dict[str, float] | None
    final_s: dict[str, float] | None
    changes_s: dict[str, float]
    violated_before: list[str]
    violated_after: list[str]
    cycle_original_s: float | None
    cycle_final_s: float | None
    label_s: dict[str, float]
    mae_original_s: float | None
    mae_final_s: float | None

    @property
    def admissible(self) -> bool:
        return self.status in ADMISSIBLE


class SeedRecord(FrozenModel):
    """Una semilla de un plan en un escenario: su corrida y sus cifras (regla C)."""

    scenario_id: str
    plan_key: str
    seed: int
    run_id: str | None
    inputs_dir: str | None
    run_status: str
    counted: bool
    mean_delay_s: float | None
    delay_is_lower_bound: bool
    mean_queue_veh: float | None
    mean_stops: float | None
    teleports: int
    collisions: int
    incident_class: str | None
    unfinished_share: float | None
    problems: list[str]


class CandidateSummary(FrozenModel):
    """Las cifras de validación de un candidato (o del plan actual)."""

    name: str
    model_id: str | None
    training_id: str | None
    competes: bool
    scenarios: int
    status_counts: dict[str, int]
    feasibility_after: float | None
    coverage: float
    simulated_seeds: int
    counted_seeds: int
    lower_bound_seeds: int
    incident_classes: dict[str, int]
    mean_delay_s: float | None
    mae_original_s: dict[str, float]
    mae_final_s: dict[str, float]


class CriterionResult(FrozenModel):
    """Un criterio de D17: qué se midió, quiénes seguían y qué resolvió."""

    order: int
    criterion: str
    evaluated: bool
    values: dict[str, float | None]
    remaining_after: list[str]
    decided: bool
    note: str


class PairedInterval(FrozenModel):
    """Diferencia de demora ``first`` menos ``second`` (s/veh) con su intervalo (D20)."""

    first: str
    second: str
    families: int
    pairs: int
    excluded_pairs: int
    mean_difference_s: float | None
    low_s: float | None
    high_s: float | None
    level: float
    replicates: int
    seed: int


class ModelSelection(FrozenModel):
    """El registro de la selección (tabla ``aprendizaje.seleccion``; D21: todo queda)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    selection_id: str
    case_id: str
    case_version: str
    split_id: str
    dataset_id: str
    protocol_id: str
    selection_rule: str
    rules_version: str
    seeds: list[int]
    criteria: list[str]
    delay_margin_s: float = Field(ge=0)
    precision_margin_s: float = Field(ge=0)
    candidates: list[CandidateSummary]
    results: list[CriterionResult]
    intervals: list[PairedInterval]
    winner: str | None
    winner_model_id: str | None
    reason: str
    proposals: list[Proposal]
    plan_keys: dict[str, dict[str, str]]
    seed_records: list[SeedRecord]


# --- 1. propuestas corregidas ---------------------------------------------------------------------


def plan_key(plan: Mapping[str, float]) -> str:
    """Nombre corto y estable de un plan completo: la huella de sus duraciones."""
    text = json.dumps(dict(plan), sort_keys=True, separators=(",", ":"))
    return f"plan-{sha256_bytes(text.encode('utf-8'))[:ID_HASH_CHARS]}"


def competitors_of(names: Iterable[str]) -> list[str]:
    """Los candidatos que compiten, en el orden de ``CANDIDATES``.

    Compiten siempre la mediana y XGBoost (ADR05); el clasificador de planes, solo si se agregó
    (ADR13). Cualquier otro conjunto se rechaza (D24).

    Raises:
        SelectionError: si faltan la mediana o XGBoost, o sobra un nombre desconocido.
    """
    given = set(names)
    if not set(COMPETITORS) <= given or not given <= set(CANDIDATES):
        raise SelectionError(
            "los candidatos deben ser la mediana y XGBoost y, si se agrega, el clasificador de "
            "planes (D24, ADR13)",
            "predictors",
        )
    return [name for name in CANDIDATES if name in given]


def _mae(values: Mapping[str, float] | None, label: Mapping[str, float]) -> float | None:
    if values is None:
        return None
    return math.fsum(abs(values[slot] - label[slot]) for slot in label) / len(label)


def _proposal(  # noqa: PLR0913  (cada argumento es una pieza distinta de la propuesta)
    prepared: PreparedCase,
    row: DatasetRow,
    outputs: Sequence[str],
    *,
    candidate: str,
    proposed: Sequence[float] | None,
    message: str | None,
) -> Proposal:
    case = prepared.case
    label = dict(zip(outputs, row.targets, strict=True))
    common: dict[str, object] = {
        "scenario_id": row.scenario_id,
        "group_id": row.group_id,
        "label_id": row.label_id,
        "candidate": candidate,
        "label_s": label,
    }
    if proposed is None:
        return Proposal.model_validate(
            {
                **common,
                "status": "failed",
                "message": message,
                "original_s": None,
                "final_s": None,
                "changes_s": {},
                "violated_before": [],
                "violated_after": [],
                "cycle_original_s": None,
                "cycle_final_s": None,
                "mae_original_s": None,
                "mae_final_s": None,
            }
        )
    durations = dict(zip(outputs, (float(value) for value in proposed), strict=True))
    fixed = correct(prepared, durations, case_id=case.case_id, case_version=case.case_version)
    final = None if fixed.final_s is None else dict(fixed.final_s)
    final_variable = None if final is None else {slot: final[slot] for slot in outputs}
    before, after = fixed.original_check, fixed.check
    return Proposal.model_validate(
        {
            **common,
            "status": fixed.status,
            "message": "; ".join(issue.message for issue in fixed.issues) or None,
            "original_s": None if fixed.original_s is None else dict(fixed.original_s),
            "final_s": final,
            "changes_s": dict(fixed.changes_s),
            "violated_before": [] if before is None else list(before.violated),
            "violated_after": [] if after is None else list(after.violated),
            "cycle_original_s": (
                None if before is None or before.timing is None else float(before.timing.cycle_s)
            ),
            "cycle_final_s": (
                None if after is None or after.timing is None else float(after.timing.cycle_s)
            ),
            "mae_original_s": _mae(durations, label),
            "mae_final_s": _mae(final_variable, label),
        }
    )


def propose(
    dataset: Dataset,
    prepared: PreparedCase,
    predictors: Mapping[str, Callable[[Sequence[float]], Sequence[float]]],
    current_plan: Mapping[str, float],
) -> list[Proposal]:
    """Las propuestas corregidas de cada candidato y del plan actual, en cada escenario de
    validación con referencia (en el orden del conjunto).

    Un candidato que falla al proponer (entrada que no admite, salida no finita) queda
    ``failed`` con su motivo: cuenta contra su cobertura, no detiene la selección.

    Raises:
        SelectionError: si no hay filas de validación o los candidatos no son la mediana y
            XGBoost (y, si se agrega, el clasificador de planes).
    """
    competitors = competitors_of(predictors)
    rows = dataset.rows_of("validation")
    if not rows:
        raise SelectionError("el conjunto no tiene filas de validación con referencia", "rows")
    outputs = dataset.output_order
    current = [float(current_plan[slot]) for slot in outputs]
    proposals: list[Proposal] = []
    for row in rows:
        for name in competitors:
            try:
                proposed: list[float] | None = [float(v) for v in predictors[name](row.features)]
                message = None
                if len(proposed) != len(outputs) or not all(map(math.isfinite, proposed)):
                    proposed, message = None, "la propuesta no trae un número por tramo"
            except DomainError as error:
                proposed, message = None, error.message
            proposals.append(
                _proposal(
                    prepared, row, outputs, candidate=name, proposed=proposed, message=message
                )
            )
        proposals.append(
            _proposal(prepared, row, outputs, candidate=CONTEXT, proposed=current, message=None)
        )
    return proposals


# --- 3. decidir -----------------------------------------------------------------------------------


def _mean(values: Iterable[float]) -> float | None:
    numbers = list(values)
    return None if not numbers else math.fsum(numbers) / len(numbers)


def _key_of(proposals: Sequence[Proposal]) -> dict[str, dict[str, str]]:
    keys: dict[str, dict[str, str]] = {}
    for proposal in proposals:
        if proposal.admissible and proposal.final_s is not None:
            keys.setdefault(proposal.candidate, {})[proposal.scenario_id] = plan_key(
                proposal.final_s
            )
    return keys


def _delays(
    keys: Mapping[str, str],
    records: Mapping[tuple[str, str, int], SeedRecord],
    seeds: Sequence[int],
) -> dict[tuple[str, int], SeedRecord]:
    found: dict[tuple[str, int], SeedRecord] = {}
    for scenario_id, key in keys.items():
        for seed in seeds:
            record = records.get((scenario_id, key, seed))
            if record is not None:
                found[(scenario_id, seed)] = record
    return found


def _summary(  # noqa: PLR0913  (cada argumento es una pieza distinta del resumen)
    info: CandidateInfo,
    proposals: Sequence[Proposal],
    *,
    scenarios: int,
    outputs: Sequence[str],
    seeds_found: Mapping[tuple[str, int], SeedRecord],
    expected_seeds: int,
) -> CandidateSummary:
    mine = [p for p in proposals if p.candidate == info.name]
    counts = {
        status: sum(1 for p in mine if p.status == status) for status in ProposalStatus.__args__
    }
    evaluated = sum(counts[status] for status in ("accepted", "corrected", "rejected"))
    admissible = counts["accepted"] + counts["corrected"]
    counted = [r for r in seeds_found.values() if r.counted and r.mean_delay_s is not None]
    classes: dict[str, int] = {}
    for record in seeds_found.values():
        if record.incident_class is not None:
            classes[record.incident_class] = classes.get(record.incident_class, 0) + 1

    def errors(field: Literal["original_s", "final_s"]) -> dict[str, float]:
        pooled: dict[str, list[float]] = {slot: [] for slot in outputs}
        for proposal in mine:
            values = getattr(proposal, field)
            if values is None:
                continue
            for slot in outputs:
                pooled[slot].append(abs(values[slot] - proposal.label_s[slot]))
        result = {slot: v for slot in outputs if (v := _mean(pooled[slot])) is not None}
        every = [value for slot in outputs for value in pooled[slot]]
        total = _mean(every)
        if total is not None:
            result[ALL] = total
        return result

    return CandidateSummary(
        name=info.name,
        model_id=info.model_id,
        training_id=info.training_id,
        competes=info.name in CANDIDATES,
        scenarios=scenarios,
        status_counts=counts,
        feasibility_after=None if evaluated == 0 else admissible / evaluated,
        coverage=admissible / scenarios,
        simulated_seeds=expected_seeds,
        counted_seeds=len(counted),
        lower_bound_seeds=sum(1 for r in counted if r.delay_is_lower_bound),
        incident_classes=dict(sorted(classes.items())),
        mean_delay_s=(
            _mean(r.mean_delay_s for r in counted if r.mean_delay_s is not None)
            if len(counted) == expected_seeds
            else None
        ),
        mae_original_s=errors("original_s"),
        mae_final_s=errors("final_s"),
    )


def _paired(
    first: Mapping[tuple[str, int], SeedRecord], second: Mapping[tuple[str, int], SeedRecord]
) -> tuple[dict[tuple[str, int], float], int]:
    differences: dict[tuple[str, int], float] = {}
    excluded = 0
    for pair in sorted(set(first) | set(second)):
        a, b = first.get(pair), second.get(pair)
        if a is None or b is None or a.mean_delay_s is None or b.mean_delay_s is None:
            excluded += 1
            continue
        if not (a.counted and b.counted):
            excluded += 1
            continue
        differences[pair] = a.mean_delay_s - b.mean_delay_s
    return differences, excluded


def _percentile(ordered: Sequence[float], share: float) -> float:
    """Percentil por rango más cercano: siempre uno de los valores remuestreados."""
    index = max(0, min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1))
    return ordered[index]


def paired_interval(  # noqa: PLR0913  (cada argumento es una pieza distinta del intervalo)
    first: str,
    second: str,
    differences: Mapping[tuple[str, int], float],
    family_of: Mapping[str, str],
    excluded: int,
    *,
    replicates: int = BOOTSTRAP_REPLICATES,
    seed: int = BOOTSTRAP_SEED,
    level: float = BOOTSTRAP_LEVEL,
) -> PairedInterval:
    """Diferencia media pareada y su intervalo, remuestreando **familias** con reemplazo (D20).

    Cada familia pesa lo mismo: primero se promedian sus pares (escenario y semilla) y después se
    promedian las familias. Con la semilla fija, el intervalo se repite.
    """
    by_family: dict[str, list[float]] = {}
    for (scenario_id, _), value in sorted(differences.items()):
        by_family.setdefault(family_of[scenario_id], []).append(value)
    family_means = [math.fsum(v) / len(v) for _, v in sorted(by_family.items())]
    common: dict[str, object] = {
        "first": first,
        "second": second,
        "families": len(family_means),
        "pairs": len(differences),
        "excluded_pairs": excluded,
        "level": level,
        "replicates": replicates,
        "seed": seed,
    }
    if not family_means:
        return PairedInterval.model_validate(
            {**common, "mean_difference_s": None, "low_s": None, "high_s": None}
        )
    generator = random.Random(seed)  # noqa: S311  (remuestreo, no criptografía)
    count = len(family_means)
    means = sorted(
        math.fsum(generator.choices(family_means, k=count)) / count for _ in range(replicates)
    )
    tail = (1 - level) / 2
    return PairedInterval.model_validate(
        {
            **common,
            "mean_difference_s": math.fsum(family_means) / count,
            "low_s": _percentile(means, tail),
            "high_s": _percentile(means, 1 - tail),
        }
    )


def _criterion(  # noqa: PLR0913  (cada argumento es una pieza distinta del criterio)
    order: int,
    values: dict[str, float | None],
    remaining: list[str],
    *,
    evaluated: bool,
    decided: bool,
    note: str,
) -> CriterionResult:
    return CriterionResult(
        order=order,
        criterion=CRITERIA[order - 1],
        evaluated=evaluated,
        values=values,
        remaining_after=list(remaining),
        decided=decided,
        note=note,
    )


def _skipped(order: int, remaining: list[str]) -> CriterionResult:
    return _criterion(
        order, {}, remaining, evaluated=False, decided=False, note="no hizo falta: ya hay decisión"
    )


def _filter(
    order: int, remaining: list[str], value_of: Mapping[str, float | None], what: str
) -> tuple[CriterionResult, list[str]]:
    """Criterios 1 y 2: sigue quien llega al 100 %."""
    kept = [name for name in remaining if value_of[name] == 1.0]
    out = [name for name in remaining if name not in kept]
    note = (
        f"todos cumplen el 100 % de {what}"
        if not out
        else f"quedan fuera por no llegar al 100 % de {what}: {', '.join(out)}"
    )
    return (
        _criterion(
            order,
            {name: value_of[name] for name in remaining},
            kept,
            evaluated=True,
            decided=len(kept) <= 1,
            note=note,
        ),
        kept,
    )


def _compare(
    order: int,
    remaining: list[str],
    values: Mapping[str, float | None],
    margin: float,
    what: str,
) -> tuple[CriterionResult, list[str]]:
    """Criterios 3 y 4: siguen los que quedan a ``margin`` o menos del mejor.

    Con dos candidatos es la regla de siempre: gana quien tenga **más de** ``margin`` de ventaja,
    y si no, empate. Con tres, los que quedan más lejos del mejor salen; si queda uno, gana.
    """
    shown = {name: values[name] for name in remaining}
    pair = len(remaining) == len(COMPETITORS)
    numbers = {name: value for name, value in shown.items() if value is not None}
    if len(numbers) < len(remaining):
        whom = "los dos" if pair else "todos"
        return (
            _criterion(
                order,
                shown,
                remaining,
                evaluated=True,
                decided=False,
                note=f"sin {what} completa para {whom}: empate, sigue el criterio siguiente",
            ),
            remaining,
        )
    best = min(numbers.values())
    kept = [name for name in remaining if numbers[name] - best <= margin]
    if len(kept) == 1:
        winner = kept[0]
        gap = min(numbers[name] - best for name in remaining if name != winner)
        ahead = "" if pair else " que el siguiente"
        return (
            _criterion(
                order,
                shown,
                kept,
                evaluated=True,
                decided=True,
                note=f"{winner} tiene {gap:.3f} s menos de {what}{ahead}: más de {margin} s",
            ),
            kept,
        )
    if pair:
        a, b = remaining
        difference = abs(numbers[a] - numbers[b])
        note = f"diferencia de {difference:.3f} s en {what}: {margin} s o menos, empate"
    else:
        out = [name for name in remaining if name not in kept]
        note = f"quedan a {margin} s o menos del menor {what} ({best:.3f} s): {', '.join(kept)}" + (
            f"; salen por más de {margin} s: {', '.join(out)}" if out else ""
        )
    return (
        _criterion(order, shown, kept, evaluated=True, decided=False, note=note),
        kept,
    )


def _paired_means(
    found: Mapping[str, Mapping[tuple[str, int], SeedRecord]], names: Sequence[str]
) -> dict[str, float | None]:
    """La demora media de cada uno en los pares (escenario y semilla) que tienen todos ``names``,
    contados y con demora. Con dos candidatos son los pares de ``_paired``."""
    common: set[tuple[str, int]] | None = None
    for name in names:
        usable = {
            pair
            for pair, record in found[name].items()
            if record.counted and record.mean_delay_s is not None
        }
        common = usable if common is None else common & usable
    pairs = sorted(common or set())
    return {
        name: _mean(
            value for pair in pairs if (value := found[name][pair].mean_delay_s) is not None
        )
        for name in names
    }


def _apply_criteria(
    summaries: Mapping[str, CandidateSummary],
    found: Mapping[str, Mapping[tuple[str, int], SeedRecord]],
    competitors: Sequence[str],
) -> tuple[list[CriterionResult], list[str]]:
    """Los cinco criterios de D17, en orden; uno que ya no hace falta queda como no evaluado."""
    results: list[CriterionResult] = []
    remaining = list(competitors)
    first_result, remaining = _filter(
        1, remaining, {n: summaries[n].feasibility_after for n in remaining}, "factibilidad"
    )
    results.append(first_result)
    second_result, remaining = _filter(
        2, remaining, {n: summaries[n].coverage for n in remaining}, "cobertura"
    )
    results.append(second_result)
    if len(remaining) > 1:
        third, remaining = _compare(
            3, remaining, _paired_means(found, remaining), DELAY_MARGIN_S, "demora media pareada"
        )
        results.append(third)
    else:
        results.append(_skipped(3, remaining))
    if len(remaining) > 1:
        precision = {n: summaries[n].mae_final_s.get(ALL) for n in remaining}
        fourth, remaining = _compare(
            4, remaining, precision, PRECISION_MARGIN_S, "error de los verdes"
        )
        results.append(fourth)
    else:
        results.append(_skipped(4, remaining))
    if len(remaining) > 1:
        winner = next(name for name in CANDIDATES if name in remaining)
        note = (
            COST_NOTE
            if winner == MEDIAN
            else f"empate en todo lo anterior: gana {winner}, el primero del orden de costo "
            "(mediana, XGBoost de regresión, clasificador de planes)"
        )
        remaining = [winner]
        results.append(_criterion(5, {}, remaining, evaluated=True, decided=True, note=note))
    else:
        results.append(_skipped(5, remaining))
    return results, remaining


def _selection_id(fields: Mapping[str, object]) -> str:
    """El identificador de una selección: la huella de su contenido."""
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"selection-{sha256_bytes(text.encode('utf-8'))[:ID_HASH_CHARS]}"


def decide(  # noqa: PLR0913  (cada argumento es una pieza distinta de la selección)
    dataset: Dataset,
    proposals: Sequence[Proposal],
    seed_records: Sequence[SeedRecord],
    candidates: Sequence[CandidateInfo],
    *,
    protocol_id: str,
    selection_rule: str,
    rules_version: str,
    seeds: Sequence[int],
) -> ModelSelection:
    """El registro de la selección con el orden de D17 (ver el módulo).

    Raises:
        SelectionError: si faltan los candidatos o el plan actual, sobra uno desconocido, una
            propuesta no es de un escenario de validación del conjunto, o falta la simulación
            de un plan admisible.
    """
    names = {info.name for info in candidates}
    if CONTEXT not in names or len(names) != len(candidates):
        raise SelectionError("se esperan la mediana, XGBoost y el plan actual", "candidates")
    try:
        competitors = competitors_of(names - {CONTEXT})
    except SelectionError as error:
        raise SelectionError(
            "se esperan la mediana, XGBoost y el plan actual (y, si se agrega, el clasificador "
            "de planes)",
            "candidates",
        ) from error
    validation = {row.scenario_id: row for row in dataset.rows_of("validation")}
    if any(p.scenario_id not in validation for p in proposals):
        raise SelectionError("una propuesta no es de un escenario de validación", "proposals")
    if any(p.candidate not in names for p in proposals):
        raise SelectionError(
            "una propuesta es de un candidato que no está en la selección", "proposals"
        )
    records = {(r.scenario_id, r.plan_key, r.seed): r for r in seed_records}
    keys = _key_of(proposals)
    for name, by_scenario in keys.items():
        for scenario_id, key in by_scenario.items():
            missing = [s for s in seeds if (scenario_id, key, s) not in records]
            if missing:
                raise SelectionError(
                    f"falta simular {name} en {scenario_id} con las semillas {missing}", "seeds"
                )
    found = {name: _delays(keys.get(name, {}), records, seeds) for name in names}
    outputs = dataset.output_order
    scenarios = len(validation)
    summaries = {
        info.name: _summary(
            info,
            proposals,
            scenarios=scenarios,
            outputs=outputs,
            seeds_found=found[info.name],
            expected_seeds=len(keys.get(info.name, {})) * len(seeds),
        )
        for info in candidates
    }
    family_of = {scenario_id: row.group_id for scenario_id, row in validation.items()}
    pairs = [(XGBOOST, MEDIAN), (XGBOOST, CONTEXT), (MEDIAN, CONTEXT)]
    if XGBOOST_PLAN in competitors:
        pairs += [(XGBOOST_PLAN, MEDIAN), (XGBOOST_PLAN, XGBOOST), (XGBOOST_PLAN, CONTEXT)]
    intervals: list[PairedInterval] = []
    for first, second in pairs:
        differences, excluded = _paired(found[first], found[second])
        intervals.append(paired_interval(first, second, differences, family_of, excluded))
    # Medias pareadas en los pares que tienen todos los que siguen (mismo escenario y semilla).
    results, remaining = _apply_criteria(summaries, found, competitors)
    winner = remaining[0] if remaining else None
    decisive = next((r for r in results if r.decided), None)
    reason = (
        "ningún candidato pasa la factibilidad y la cobertura: no hay modelo elegido"
        if winner is None
        else f"gana {winner} en el criterio {decisive.order if decisive else '?'} "
        f"({decisive.criterion if decisive else '?'}): {decisive.note if decisive else ''}"
    )
    fields: dict[str, object] = {
        "case_id": dataset.case_id,
        "case_version": dataset.case_version,
        "split_id": dataset.split_id,
        "dataset_id": dataset.dataset_id,
        "protocol_id": protocol_id,
        "selection_rule": selection_rule,
        "rules_version": rules_version,
        "seeds": list(seeds),
        "criteria": list(CRITERIA),
        "delay_margin_s": DELAY_MARGIN_S,
        "precision_margin_s": PRECISION_MARGIN_S,
        "candidates": [summaries[info.name].model_dump(mode="json") for info in candidates],
        "results": [result.model_dump(mode="json") for result in results],
        "intervals": [interval.model_dump(mode="json") for interval in intervals],
        "winner": winner,
        "winner_model_id": None if winner is None else summaries[winner].model_id,
        "reason": reason,
        "proposals": [proposal.model_dump(mode="json") for proposal in proposals],
        "plan_keys": keys,
        "seed_records": [
            record.model_dump(mode="json")
            for record in sorted(seed_records, key=lambda r: (r.scenario_id, r.plan_key, r.seed))
        ],
    }
    return ModelSelection.model_validate({"selection_id": _selection_id(fields), **fields})


# --- publicar y leer ------------------------------------------------------------------------------


class SelectionManifest(FrozenModel):
    """Manifiesto de una selección publicada."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    selection_id: str
    case_id: str
    dataset_id: str
    protocol_id: str
    winner: str | None
    winner_model_id: str | None
    training_ids: dict[str, str | None]
    files: dict[str, str]


@dataclass(frozen=True)
class StoredSelection:
    """Una selección leída y verificada (o recién publicada)."""

    folder: Path
    manifest: SelectionManifest
    selection: ModelSelection


def _json_bytes(model: FrozenModel) -> bytes:
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


def publish_selection(
    workspace: Path,
    selection: ModelSelection,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> StoredSelection:
    """Publica la selección en una carpeta nueva y de solo lectura:
    ``<datos>/derivados/selecciones/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``.

    Raises:
        DomainError: PATH_NOT_ALLOWED si el caso no sirve como nombre de carpeta; RUN_EXISTS si
            la carpeta ya existe.
    """
    if SAFE_FOLDER.fullmatch(selection.case_id) is None:
        raise DomainError(
            ErrorCode.PATH_NOT_ALLOWED,
            "el identificador del caso no sirve como nombre de carpeta",
            "case_id",
        )
    data = _json_bytes(selection)
    digest = sha256_bytes(data)
    created = clock()
    manifest = SelectionManifest(
        created_at=created,
        selection_id=selection.selection_id,
        case_id=selection.case_id,
        dataset_id=selection.dataset_id,
        protocol_id=selection.protocol_id,
        winner=selection.winner,
        winner_model_id=selection.winner_model_id,
        training_ids={c.name: c.training_id for c in selection.candidates},
        files={SELECTION_FILE: digest},
    )
    folder = workspace / SELECTIONS / selection.case_id / f"{created:%Y%m%dT%H%M%SZ}_{digest[:8]}"
    try:
        publish_files(folder, {SELECTION_FILE: data, MANIFEST_FILE: _json_bytes(manifest)})
    except FileExistsError as error:
        raise DomainError(ErrorCode.RUN_EXISTS, "la carpeta ya existe", str(folder)) from error
    return StoredSelection(folder, manifest, selection)


def read_selection(folder: Path) -> StoredSelection:
    """La selección de ``folder``, después de verificar la carpeta, las huellas y el manifiesto.

    Raises:
        TrazabilidadError: PATH_NOT_ALLOWED si hay enlaces; INPUT_SCHEMA si falta algo, no es
            válido o no coincide con su manifiesto; HASH_MISMATCH si un archivo cambió.
    """
    manifest = read_verified(folder, MANIFEST_FILE, SelectionManifest, lambda m: m.files)
    if set(manifest.files) != {SELECTION_FILE}:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "el manifiesto no lista la selección", MANIFEST_FILE
        )
    try:
        with (folder / SELECTION_FILE).open("rb") as stream:
            data = read_at_most(stream, MAX_SELECTION_BYTES + 1)
    except OSError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, f"no se puede leer ({type(error).__name__})", SELECTION_FILE
        ) from error
    if len(data) > MAX_SELECTION_BYTES:
        raise TrazabilidadError(ErrorCode.INPUT_SCHEMA, "es demasiado grande", SELECTION_FILE)
    if sha256_bytes(data) != manifest.files[SELECTION_FILE]:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH, "un archivo fue modificado", SELECTION_FILE
        )
    try:
        selection = ModelSelection.model_validate_json(data)
    except ValidationError as error:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA,
            f"la selección no es válida ({error.error_count()} problemas)",
            SELECTION_FILE,
        ) from error
    content = selection.model_dump(mode="json")
    del content["selection_id"], content["schema_version"]
    if _selection_id(content) != selection.selection_id:
        raise TrazabilidadError(
            ErrorCode.HASH_MISMATCH,
            "el contenido de la selección no corresponde a su identificador",
            SELECTION_FILE,
        )
    same = (
        selection.selection_id == manifest.selection_id
        and selection.dataset_id == manifest.dataset_id
        and selection.winner == manifest.winner
        and selection.winner_model_id == manifest.winner_model_id
    )
    if not same:
        raise TrazabilidadError(
            ErrorCode.INPUT_SCHEMA, "la selección no coincide con su manifiesto", SELECTION_FILE
        )
    return StoredSelection(folder, manifest, selection)
