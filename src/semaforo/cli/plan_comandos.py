"""El grupo ``plan`` de la CLI (DEV18 F3): consultar ciclo y verdes sin ejecutar SUMO.

Solo traduce argumentos y resultados; la lógica está en ``semaforo.app.plan_commands``.

- ``plan estimate --request --case [--model] [--current-program] [--max-slot-change-s]
  [--max-cycle-change-s]``: responde con el contrato ``response`` v1.0.0 en la salida estándar
  y publica la consulta en ``derivados/consultas/<caso>/``.

Códigos de salida (documento 01): 0 si la consulta se registró, **sea cual sea su estado**
(aceptada, corregida, rechazada, fuera de dominio o falla del modelo: hay que leer ``status``);
2 si la solicitud, el caso o un archivo no son válidos; 3 si no hay un paquete compatible; 5 si
algo fue alterado, una ruta no está permitida o el ``request_id`` ya tiene consulta publicada.
"""

import argparse
import math
from collections.abc import Callable
from pathlib import Path

from semaforo.app.plan_commands import ACTIVE_MODEL, ALGORITHMS, KeepRule, estimate_plan
from semaforo.cli.salida import emit, say

__all__ = ["add_plan_commands", "run_plan"]

EXIT_INVALID_REQUEST = 2


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"no es un número: {text!r}") from error
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("debe ser un número finito y no negativo")
    return value


def add_plan_commands(
    add_group: Callable[..., argparse.ArgumentParser],
) -> list[argparse.ArgumentParser]:
    """El grupo ``plan``; devuelve sus comandos."""
    plan = add_group("plan", help="consultar ciclo y verdes sin ejecutar SUMO (DEV18)")
    actions = plan.add_subparsers(dest="action", required=True)
    estimate = actions.add_parser(
        "estimate", help="propone, corrige y publica la consulta (no ejecuta SUMO)"
    )
    estimate.add_argument("--request", type=Path, required=True, help="solicitud (JSON)")
    estimate.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    estimate.add_argument(
        "--model",
        default=ACTIVE_MODEL,
        help=(
            "carpeta del paquete; "
            + " / ".join(ALGORITHMS)
            + " para el más reciente compatible; o active (por defecto): el modelo activo del "
            "caso y, si no hay, la mediana más reciente compatible"
        ),
    )
    estimate.add_argument(
        "--current-program",
        type=Path,
        default=None,
        help="programa publicado del plan vigente, para recomendar mantenerlo",
    )
    estimate.add_argument(
        "--max-slot-change-s",
        type=_seconds,
        default=5.0,
        help="diferencia máxima por tramo para mantener el plan vigente (por defecto 5)",
    )
    estimate.add_argument(
        "--max-cycle-change-s",
        type=_seconds,
        default=10.0,
        help="diferencia máxima del ciclo para mantener el plan vigente (por defecto 10)",
    )
    return [estimate]


def run_plan(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``plan`` pedido y devuelve su código de salida."""
    program = arguments.current_program
    result = estimate_plan(
        workspace,
        Path(arguments.request),
        Path(arguments.case),
        str(arguments.model),
        current_program=None if program is None else Path(program),
        keep_rule=KeepRule(
            max_slot_change_s=float(arguments.max_slot_change_s),
            max_cycle_change_s=float(arguments.max_cycle_change_s),
        ),
    )
    response = result.response
    emit(response.model_dump_json(indent=2))
    say(f"Consulta {response.request_id}: {response.status} (modelo {result.bundle_id})")
    if result.model_source == "más reciente":
        say("No hay modelo activo: se usó la mediana más reciente compatible")
    if response.plan is not None:
        greens = ", ".join(f"{k} {v:g} s" for k, v in response.plan.greens_s.items())
        say(f"Ciclo {response.plan.cycle_s:g} s; verdes: {greens}")
    for error in response.errors:
        say(f"- {error.code}: {error.message}")
    if result.folder is None:
        say("La solicitud no cumple su contrato: no se publicó")
        return EXIT_INVALID_REQUEST
    say(f"Carpeta: {result.folder.resolve()}")
    return 0
