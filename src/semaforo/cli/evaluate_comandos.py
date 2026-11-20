"""El grupo ``evaluate`` de la CLI (DEV20 F2): comparar alternativas en SUMO y su informe.

Solo traduce argumentos y resultados; la lógica está en ``semaforo.app.evaluate_commands`` y
``semaforo.app.evaluate_report``.

- ``evaluate run --experiment --protocol [--workers] [--min-free-memory-mb] [--min-free-disk-gb]
  [--only-plans]``: comprueba, arma los planes (publica las consultas del modelo), simula con
  bitácora reanudable y publica la comparación en ``derivados/comparaciones/<caso>/``. Con
  ``--only-plans`` se detiene después de armar los planes: no simula ni publica la comparación.
- ``evaluate report --comparison``: publica el informe HTML en ``reportes/comparaciones/<caso>/``.

Códigos de salida (documento 01): 0 si terminó; 1 si faltan recursos; 2 si un archivo no es
válido; 4 si SUMO falla de forma que detiene todo; 5 si algo fue alterado o ya existe; 6 si se
cruzan semillas o escenarios entre etapas (``SPLIT_LEAKAGE``) o el protocolo no está congelado.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from semaforo.app.evaluate_commands import (
    free_resources,
    memory_gate,
    prepare_experiment,
    run_experiment,
)
from semaforo.app.evaluate_report import report_comparison
from semaforo.cli.salida import emit, say

__all__ = ["add_evaluate_commands", "run_evaluate"]

MAX_WORKERS = 4
EXIT_RESOURCES = 1


def _workers(text: str) -> int:
    try:
        value = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"no es un entero: {text!r}") from error
    if not 1 <= value <= MAX_WORKERS:
        raise argparse.ArgumentTypeError(f"va de 1 a {MAX_WORKERS}")
    return value


def _non_negative(text: str) -> int:
    try:
        value = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"no es un entero: {text!r}") from error
    if value < 0:
        raise argparse.ArgumentTypeError("no puede ser negativo")
    return value


def add_evaluate_commands(
    add_group: Callable[..., argparse.ArgumentParser],
) -> list[argparse.ArgumentParser]:
    """El grupo ``evaluate``; devuelve sus comandos."""
    evaluate = add_group("evaluate", help="comparar alternativas en SUMO y su informe (DEV20)")
    actions = evaluate.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="compara las alternativas del archivo del experimento")
    run.add_argument("--experiment", type=Path, required=True, help="archivo del experimento")
    run.add_argument("--protocol", type=Path, required=True, help="protocolo (JSON)")
    run.add_argument(
        "--workers", type=_workers, default=MAX_WORKERS, help="corridas a la vez (1 a 4)"
    )
    run.add_argument(
        "--min-free-memory-mb",
        type=_non_negative,
        default=2000,
        help="no lanza una corrida si queda menos memoria libre (por defecto 2000)",
    )
    run.add_argument(
        "--min-free-disk-gb",
        type=_non_negative,
        default=50,
        help="no empieza si queda menos disco libre (por defecto 50)",
    )
    run.add_argument(
        "--only-plans",
        action="store_true",
        help="solo arma y muestra los planes (publica las consultas); no simula",
    )
    report = actions.add_parser("report", help="publica el informe HTML de una comparación")
    report.add_argument("--comparison", type=Path, required=True, help="carpeta publicada")
    return [run, report]


def _run(arguments: argparse.Namespace, workspace: Path) -> int:
    if arguments.only_plans:
        ready = prepare_experiment(workspace, Path(arguments.experiment), Path(arguments.protocol))
        for plan in ready.plans:
            detail = (
                " ".join(f"{k}={v:g}" for k, v in (plan.plan_s or {}).items())
                if plan.applicable
                else f"no aplica: {plan.reason}"
            )
            say(f"{plan.scenario_id} {plan.alternative:12} {plan.plan_key or '-':17} {detail}")
        say(f"{len(ready.plans)} planes; no se simuló nada")
        return 0
    free_gb, free_mb = free_resources(workspace)
    memory = "sin medir" if free_mb is None else f"{free_mb:.0f} MB"
    say(f"Recursos: {free_gb:.0f} GB de disco y {memory} de memoria libres")
    if free_gb < arguments.min_free_disk_gb:
        say(f"Se detiene: quedan {free_gb:.0f} GB (mínimo {arguments.min_free_disk_gb})")
        return EXIT_RESOURCES

    def progress(record: object, done: int, total: int) -> None:
        run = getattr(record, "run")  # noqa: B009  (RunRecord, sin importar evaluacion)
        delay = run.measures.get("delay", {}).get("total")
        value = "sin cifra" if delay is None or delay.value is None else f"{delay.value:.1f} s/veh"
        say(
            f"[{done}/{total}] {run.scenario_id} {run.plan_key} {run.seed}: "
            f"{value} ({run.run_status})"
        )

    result = run_experiment(
        workspace,
        Path(arguments.experiment),
        Path(arguments.protocol),
        workers=int(arguments.workers),
        can_start=memory_gate(int(arguments.min_free_memory_mb)),
        progress=progress,
    )
    emit(result.manifest.model_dump_json(indent=2))
    say(f"Comparación publicada en {result.folder.resolve()}")
    say(f"Huella del resultado: {result.manifest.content_id}")
    return 0


def run_evaluate(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``evaluate`` pedido y devuelve su código de salida."""
    if arguments.action == "run":
        return _run(arguments, workspace)
    result = report_comparison(workspace, Path(arguments.comparison))
    emit(result.manifest.model_dump_json(indent=2))
    say(f"Informe publicado en {result.folder.resolve()}")
    return 0
