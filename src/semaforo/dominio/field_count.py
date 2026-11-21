"""Conteo de campo de un caso: las líneas del software de video y cómo se pasan a movimientos.

El software de análisis de video no ve carriles: cuenta los vehículos que cruzan una línea de
entrada y una línea de salida del cruce (DEV22 F0, secciones 9 y 10). Este archivo, uno por caso,
dice qué acceso es cada línea de entrada y qué salida es cada línea de salida, qué movimientos no
se cuentan en campo y con qué regla se reparte cada par entre los carriles de sus movimientos. Es
un dato del caso y no del código: cada cruce trae el suyo.

Un **par** es una línea de entrada y una de salida. Sus movimientos son los del caso cuyo acceso
es el de la entrada y cuya salida es la de la salida, ordenados por su carril de entrada desde la
derecha (en SUMO, el carril ``_0`` es el de la derecha); con el mismo carril, en el orden del
caso. El primero recibe el vehículo que sobra al repartir.

Reglas (los problemas se informan todos juntos, con regla, campo y motivo):

- COUNT-S01 a S03: estructura, como las del caso.
- COUNT-C01: el archivo es del caso y de la versión que se están usando.
- COUNT-C02: cada línea es de un acceso o de una salida que el caso tiene, y no hay dos líneas
  para el mismo acceso o salida, ni dos líneas con el mismo nombre.
- COUNT-C03: cada movimiento del caso se cuenta por un par o está en la lista de no contados,
  nunca las dos cosas; la lista no nombra movimientos que el caso no tiene.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import Field, ValidationError

from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case, CaseIssue, Identifier, Version, issues_of
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.timing import shown

__all__ = [
    "EQUAL_SPLIT_RULE",
    "CountLine",
    "CountPair",
    "FieldCount",
    "FieldCountInvalidError",
    "count_pairs",
    "field_count_issues",
    "parse_field_count",
    "split_equally",
]

EQUAL_SPLIT_RULE = "partes-iguales-derecha-primero-1.0.0"
"""Partes iguales entre los movimientos del par; lo que sobra va de a uno desde el primero."""
CASE_RULE = "COUNT-C01"
LINE_RULE = "COUNT-C02"
MOVEMENT_RULE = "COUNT-C03"


class CountLine(FrozenModel):
    """Una línea del software: de entrada (un acceso del caso) o de salida (una salida)."""

    id: Identifier
    kind: Literal["entry", "exit"]
    target: Identifier
    label: str = Field(min_length=1, max_length=120)


class NotCounted(FrozenModel):
    """Un movimiento que no se cuenta en campo, con el motivo."""

    movement_id: Identifier
    reason: str = Field(min_length=1, max_length=400)


class FieldCount(FrozenModel):
    """Definición del conteo de campo de un caso (``conteo_de_campo.json``, versión 1.0.0)."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    case_id: Identifier
    case_version: Version
    utc_offset: str = Field(pattern=r"^[+-](0\d|1[0-4]):[0-5]\d$")
    split_rule: Literal["partes-iguales-derecha-primero-1.0.0"]
    lines: list[CountLine] = Field(min_length=2)
    not_counted: list[NotCounted]
    evidence: list[str] = Field(min_length=1)


@dataclass(frozen=True)
class CountPair:
    """Un par de líneas y sus movimientos, en el orden en que reciben lo que sobra."""

    entry: str
    exit: str
    movements: tuple[str, ...]


class FieldCountInvalidError(DomainError):
    """El conteo de campo no sirve para el caso. Lleva todos los problemas (INPUT_SCHEMA)."""

    def __init__(self, issues: Sequence[CaseIssue]) -> None:
        if not issues:
            raise ValueError("un conteo de campo inválido tiene al menos un problema")
        first = issues[0]
        extra = f" (y {len(issues) - 1} más)" if len(issues) > 1 else ""
        where = "" if first.field is None else f" en {first.field}"
        super().__init__(
            ErrorCode.INPUT_SCHEMA,
            f"el conteo de campo no es válido: {first.rule_id}{where}: {first.message}{extra}",
            first.field,
        )
        self.issues = tuple(issues)


def parse_field_count(data: object) -> FieldCount:
    """Valida la estructura de ``data`` (el JSON ya leído).

    Raises:
        FieldCountInvalidError: si no cumple la estructura (COUNT-S01 a S03).
    """
    try:
        return FieldCount.model_validate(data)
    except ValidationError as error:
        raise FieldCountInvalidError(
            [
                CaseIssue(issue.rule_id.replace("CASE-", "COUNT-", 1), issue.field, issue.message)
                for issue in issues_of(error)
            ]
        ) from None


def field_count_issues(case: Case, count: FieldCount) -> list[CaseIssue]:
    """Problemas del conteo de campo frente al caso (COUNT-C01 a C03), o lista vacía."""
    issues = _case_issues(case, count) + _line_issues(case, count)
    if issues:
        return issues
    return _movement_issues(case, count)


def count_pairs(case: Case, count: FieldCount) -> tuple[CountPair, ...]:
    """Los pares del conteo, en el orden del caso.

    Raises:
        FieldCountInvalidError: si el conteo no sirve para el caso (COUNT-C01 a C03).
    """
    issues = field_count_issues(case, count)
    if issues:
        raise FieldCountInvalidError(issues)
    return _pairs(case, count)


def split_equally(total: int, parts: int) -> tuple[int, ...]:
    """``total`` en ``parts`` partes enteras que difieren a lo sumo en 1; las primeras, mayores.

    Ejemplo: 10 en 3 partes da (4, 3, 3). La suma es siempre ``total``.
    """
    if parts < 1 or total < 0:
        raise ValueError("se reparte un total no negativo en al menos una parte")
    base, rest = divmod(total, parts)
    return tuple(base + (1 if index < rest else 0) for index in range(parts))


def _pairs(case: Case, count: FieldCount) -> tuple[CountPair, ...]:
    entries = {line.target: line.id for line in count.lines if line.kind == "entry"}
    exits = {line.target: line.id for line in count.lines if line.kind == "exit"}
    skipped = {item.movement_id for item in count.not_counted}
    found: dict[tuple[str, str], list[str]] = {}
    for movement in case.movements:
        if movement.id in skipped:
            continue
        key = (entries[movement.approach_id], exits[movement.outgoing_edges[0]])
        found.setdefault(key, []).append(movement.id)
    lane = {m.id: _lane_index(m.incoming_lanes[0]) for m in case.movements}
    return tuple(
        CountPair(entry, exit_, tuple(sorted(ids, key=lambda movement: lane[movement])))
        for (entry, exit_), ids in found.items()
    )


def _lane_index(lane: str) -> int:
    """Número del carril en su calle (``arista_2`` es 2); 0 si el nombre no lo trae."""
    _, _, suffix = lane.rpartition("_")
    return int(suffix) if suffix.isdigit() else 0


def _case_issues(case: Case, count: FieldCount) -> list[CaseIssue]:
    issues: list[CaseIssue] = []
    if count.case_id != case.case_id:
        issues.append(
            CaseIssue(
                CASE_RULE,
                "case_id",
                f"el conteo es del caso {shown(count.case_id)!r} y el caso es "
                f"{shown(case.case_id)!r}",
            )
        )
    if count.case_version != case.case_version:
        issues.append(
            CaseIssue(
                CASE_RULE,
                "case_version",
                f"el conteo es de la versión {shown(count.case_version)!r} y el caso es "
                f"{shown(case.case_version)!r}",
            )
        )
    return issues


def _line_issues(case: Case, count: FieldCount) -> list[CaseIssue]:
    approaches = {m.approach_id for m in case.movements}
    outgoing = {edge for m in case.movements for edge in m.outgoing_edges}
    issues: list[CaseIssue] = []
    seen_ids: set[str] = set()
    seen_targets: set[tuple[str, str]] = set()
    for index, line in enumerate(count.lines):
        field = f"lines[{index}]"
        known = approaches if line.kind == "entry" else outgoing
        what = "acceso" if line.kind == "entry" else "salida"
        if line.target not in known:
            issues.append(
                CaseIssue(
                    LINE_RULE,
                    f"{field}.target",
                    f"la línea {shown(line.id)!r} es de la {what} {shown(line.target)!r}, que el "
                    "caso no tiene",
                )
            )
        if line.id in seen_ids:
            issues.append(
                CaseIssue(LINE_RULE, f"{field}.id", f"la línea {shown(line.id)!r} se repite")
            )
        if (line.kind, line.target) in seen_targets:
            issues.append(
                CaseIssue(
                    LINE_RULE,
                    f"{field}.target",
                    f"la {what} {shown(line.target)!r} ya tiene otra línea",
                )
            )
        seen_ids.add(line.id)
        seen_targets.add((line.kind, line.target))
    return issues


def _movement_issues(case: Case, count: FieldCount) -> list[CaseIssue]:
    entries = {line.target for line in count.lines if line.kind == "entry"}
    exits = {line.target for line in count.lines if line.kind == "exit"}
    known = {m.id for m in case.movements}
    issues: list[CaseIssue] = []
    skipped: set[str] = set()
    for index, item in enumerate(count.not_counted):
        field = f"not_counted[{index}].movement_id"
        if item.movement_id not in known:
            issues.append(
                CaseIssue(
                    MOVEMENT_RULE,
                    field,
                    f"el movimiento {shown(item.movement_id)!r} no existe en el caso",
                )
            )
        if item.movement_id in skipped:
            issues.append(
                CaseIssue(
                    MOVEMENT_RULE, field, f"el movimiento {shown(item.movement_id)!r} se repite"
                )
            )
        skipped.add(item.movement_id)
    for movement in case.movements:
        has_line = movement.approach_id in entries and movement.outgoing_edges[0] in exits
        if len(movement.outgoing_edges) != 1 and movement.id not in skipped:
            issues.append(
                CaseIssue(
                    MOVEMENT_RULE,
                    None,
                    f"el movimiento {shown(movement.id)!r} tiene varias salidas y un par de "
                    "líneas solo da una",
                )
            )
        elif has_line and movement.id in skipped:
            issues.append(
                CaseIssue(
                    MOVEMENT_RULE,
                    None,
                    f"el movimiento {shown(movement.id)!r} tiene par de líneas y también está "
                    "entre los no contados",
                )
            )
        elif not has_line and movement.id not in skipped:
            issues.append(
                CaseIssue(
                    MOVEMENT_RULE,
                    None,
                    f"el movimiento {shown(movement.id)!r} no tiene línea de entrada o de "
                    "salida y no está entre los no contados",
                )
            )
    return issues
