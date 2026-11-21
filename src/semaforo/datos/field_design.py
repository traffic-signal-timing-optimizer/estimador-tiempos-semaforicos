"""Diseño del trabajo de campo: sorteo del control y reparto de días (DEV22; D5 y D8 de F0).

Las dos cosas se deciden **antes** de mirar los resultados y se pueden repetir: el azar sale de
una semilla fija y de listas ordenadas, así que la misma entrada da siempre el mismo resultado.

- **Control (D5):** se recuenta una fracción de los periodos completos (por defecto el 10 %, con
  un mínimo de 2), elegidos al azar. Nadie elige «los fáciles».
- **Días (D8):** cada día entra entero en un solo grupo, ajuste o comprobación; nunca se reparten
  periodos sueltos. Por defecto, 1 de cada 3 días va a comprobación, y el sorteo se hace por
  separado en días laborables y de fin de semana para que los dos grupos tengan de ambos. La
  herramienta solo **propone**: el PO aprueba o corrige y entonces se congela.

Los valores por defecto son la propuesta de DEV22 y se pueden cambiar (el PO pidió avanzar sin
datos reales y corregir después).
"""

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from semaforo.dominio.errors import DomainError, ErrorCode

__all__ = [
    "CALIBRATION",
    "DEFAULT_CONTROL_FRACTION",
    "DEFAULT_CONTROL_MINIMUM",
    "DEFAULT_VALIDATION_FRACTION",
    "VALIDATION",
    "DayAssignment",
    "DayPlan",
    "assignment_issues",
    "day_kind",
    "draw_control",
    "propose_days",
    "require_group",
]

DEFAULT_CONTROL_FRACTION = 0.10
DEFAULT_CONTROL_MINIMUM = 2
DEFAULT_VALIDATION_FRACTION = 1 / 3
CALIBRATION = "ajuste"
VALIDATION = "comprobacion"
GROUPS = (CALIBRATION, VALIDATION)
SATURDAY = 5

Group = Literal["ajuste", "comprobacion"]


@dataclass(frozen=True)
class DayPlan:
    """Un día con datos, su tipo y el grupo al que va."""

    day: date
    kind: Literal["laborable", "fin_de_semana"]
    seconds: float
    group: Group


@dataclass(frozen=True)
class DayAssignment:
    """Reparto de días y los avisos que dejó (por ejemplo, un tipo de día con un solo día)."""

    days: tuple[DayPlan, ...]
    warnings: tuple[str, ...]


def day_kind(day: date) -> Literal["laborable", "fin_de_semana"]:
    """Laborable de lunes a viernes; los feriados no se distinguen (el PO puede corregirlo)."""
    return "fin_de_semana" if day.weekday() >= SATURDAY else "laborable"


def draw_control(
    candidates: Iterable[str],
    seed: int,
    fraction: float = DEFAULT_CONTROL_FRACTION,
    minimum: int = DEFAULT_CONTROL_MINIMUM,
) -> tuple[str, ...]:
    """Los periodos que se recuentan: ``max(minimum, ⌈fraction·N⌉)``, sin pasar de N.

    Raises:
        DomainError: INPUT_SCHEMA si la fracción no está entre 0 y 1 o el mínimo es negativo.
    """
    if not (math.isfinite(fraction) and 0 < fraction <= 1):
        raise DomainError(ErrorCode.INPUT_SCHEMA, "la fracción debe estar entre 0 y 1", "fraction")
    if minimum < 0:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el mínimo no puede ser negativo", "minimum")
    pool = sorted(set(candidates))
    size = min(len(pool), max(minimum, math.ceil(fraction * len(pool))))
    return tuple(sorted(random.Random(seed).sample(pool, size)))  # noqa: S311  (sorteo, no clave)


def propose_days(
    seconds_by_day: Mapping[date, float],
    seed: int,
    validation_fraction: float = DEFAULT_VALIDATION_FRACTION,
) -> DayAssignment:
    """Propone el reparto de días, por separado en laborables y fines de semana.

    En cada tipo van a comprobación ``round(fracción·n)`` días; si el tipo tiene 2 o más, al menos
    uno va a cada grupo. Un tipo con un solo día va a ajuste y deja un aviso.

    Raises:
        DomainError: INPUT_SCHEMA si la fracción no está entre 0 y 1 (sin incluirlos) o no hay
            días.
    """
    if not (math.isfinite(validation_fraction) and 0 < validation_fraction < 1):
        raise DomainError(
            ErrorCode.INPUT_SCHEMA,
            "la fracción de comprobación debe estar entre 0 y 1",
            "validation_fraction",
        )
    if not seconds_by_day:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "no hay días con videos", "days")
    generator = random.Random(seed)  # noqa: S311  (sorteo, no clave)
    groups: dict[date, Group] = {}
    warnings: list[str] = []
    for kind in ("laborable", "fin_de_semana"):
        days = sorted(day for day in seconds_by_day if day_kind(day) == kind)
        if not days:
            continue
        if len(days) == 1:
            groups[days[0]] = CALIBRATION
            warnings.append(
                f"solo hay un día {kind.replace('_', ' ')} ({days[0].isoformat()}): va a ajuste "
                "y la comprobación no tendrá días de ese tipo"
            )
            continue
        count = min(len(days) - 1, max(1, round(validation_fraction * len(days))))
        chosen = set(generator.sample(days, count))
        for day in days:
            groups[day] = VALIDATION if day in chosen else CALIBRATION
    if VALIDATION not in groups.values():
        warnings.append("ningún día va a comprobación: hacen falta al menos dos días")
    plans = tuple(
        DayPlan(day, day_kind(day), seconds_by_day[day], groups[day])
        for day in sorted(seconds_by_day)
    )
    return DayAssignment(plans, tuple(warnings))


def assignment_issues(available: Iterable[date], assigned: Sequence[tuple[date, str]]) -> list[str]:
    """Problemas de un reparto: días repetidos, fuera del inventario o sin asignar, grupos raros.

    Un día que aparece dos veces es el caso que el candado impide: un mismo día en ajuste y en
    comprobación, o dos veces en el mismo grupo.
    """
    issues: list[str] = []
    known = set(available)
    seen: dict[date, str] = {}
    for day, group in assigned:
        if group not in GROUPS:
            issues.append(f"{day.isoformat()}: el grupo {group!r} no es «ajuste» ni «comprobacion»")
        if day in seen:
            issues.append(
                f"{day.isoformat()} aparece dos veces ({seen[day]} y {group}); un día va a un "
                "solo grupo"
            )
        if day not in known:
            issues.append(f"{day.isoformat()} no está en el inventario de videos")
        seen.setdefault(day, group)
    issues.extend(
        f"{day.isoformat()} está en el inventario y no tiene grupo"
        for day in sorted(known - set(seen))
    )
    present = set(seen.values())
    for group in GROUPS:
        if seen and group not in present:
            issues.append(f"ningún día va a {group}")
    return issues


def require_group(groups: Mapping[date, str], days: Iterable[date], group: str) -> None:
    """El candado para DEV23: todos los ``days`` deben ser del grupo ``group``.

    Raises:
        DomainError: SPLIT_LEAKAGE si un día es del otro grupo o no está en la asignación.
    """
    wrong = sorted(day for day in set(days) if groups.get(day) != group)
    if wrong:
        listed = ", ".join(day.isoformat() for day in wrong)
        raise DomainError(
            ErrorCode.SPLIT_LEAKAGE,
            f"estos días no son de {group} en la asignación congelada: {listed}",
            "days",
        )
