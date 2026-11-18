"""Elegibilidad, orden y elección de la referencia (DEV14 F2, HU08, QA16 y QA18).

Diseño técnico, «Búsqueda propuesta reproducible»: puntuar con la métrica principal y la política
de viajes incompletos del protocolo; ordenar por puntuación y desempatar dentro de epsilon usando
cola, detenciones y por último el vector lexicográfico; reevaluar a los finalistas con semillas
reservadas de desarrollo.

Qué se hace con una semilla que tuvo incidentes lo dice una **política** (``IncidentPolicy``):

- ``STRICT_POLICY`` (``selection-1.0.0``, acta de DEV14 F0, decisión F0-6): una semilla queda
  descartada si la corrida no terminó bien, si la cohorte no quedó completa
  (``complete_cohort_or_no_label``), si hubo teletransportes o choques (SUMO esconde parte de la
  demora de los vehículos que saca) o si la cola o las detenciones de la zona no se pudieron medir
  completas. Un candidato es elegible solo si ninguna semilla quedó descartada. Es la regla con
  que se hizo el piloto de DEV14 y se conserva para poder verificarlo.
- ``RULE_C_POLICY`` (``selection-1.1.0``, DEC06, aprobada por el PO el 2026-11-05): cada semilla
  es **limpia**, **incidente aislado** (a lo sumo 1 teletransporte y 1 choque en toda la red y a lo
  sumo 1 % de la cohorte sin terminar) o **colapso** (cualquier otro caso). Las tres cuentan con
  su demora; la semilla cuya corrida falló, no se pudo medir o tiene la zona incompleta no cuenta.
  Un candidato es elegible si todas sus semillas cuentan y los colapsos no pasan del máximo de la
  etapa: 0 en la búsqueda (3 semillas) y 1 al reevaluar a los finalistas (13 semillas).
- ``DEV16_DEVELOPMENT_POLICY`` (``selection-1.2.0``, PO, 2026-11-17): la regla C con hasta 3
  colapsos al reevaluar a los finalistas. Solo para el conjunto de desarrollo de DEV16; un
  protocolo del experimento principal no puede declararla.

Reglas comunes:

- **Puntuación:** media, con igual peso por semilla, de la demora media de la cohorte (s/veh); la
  cola (veh) y las detenciones (por vehículo), también medias por semilla, sirven para desempatar.
  Si la cohorte de una semilla quedó incompleta, su demora es la cota inferior del protocolo
  (suma de lo acumulado entre los pedidos), nunca la media de los que terminaron.
- **Orden:** entre los elegibles que quedan, los que están a ``epsilon`` o menos de la mejor
  puntuación empatan; de ellos va primero el de menos cola, después el de menos detenciones y por
  último el vector de ticks menor. Se repite con los que quedan.
- **Finalistas:** los ``finalist_count`` primeros del orden de la búsqueda. Se reevalúan con las
  semillas de finalistas, y la referencia es el primero del orden **solo con esas semillas**: las
  de la búsqueda no se mezclan.
- **Sin referencia** (``no_reference``) si no hay candidatos, si ninguno es elegible en la
  búsqueda o si ningún finalista es elegible al reevaluarlo. Siempre con el motivo.

Es puro: no lee archivos ni lanza procesos (ADR01).
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from semaforo.dominio.errors import ErrorCode
from semaforo.evaluacion.run_metrics import RunMetrics
from semaforo.referencias.errors import ReferenciasError

__all__ = [
    "DEV16_DEVELOPMENT_POLICY",
    "DEV16_DEVELOPMENT_SELECTION_RULE",
    "RULE_C_POLICY",
    "RULE_C_SELECTION_RULE",
    "SELECTION_RULE",
    "STRICT_POLICY",
    "CandidateScore",
    "IncidentClass",
    "IncidentPolicy",
    "NoReferenceReason",
    "SeedOutcome",
    "SeedProblem",
    "Selection",
    "Stage",
    "choose_finalists",
    "failed_seed",
    "policy_for_rule",
    "rank",
    "score_candidate",
    "seed_outcome",
    "select",
]

Stage = Literal["search", "finalists"]
SeedProblem = Literal[
    "run_failed",
    "evaluation_failed",
    "cohort_incomplete",
    "teleports",
    "collisions",
    "zone_incomplete",
]
NoReferenceReason = Literal["no_candidates", "no_eligible_candidate", "no_eligible_finalist"]
# Clase de una semilla según la regla C; los nombres son los que admite la base de datos.
IncidentClass = Literal["clean", "isolated_incident", "collapse"]
# Versión y texto de la regla de selección: van en la identidad, en la traza y en la etiqueta.
SELECTION_RULE = (
    "selection-1.0.0: elegible = todas las semillas de la etapa con corrida exitosa, cohorte "
    "completa, sin teletransportes ni choques y zona completa; puntuación = media por semilla de "
    "la demora media de la cohorte (timeLoss + departDelay, s/veh); empate dentro de epsilon: "
    "menos cola media, menos detenciones por vehículo, vector de ticks menor; referencia = primer "
    "finalista elegible con las semillas de finalistas"
)
RULE_C_SELECTION_RULE = (
    "selection-1.1.0 (regla C de DEC06): cada semilla es limpia (sin teletransportes ni choques y "
    "con la cohorte completa), incidente aislado (a lo sumo 1 teletransporte y 1 choque en toda "
    "la red y a lo sumo 1 % de la cohorte sin terminar) o colapso (cualquier otro caso) y las "
    "tres cuentan con su demora; una corrida fallida, no medible o con la zona incompleta no "
    "cuenta; elegible = todas las semillas de la etapa cuentan y los colapsos no pasan de 0 en la "
    "búsqueda ni de 1 al reevaluar a los finalistas; puntuación = media por semilla de la demora "
    "media de la cohorte (timeLoss + departDelay, s/veh; cota inferior si la cohorte quedó "
    "incompleta); empate dentro de epsilon: menos cola media, menos detenciones por vehículo, "
    "vector de ticks menor; referencia = primer finalista elegible con las semillas de finalistas"
)


@dataclass(frozen=True)
class IncidentPolicy:
    """Qué se hace con una semilla que tuvo incidentes (DEC06).

    ``rule`` es el texto y la versión de la regla: entra en la identidad de la búsqueda, así que
    dos políticas distintas nunca comparten bitácora. ``rule_id`` es su identificador corto
    (``selection-1.1.0``): es lo que un protocolo declara como censura alternativa aprobada.
    Con ``tolerant`` en falso, cualquier incidente descarta la semilla (regla estricta). Con
    ``tolerant`` en verdadero se clasifica la semilla: incidente aislado si no pasa de
    ``isolated_max_teleports`` teletransportes ni de
    ``isolated_max_collisions`` choques en toda la red y deja sin terminar a lo sumo
    ``isolated_max_unfinished_share`` de la cohorte; colapso si pasa. ``max_collapsed_search`` y
    ``max_collapsed_finalists`` son los colapsos que tolera un candidato en cada etapa.
    """

    rule_id: str
    rule: str
    tolerant: bool
    isolated_max_teleports: int
    isolated_max_collisions: int
    isolated_max_unfinished_share: float
    max_collapsed_search: int
    max_collapsed_finalists: int

    def max_collapsed(self, stage: Stage) -> int:
        """Los colapsos que tolera un candidato en la etapa ``stage``."""
        return self.max_collapsed_search if stage == "search" else self.max_collapsed_finalists


# La regla del piloto de DEV14: sin tolerancia alguna.
STRICT_POLICY = IncidentPolicy("selection-1.0.0", SELECTION_RULE, False, 0, 0, 0.0, 0, 0)
# La regla C de DEC06. La búsqueda tiene 3 semillas y la reevaluación 13: «a lo sumo 1 colapso en
# 13 semillas» se aplica como 1 en los finalistas y ninguno en la búsqueda (valor de la búsqueda
# pendiente de confirmar por el PO).
RULE_C_POLICY = IncidentPolicy("selection-1.1.0", RULE_C_SELECTION_RULE, True, 1, 1, 0.01, 0, 1)
# La regla C con hasta 3 colapsos al reevaluar a los finalistas: solo para el conjunto de
# desarrollo de DEV16 (PO, 2026-11-17, tras el lote de prueba de F1). Los colapsos dependen sobre
# todo de la semilla (atascos que empiezan dentro del cruce) y con 1 de 13 la mitad de los
# escenarios quedaba sin referencia. El experimento principal no la admite (``cohort.py``).
DEV16_DEVELOPMENT_SELECTION_RULE = RULE_C_SELECTION_RULE.replace(
    "selection-1.1.0 (regla C de DEC06)",
    "selection-1.2.0 (regla C de DEC06 para el desarrollo de DEV16)",
    1,
).replace("ni de 1 al reevaluar", "ni de 3 al reevaluar", 1)
DEV16_DEVELOPMENT_POLICY = IncidentPolicy(
    "selection-1.2.0", DEV16_DEVELOPMENT_SELECTION_RULE, True, 1, 1, 0.01, 0, 3
)


def policy_for_rule(rule: str) -> IncidentPolicy:
    """La política cuyo texto es ``rule`` (el de una traza o una identidad publicadas).

    Raises:
        ReferenciasError: INPUT_SCHEMA si ninguna política conocida tiene ese texto.
    """
    for policy in (STRICT_POLICY, RULE_C_POLICY, DEV16_DEVELOPMENT_POLICY):
        if policy.rule == rule:
            return policy
    raise ReferenciasError(
        ErrorCode.INPUT_SCHEMA, "la regla de selección no es de una versión conocida", "rule"
    )


@dataclass(frozen=True)
class SeedOutcome:
    """Lo que dio un candidato con una semilla: sus cifras o por qué no cuenta.

    ``mean_delay_s``, ``mean_queue_veh`` y ``mean_stops`` se llenan si la semilla cuenta;
    ``problems`` dice todos los motivos por los que no es limpia. Con la regla estricta, una
    semilla con problemas no cuenta y no tiene cifras. Con la regla C (``incident_class`` no nulo)
    cuenta aunque tenga incidentes: ``incident_class`` dice si es limpia, un incidente aislado o un
    colapso, ``unfinished_share`` qué parte de la cohorte quedó sin terminar y
    ``delay_is_lower_bound`` si su demora y sus detenciones son la cota inferior de una cohorte
    incompleta.
    """

    seed: int
    run_id: str | None
    run_status: str
    mean_delay_s: float | None
    mean_queue_veh: float | None
    mean_stops: float | None
    teleports: int
    collisions: int
    problems: tuple[SeedProblem, ...]
    message: str | None = None
    incident_class: IncidentClass | None = None
    unfinished_share: float | None = None
    delay_is_lower_bound: bool = False

    @property
    def counted(self) -> bool:
        """Si la semilla entra en la puntuación: está limpia o la regla C la clasificó."""
        return not self.problems or self.incident_class is not None

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "seed": self.seed,
            "run_id": self.run_id,
            "run_status": self.run_status,
            "mean_delay_s": self.mean_delay_s,
            "mean_queue_veh": self.mean_queue_veh,
            "mean_stops": self.mean_stops,
            "teleports": self.teleports,
            "collisions": self.collisions,
            "problems": list(self.problems),
            "message": self.message,
        }
        # Las búsquedas con la regla estricta no traen estas claves: su traza no cambia.
        if self.incident_class is not None:
            data["incident_class"] = self.incident_class
            data["unfinished_share"] = self.unfinished_share
        if self.delay_is_lower_bound:
            data["delay_is_lower_bound"] = True
        return data


def _unfinished_share(requested: int, finished: int) -> float | None:
    """Qué parte de los vehículos pedidos no terminó (los que siguen en la red y los no
    insertados); None si no se pidió ninguno.
    """
    return None if requested <= 0 else (requested - finished) / requested


def _tolerant_outcome(  # noqa: PLR0913  (cada argumento es una cifra distinta de la corrida)
    seed: int,
    metrics: RunMetrics,
    policy: IncidentPolicy,
    problems: list[SeedProblem],
    *,
    queue: float | None,
    stops: float | None,
) -> SeedOutcome:
    """La semilla clasificada con la regla C: limpia, incidente aislado, colapso o sin cifras."""
    total = metrics.cohort.total
    delay: float | None = None
    bound = False
    if total.status == "complete":
        delay = total.mean_delay_s
    elif total.status == "censored":
        delay, bound = total.lower_bound_mean_delay_s, True
    share = _unfinished_share(total.requested, total.finished)
    uncounted = SeedOutcome(
        seed=seed,
        run_id=metrics.run_id,
        run_status="succeeded",
        mean_delay_s=None,
        mean_queue_veh=None,
        mean_stops=None,
        teleports=metrics.teleports_total,
        collisions=metrics.collisions,
        problems=tuple(problems),
    )
    if delay is None or share is None or "zone_incomplete" in problems:
        return uncounted
    isolated = (
        metrics.teleports_total <= policy.isolated_max_teleports
        and metrics.collisions <= policy.isolated_max_collisions
        and share <= policy.isolated_max_unfinished_share
    )
    incident_class: IncidentClass = (
        "clean" if not problems else ("isolated_incident" if isolated else "collapse")
    )
    return SeedOutcome(
        seed=seed,
        run_id=metrics.run_id,
        run_status="succeeded",
        mean_delay_s=delay,
        mean_queue_veh=queue,
        mean_stops=stops,
        teleports=metrics.teleports_total,
        collisions=metrics.collisions,
        problems=tuple(problems),
        incident_class=incident_class,
        unfinished_share=share,
        delay_is_lower_bound=bound,
    )


def seed_outcome(
    seed: int, metrics: RunMetrics, policy: IncidentPolicy = STRICT_POLICY
) -> SeedOutcome:
    """Cifras de una corrida exitosa ya evaluada, con los motivos por los que no es limpia.

    Con la política estricta, una semilla con problemas no cuenta; con la regla C se clasifica
    (``_tolerant_outcome``) y cuenta si tiene cifras.

    Raises:
        ReferenciasError: OUTPUT_INVALID si la corrida no es de la semilla pedida.
    """
    if metrics.sumo_seed != seed:
        raise ReferenciasError(
            ErrorCode.OUTPUT_INVALID,
            f"la corrida {metrics.run_id} es de la semilla {metrics.sumo_seed}, no de {seed}",
            "seed",
        )
    problems: list[SeedProblem] = []
    total = metrics.cohort.total
    if total.status != "complete" or total.mean_delay_s is None:
        problems.append("cohort_incomplete")
    if metrics.teleports_total > 0:
        problems.append("teleports")
    if metrics.collisions > 0:
        problems.append("collisions")
    zone = metrics.zone
    queue = None if zone is None else zone.queue
    stops = None if zone is None else zone.stops
    queue_value = None if queue is None or queue.status != "complete" else queue.mean_vehicles
    stops_value = None if stops is None else stops.mean_stops
    if policy.tolerant and stops is not None and stops_value is None:
        # Cohorte incompleta: no hay media completa de detenciones, solo su cota inferior
        # (las detenciones observadas entre los vehículos pedidos), igual que con la demora.
        stops_value = stops.lower_bound_mean_stops
    if queue_value is None or stops_value is None:
        problems.append("zone_incomplete")
    if policy.tolerant:
        return _tolerant_outcome(
            seed, metrics, policy, problems, queue=queue_value, stops=stops_value
        )
    clean = not problems
    return SeedOutcome(
        seed=seed,
        run_id=metrics.run_id,
        run_status="succeeded",
        mean_delay_s=total.mean_delay_s if clean else None,
        mean_queue_veh=queue_value if clean else None,
        mean_stops=stops_value if clean else None,
        teleports=metrics.teleports_total,
        collisions=metrics.collisions,
        problems=tuple(problems),
    )


def failed_seed(
    seed: int, run_id: str | None, run_status: str, problem: SeedProblem, message: str
) -> SeedOutcome:
    """Una semilla cuya corrida falló o no se pudo evaluar."""
    return SeedOutcome(
        seed=seed,
        run_id=run_id,
        run_status=run_status,
        mean_delay_s=None,
        mean_queue_veh=None,
        mean_stops=None,
        teleports=0,
        collisions=0,
        problems=(problem,),
        message=message[:300],
    )


@dataclass(frozen=True)
class CandidateScore:
    """Un candidato en una etapa: sus semillas, si es elegible y sus cifras medias."""

    candidate_id: str
    vector: tuple[int, ...]
    stage: Stage
    outcomes: tuple[SeedOutcome, ...]
    missing_seeds: tuple[int, ...]
    eligible: bool
    score_s: float | None
    mean_queue_veh: float | None
    mean_stops: float | None
    rule: str = SELECTION_RULE

    @property
    def problems(self) -> dict[str, int]:
        """Cuántas semillas tienen cada problema (``missing_seed`` para las que faltan)."""
        counts: dict[str, int] = {}
        for outcome in self.outcomes:
            for problem in outcome.problems:
                counts[problem] = counts.get(problem, 0) + 1
        if self.missing_seeds:
            counts["missing_seed"] = len(self.missing_seeds)
        return counts

    @property
    def incident_classes(self) -> dict[str, int]:
        """Cuántas semillas son de cada clase de la regla C; vacío con la regla estricta."""
        counts: dict[str, int] = {}
        for outcome in self.outcomes:
            if outcome.incident_class is not None:
                counts[outcome.incident_class] = counts.get(outcome.incident_class, 0) + 1
        return dict(sorted(counts.items()))

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "candidate_id": self.candidate_id,
            "stage": self.stage,
            "eligible": self.eligible,
            "score_s": self.score_s,
            "mean_queue_veh": self.mean_queue_veh,
            "mean_stops": self.mean_stops,
            "missing_seeds": list(self.missing_seeds),
            "problems": self.problems,
            "seeds": [outcome.to_json() for outcome in self.outcomes],
        }
        classes = self.incident_classes
        if classes:
            data["incident_classes"] = classes
        return data


def _mean(values: Iterable[float | None]) -> float:
    numbers = [value for value in values if value is not None]
    return math.fsum(numbers) / len(numbers)


def score_candidate(  # noqa: PLR0913  (la política es de solo palabra clave)
    candidate_id: str,
    vector: Sequence[int],
    stage: Stage,
    seeds: Sequence[int],
    outcomes: Iterable[SeedOutcome],
    *,
    policy: IncidentPolicy = STRICT_POLICY,
) -> CandidateScore:
    """Elegibilidad y cifras de un candidato con las semillas ``seeds`` de su etapa.

    Es elegible si están todas las semillas, todas cuentan y los colapsos no pasan del máximo que
    ``policy`` tolera en la etapa (con la regla estricta no hay colapsos: cualquier incidente hace
    que la semilla no cuente).

    Raises:
        ReferenciasError: OUTPUT_INVALID si llega una semilla repetida o que no es de la etapa.
    """
    by_seed: dict[int, SeedOutcome] = {}
    for outcome in outcomes:
        if outcome.seed not in seeds or outcome.seed in by_seed:
            raise ReferenciasError(
                ErrorCode.OUTPUT_INVALID,
                f"la semilla {outcome.seed} del candidato {candidate_id} está repetida o no es "
                f"de la etapa {stage}",
                "seed",
            )
        by_seed[outcome.seed] = outcome
    ordered = tuple(by_seed[seed] for seed in seeds if seed in by_seed)
    missing = tuple(seed for seed in seeds if seed not in by_seed)
    collapsed = sum(1 for o in ordered if o.incident_class == "collapse")
    eligible = (
        bool(seeds)
        and not missing
        and all(o.counted for o in ordered)
        and collapsed <= policy.max_collapsed(stage)
    )
    return CandidateScore(
        candidate_id=candidate_id,
        vector=tuple(vector),
        stage=stage,
        outcomes=ordered,
        missing_seeds=missing,
        eligible=eligible,
        score_s=_mean(o.mean_delay_s for o in ordered) if eligible else None,
        mean_queue_veh=_mean(o.mean_queue_veh for o in ordered) if eligible else None,
        mean_stops=_mean(o.mean_stops for o in ordered) if eligible else None,
        rule=policy.rule,
    )


def _epsilon(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not value >= 0:
        raise ReferenciasError(
            ErrorCode.INPUT_SCHEMA, "epsilon debe ser un número no negativo", "tie_epsilon_s"
        )
    if math.isinf(value):
        raise ReferenciasError(ErrorCode.INPUT_SCHEMA, "epsilon debe ser finito", "tie_epsilon_s")
    return float(value)


def _figures(score: CandidateScore) -> tuple[float, float, float]:
    """Puntuación, cola y detenciones de un elegible (siempre están: lo garantiza la etapa)."""
    if score.score_s is None or score.mean_queue_veh is None or score.mean_stops is None:
        raise ReferenciasError(
            ErrorCode.OUTPUT_INVALID, f"el candidato {score.candidate_id} no tiene cifras", "score"
        )
    return score.score_s, score.mean_queue_veh, score.mean_stops


def rank(scores: Iterable[CandidateScore], epsilon_s: float) -> tuple[CandidateScore, ...]:
    """Los elegibles en orden: mejor puntuación, con empates dentro de epsilon desempatados.

    Raises:
        ReferenciasError: si epsilon no es un número finito no negativo o si un candidato aparece
            dos veces.
    """
    epsilon = _epsilon(epsilon_s)
    remaining = [score for score in scores if score.eligible]
    ids = [score.candidate_id for score in remaining]
    if len(set(ids)) != len(ids):
        raise ReferenciasError(ErrorCode.OUTPUT_INVALID, "un candidato aparece dos veces", "scores")
    ordered: list[CandidateScore] = []
    while remaining:
        best = min(_figures(score)[0] for score in remaining)
        tied = [score for score in remaining if _figures(score)[0] <= best + epsilon]
        chosen = min(tied, key=lambda s: (_figures(s)[1], _figures(s)[2], s.vector))
        ordered.append(chosen)
        remaining.remove(chosen)
    return tuple(ordered)


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ReferenciasError(
            ErrorCode.INPUT_SCHEMA,
            "finalist_count debe ser un entero mayor que cero",
            "finalist_count",
        )
    return value


def choose_finalists(
    scores: Iterable[CandidateScore], finalist_count: int, epsilon_s: float
) -> tuple[CandidateScore, ...]:
    """Los ``finalist_count`` primeros del orden de la búsqueda."""
    return rank(scores, epsilon_s)[: _count(finalist_count)]


@dataclass(frozen=True)
class Selection:
    """La referencia elegida o por qué no hay, con el orden de cada etapa."""

    status: Literal["reference", "no_reference"]
    winner: CandidateScore | None
    reason: NoReferenceReason | None
    search_ranking: tuple[CandidateScore, ...]
    finalists: tuple[str, ...]
    finalist_ranking: tuple[CandidateScore, ...]
    ineligible_search: Mapping[str, int]
    ineligible_finalists: Mapping[str, int]
    rule: str = SELECTION_RULE

    def to_json(self) -> dict[str, object]:
        return {
            "rule": self.rule,
            "status": self.status,
            "winner": None if self.winner is None else self.winner.candidate_id,
            "reason": self.reason,
            "search_ranking": [score.candidate_id for score in self.search_ranking],
            "finalists": list(self.finalists),
            "finalist_ranking": [score.candidate_id for score in self.finalist_ranking],
            "ineligible_search": dict(self.ineligible_search),
            "ineligible_finalists": dict(self.ineligible_finalists),
        }


def _ineligible(scores: Iterable[CandidateScore]) -> dict[str, int]:
    """Cuántos candidatos no elegibles tienen cada problema (un candidato cuenta una vez por
    problema). Con la regla C un elegible puede tener semillas con incidentes, pero no es
    «inelegible» por ellos: solo cuentan los no elegibles.
    """
    counts: dict[str, int] = {}
    for score in scores:
        if score.eligible:
            continue
        for problem in score.problems:
            counts[problem] = counts.get(problem, 0) + 1
    return dict(sorted(counts.items()))


def select(
    search_scores: Sequence[CandidateScore],
    finalist_scores: Sequence[CandidateScore],
    finalist_count: int,
    epsilon_s: float,
    policy: IncidentPolicy = STRICT_POLICY,
) -> Selection:
    """Elige la referencia: los finalistas salen de la búsqueda y gana el mejor reevaluado.

    Raises:
        ReferenciasError: OUTPUT_INVALID si los reevaluados no son exactamente los finalistas, si
            alguna cifra llega de la etapa equivocada o si alguna se calculó con otra regla.
    """
    if any(score.stage != "search" for score in search_scores) or any(
        score.stage != "finalists" for score in finalist_scores
    ):
        raise ReferenciasError(ErrorCode.OUTPUT_INVALID, "cifras de otra etapa", "stage")
    if any(score.rule != policy.rule for score in (*search_scores, *finalist_scores)):
        raise ReferenciasError(
            ErrorCode.OUTPUT_INVALID, "cifras calculadas con otra regla de selección", "rule"
        )
    search_ranking = rank(search_scores, epsilon_s)
    finalists = choose_finalists(search_scores, finalist_count, epsilon_s)
    finalist_ids = tuple(score.candidate_id for score in finalists)
    if sorted(score.candidate_id for score in finalist_scores) != sorted(finalist_ids):
        raise ReferenciasError(
            ErrorCode.OUTPUT_INVALID,
            "los candidatos reevaluados no son los finalistas de la búsqueda",
            "finalists",
        )
    by_id = {score.candidate_id: score.vector for score in finalists}
    if any(by_id[score.candidate_id] != score.vector for score in finalist_scores):
        raise ReferenciasError(
            ErrorCode.OUTPUT_INVALID, "un finalista cambió de plan al reevaluarlo", "finalists"
        )
    finalist_ranking = rank(finalist_scores, epsilon_s)
    reason: NoReferenceReason | None = None
    if not search_scores:
        reason = "no_candidates"
    elif not search_ranking:
        reason = "no_eligible_candidate"
    elif not finalist_ranking:
        reason = "no_eligible_finalist"
    return Selection(
        status="no_reference" if reason else "reference",
        winner=finalist_ranking[0] if finalist_ranking else None,
        reason=reason,
        search_ranking=search_ranking,
        finalists=finalist_ids,
        finalist_ranking=finalist_ranking,
        ineligible_search=_ineligible(search_scores),
        ineligible_finalists=_ineligible(finalist_scores),
        rule=policy.rule,
    )
