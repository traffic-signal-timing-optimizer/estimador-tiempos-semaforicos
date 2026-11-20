"""La consulta local: demanda → ciclo y verdes, sin SUMO ni búsqueda (DEV18 F2; HU10 y HU11).

``estimate`` recibe la solicitud (el contenido ya leído del JSON, contrato ``request`` v1.0.0), el
paquete del modelo ya abierto y verificado (``read_bundle``) y el caso preparado con su orden de
ajuste (``prepare``). Las etapas, en orden, cada una con su tiempo en ``duration_ms``:

1. ``request``: la solicitud cumple su contrato, es del caso y versión del caso y su ventana de
   observación tiene zona horaria y termina después de empezar. Si no, ``invalid_input``.
2. ``domain``: la demanda tiene una fila por movimiento con su composición (si no,
   ``invalid_input``) y cada flujo está dentro de los límites del caso (si no, ``out_of_domain``).
   Una demanda dentro del caso pero fuera de lo que el modelo vio al aprender **sí** recibe
   propuesta, con el aviso ``FUERA_DE_LO_APRENDIDO`` (D1 de DEV17 F0, pedido del PO).
3. ``predict``: el modelo propone las duraciones de los tramos variables. Si falla o propone algo
   que no es un número finito, ``failed`` (``PREDICTION_FAILED``).
4. ``correct``: las reglas de DEV13 con el orden de ajuste del caso (``correct``). ``accepted`` si
   ya cumplía todo, ``corrected`` si se ajustó, ``rejected`` si no se puede reparar: una línea
   ``PLAN_INFEASIBLE`` por regla incumplida. Se guardan la propuesta original y el plan final.
5. ``compare``: si se da el plan vigente y el final es admisible, se recomienda **mantener el plan
   actual** (``MANTENER_PLAN_ACTUAL``) cuando cada tramo variable difiere ``max_slot_change_s`` o
   menos y el ciclo ``max_cycle_change_s`` o menos (D2 de F0: 5 s y 10 s, fijados por el PO).

Los avisos van en ``errors`` (D1 de F0): en una respuesta aceptada o corregida son observaciones,
no errores. Un rechazo correcto no es una falla del programa (D6): tiene su estado en la respuesta.

Lo que **no** es de la solicitud se lanza como error: un paquete de otro caso o de otras reglas
(``MODEL_INCOMPATIBLE``) o un plan vigente que no tiene los tramos del caso (``INPUT_SCHEMA``).

Este módulo no lee archivos ni lanza procesos. No depende de la simulación, la búsqueda ni la
evaluación, ni de forma indirecta (``tests/unit/test_arquitectura.py``; QA21).
"""

import math
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import cast

from pydantic import ValidationError

from semaforo.aprendizaje.bundle import DemandCheck, StoredBundle
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import Correction, PreparedCase, check_plan, correct
from semaforo.dominio.scenario import Request
from semaforo.estimacion.response import Error, Plan, PlanResponse, ResponseStatus

__all__ = [
    "KEEP_CURRENT_PLAN",
    "LEARNED_WARNING",
    "PLAN_INFEASIBLE",
    "PREDICTION_FAILED",
    "STAGES",
    "Estimate",
    "KeepRule",
    "estimate",
]

LEARNED_WARNING = "FUERA_DE_LO_APRENDIDO"
KEEP_CURRENT_PLAN = "MANTENER_PLAN_ACTUAL"
PLAN_INFEASIBLE = "PLAN_INFEASIBLE"
PREDICTION_FAILED = "PREDICTION_FAILED"
STAGES = ("request", "domain", "predict", "correct", "compare")
MAX_REQUEST_ERRORS = 20
MAX_ECHO_CHARS = 200
UNKNOWN_REQUEST = "sin_identificador"
HIDDEN_CATEGORIES = frozenset({"Cc", "Cf"})


@dataclass(frozen=True)
class KeepRule:
    """Cuándo el plan final es tan parecido al vigente que conviene mantener el vigente (D2)."""

    max_slot_change_s: float = 5.0
    max_cycle_change_s: float = 10.0

    def __post_init__(self) -> None:
        values = (self.max_slot_change_s, self.max_cycle_change_s)
        if not all(math.isfinite(value) and value >= 0 for value in values):
            raise DomainError(
                ErrorCode.INPUT_SCHEMA, "los umbrales deben ser números finitos y no negativos"
            )


@dataclass(frozen=True)
class Estimate:
    """El resultado de una consulta: la respuesta y lo que hace falta para trazarla.

    - ``request``: la solicitud validada, o None si no cumplía su contrato.
    - ``correction``: el registro completo de la corrección (DEV13), si se llegó a corregir.
    - ``demand``: las entradas del modelo y las que quedan fuera de lo aprendido.
    - ``keep_current``: si conviene mantener el plan vigente; None si no se comparó.
    """

    response: PlanResponse
    request: Request | None = None
    correction: Correction | None = None
    demand: DemandCheck | None = None
    keep_current: bool | None = None


@dataclass
class _Stopwatch:
    clock: Callable[[], float]
    started: float = 0.0
    last: float = 0.0
    spent: dict[str, float] = field(default_factory=dict[str, float])

    def __post_init__(self) -> None:
        self.started = self.last = self.clock()

    def lap(self, stage: str) -> None:
        now = self.clock()
        self.spent[stage] = (now - self.last) * 1000.0
        self.last = now

    def result(self) -> dict[str, float]:
        return {**self.spent, "total": (self.last - self.started) * 1000.0}


def _check_inputs(bundle: StoredBundle, prepared: PreparedCase) -> None:
    """El paquete es del caso y de las reglas preparadas (``MODEL_INCOMPATIBLE`` si no)."""
    manifest = bundle.bundle.manifest
    case = prepared.case
    if (manifest.case_id, manifest.case_version) != (case.case_id, case.case_version):
        raise DomainError(
            ErrorCode.MODEL_INCOMPATIBLE,
            f"el modelo es del caso {manifest.case_id} {manifest.case_version}, "
            f"no de {case.case_id} {case.case_version}",
            "case",
        )
    if manifest.rules_version != prepared.rules_version:
        raise DomainError(
            ErrorCode.MODEL_INCOMPATIBLE,
            "el modelo es de otras reglas de tiempos o de otro orden de ajuste",
            "rules_version",
        )
    if list(manifest.variable_slot_order) != list(prepared.variable_ids):
        raise DomainError(
            ErrorCode.MODEL_INCOMPATIBLE,
            "el modelo no propone los tramos variables del caso",
            "variable_slot_order",
        )


def _check_current(prepared: PreparedCase, current: Mapping[str, float]) -> None:
    """El plan vigente tiene un número finito y no negativo por tramo del caso."""
    check = check_plan(prepared, current)
    if "TIME-01" in check.violated:
        raise DomainError(
            ErrorCode.INPUT_SCHEMA,
            "el plan vigente no tiene una duración válida por cada tramo del caso",
            "current_plan",
        )


def _hidden(text: str) -> bool:
    return any(unicodedata.category(character) in HIDDEN_CATEGORIES for character in text)


def _visible(text: str) -> str:
    """``text`` sin caracteres de control ni invisibles (se escriben como ``<U+XXXX>``), recortado.

    Lo que viene de una solicitud que no cumple su contrato se muestra en la consola: así no puede
    mover el cursor, borrar líneas ni ocultar texto (hallazgo S1 de DEV18 F5).
    """
    shown = "".join(
        f"<U+{ord(character):04X}>"
        if unicodedata.category(character) in HIDDEN_CATEGORIES
        else character
        for character in text[:MAX_ECHO_CHARS]
    )
    return shown + ("…" if len(text) > MAX_ECHO_CHARS else "")


def _request_id(data: object) -> str:
    """El ``request_id`` de una solicitud aún sin validar, si se puede mostrar tal cual."""
    if isinstance(data, Mapping):
        value: object = cast("Mapping[object, object]", data).get("request_id")
        if (
            isinstance(value, str)
            and value.strip()
            and len(value) <= MAX_ECHO_CHARS
            and not _hidden(value)
        ):
            return value
    return UNKNOWN_REQUEST


def _validation_errors(error: ValidationError) -> list[Error]:
    found = [
        Error(
            code=ErrorCode.INPUT_SCHEMA.value,
            field=_visible(".".join(str(part) for part in item["loc"])) or None,
            message=_visible(str(item["msg"])),
        )
        for item in error.errors(include_url=False, include_input=False)
    ]
    return found[:MAX_REQUEST_ERRORS]


def _instant(text: str) -> datetime | None:
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value if value.tzinfo is not None else None


def _request_errors(request: Request, prepared: PreparedCase) -> list[Error]:
    """Que la solicitud sea del caso y que su ventana de observación tenga sentido."""
    case = prepared.case
    if (request.case_id, request.case_version) != (case.case_id, case.case_version):
        return [
            Error(
                code=ErrorCode.INPUT_SCHEMA.value,
                field="case_id",
                message=f"la solicitud es del caso {request.case_id} {request.case_version}, "
                f"no de {case.case_id} {case.case_version}",
            )
        ]
    start, end = _instant(request.observation_start), _instant(request.observation_end)
    if start is None or end is None:
        return [
            Error(
                code=ErrorCode.INPUT_SCHEMA.value,
                field="observation_start" if start is None else "observation_end",
                message="la ventana de observación debe ser ISO 8601 con zona horaria",
            )
        ]
    if end <= start:
        return [
            Error(
                code=ErrorCode.INPUT_SCHEMA.value,
                field="observation_end",
                message="la ventana de observación debe terminar después de empezar",
            )
        ]
    return []


def _infeasible(correction: Correction) -> list[Error]:
    """Una línea por regla que el plan final sigue incumpliendo."""
    if correction.check is None:  # pragma: no cover - un rechazo siempre trae su control
        return []
    errors: list[Error] = []
    for outcome in correction.check.outcomes:
        if outcome.status != "violated":
            continue
        first = outcome.issues[0].message if outcome.issues else outcome.title
        extra = f" (y {len(outcome.issues) - 1} más)" if len(outcome.issues) > 1 else ""
        errors.append(
            Error(
                code=PLAN_INFEASIBLE,
                field=outcome.rule_id,
                message=f"{outcome.title}: {first}{extra}",
            )
        )
    return errors


def _keep_current(
    prepared: PreparedCase,
    final: Mapping[str, float],
    current: Mapping[str, float],
    rule: KeepRule,
) -> tuple[bool, str]:
    slot_change = max(abs(final[slot] - current[slot]) for slot in prepared.variable_ids)
    cycle_change = abs(math.fsum(final.values()) - math.fsum(current.values()))
    keep = (
        slot_change <= rule.max_slot_change_s + 1e-9
        and cycle_change <= rule.max_cycle_change_s + 1e-9
    )
    message = (
        f"el plan propuesto se parece al vigente: el tramo que más cambia lo hace en "
        f"{slot_change:g} s (límite {rule.max_slot_change_s:g} s) y el ciclo en "
        f"{cycle_change:g} s (límite {rule.max_cycle_change_s:g} s). Se recomienda mantener el "
        "plan actual"
    )
    return keep, message


@dataclass
class _Query:
    """Una consulta en curso: lo que comparten sus etapas y cómo se arma cada respuesta."""

    bundle: StoredBundle
    prepared: PreparedCase
    watch: _Stopwatch
    request_id: str = UNKNOWN_REQUEST
    stage: str = STAGES[0]
    notes: list[Error] = field(default_factory=list[Error])

    def next(self, stage: str) -> None:
        self.watch.lap(self.stage)
        self.stage = stage

    def reply(
        self,
        status: ResponseStatus,
        errors: list[Error],
        original: dict[str, float] | None = None,
        plan: Plan | None = None,
    ) -> PlanResponse:
        self.watch.lap(self.stage)
        case = self.prepared.case
        return PlanResponse(
            request_id=self.request_id,
            case_id=case.case_id,
            case_version=case.case_version,
            model_id=self.bundle.bundle.manifest.model_id,
            status=status,
            original_variable_durations_s=original,
            plan=plan,
            errors=errors,
            duration_ms=self.watch.result(),
            rules_version=self.prepared.rules_version,
        )

    def failed(self, message: str) -> PlanResponse:
        failure = Error(code=PREDICTION_FAILED, field="model", message=message)
        return self.reply("failed", [failure, *self.notes])

    def read_request(self, data: object) -> Request | Estimate:
        """Etapa 1: la solicitud cumple su contrato y es del caso."""
        self.request_id = _request_id(data)
        try:
            request = Request.model_validate(data)
        except ValidationError as error:
            return Estimate(self.reply("invalid_input", _validation_errors(error)))
        self.request_id = request.request_id
        problems = _request_errors(request, self.prepared)
        if problems:
            return Estimate(self.reply("invalid_input", problems), request)
        return request

    def check_demand(self, request: Request) -> DemandCheck | Estimate:
        """Etapa 2: la demanda sirve y está dentro de los límites del caso."""
        try:
            demand = self.bundle.check(self.prepared.case, request.demand)
        except DomainError as error:
            if error.code == ErrorCode.MODEL_INCOMPATIBLE:
                raise
            status: ResponseStatus = (
                "out_of_domain" if error.code == ErrorCode.OUT_OF_DOMAIN else "invalid_input"
            )
            found = Error(code=error.code.value, field=error.field, message=error.message)
            return Estimate(self.reply(status, [found]), request)
        warning = demand.warning()
        if warning is not None:
            self.notes.append(Error(code=LEARNED_WARNING, field="demand", message=warning))
        return demand

    def propose(self, demand: DemandCheck) -> dict[str, float] | None:
        """Etapa 3: la propuesta del modelo, o None si el modelo falló."""
        try:
            greens = self.bundle.predict(demand.inputs)
        except (ValueError, TypeError, ArithmeticError, RuntimeError):
            return None
        order = self.bundle.bundle.manifest.variable_slot_order
        return dict(zip(order, greens, strict=True))


def estimate(  # noqa: PLR0913  (opciones por nombre)
    request_data: object,
    bundle: StoredBundle,
    prepared: PreparedCase,
    *,
    current_plan: Mapping[str, float] | None = None,
    keep_rule: KeepRule | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> Estimate:
    """La consulta completa (ver el módulo). Misma entrada, misma respuesta (salvo los tiempos).

    Raises:
        DomainError: ``MODEL_INCOMPATIBLE`` si el paquete no es del caso o de sus reglas;
            ``INPUT_SCHEMA`` si el plan vigente no tiene los tramos del caso.
    """
    _check_inputs(bundle, prepared)
    if current_plan is not None:
        _check_current(prepared, current_plan)
    rule = keep_rule or KeepRule()
    case = prepared.case
    query = _Query(bundle, prepared, _Stopwatch(clock))

    request = query.read_request(request_data)
    if isinstance(request, Estimate):
        return request
    query.next("domain")
    demand = query.check_demand(request)
    if isinstance(demand, Estimate):
        return demand
    query.next("predict")
    proposal = query.propose(demand)
    if proposal is None:
        return Estimate(query.failed("el modelo no pudo proponer"), request, demand=demand)
    query.next("correct")
    correction = correct(prepared, proposal, case_id=case.case_id, case_version=case.case_version)
    if correction.status == "invalid_input":
        message = "el modelo propuso valores que no son números finitos"
        return Estimate(query.failed(message), request, correction, demand)
    original = dict(correction.original_s or {})
    if correction.status == "rejected":
        errors = [*_infeasible(correction), *query.notes]
        response = query.reply("rejected", errors, original)
        return Estimate(response, request, correction, demand)
    final = dict(correction.final_s or {})
    timing = correction.check.timing if correction.check is not None else None
    if timing is None:  # pragma: no cover - un plan admisible siempre se reconstruye
        raise DomainError(ErrorCode.OUTPUT_INVALID, "el plan final no se pudo reconstruir")
    plan = Plan(slot_durations_s=final, cycle_s=timing.cycle_s, greens_s=dict(timing.greens_s))
    query.next("compare")
    keep: bool | None = None
    if current_plan is not None:
        keep, message = _keep_current(prepared, final, current_plan, rule)
        if keep:
            query.notes.append(Error(code=KEEP_CURRENT_PLAN, field="plan", message=message))
    status: ResponseStatus = "accepted" if correction.status == "accepted" else "corrected"
    response = query.reply(status, query.notes, original, plan)
    return Estimate(response, request, correction, demand, keep)
