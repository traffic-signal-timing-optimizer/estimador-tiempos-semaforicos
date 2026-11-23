"""El grupo ``calibrate`` de la CLI (DEV23 F2; documento 01, «calibrate compare»).

Solo traduce argumentos y resultados; la lógica está en ``semaforo.app.calibration_commands``.

- ``calibrate observations --case --counts-folder --queues --inventory --days --purpose``: arma
  lo observado de los días de ajuste o de comprobación.
- ``calibrate run --case --observations --program --protocol [--workers --sumo-bin --limit]``:
  simula los candidatos con las observaciones de ajuste y publica todos y los tipos del mejor.

Códigos de salida (documento 01): 0 publicado; 2 entrada inválida; 3 falta SUMO; 5 algo alterado
o ya publicado; 6 observaciones de comprobación usadas para ajustar.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from semaforo.app.calibration_commands import build_observations, run_calibration
from semaforo.cli.salida import emit, say, with_exit

__all__ = ["add_calibrate_commands", "run_calibrate"]


def add_calibrate_commands(
    add_group: Callable[..., argparse.ArgumentParser],
) -> list[argparse.ArgumentParser]:
    """El grupo ``calibrate``; devuelve sus comandos."""
    group = add_group("calibrate", help="calibración y validación de SUMO (DEV23)")
    actions = group.add_subparsers(dest="action", required=True)
    observations = actions.add_parser("observations", help="arma lo observado de un grupo de días")
    observations.add_argument("--case", type=Path, required=True, help="case.json del caso")
    observations.add_argument("--counts-folder", type=Path, required=True, help="aforos publicados")
    observations.add_argument("--queues", type=Path, required=True, help="CSV de la hoja Colas")
    observations.add_argument("--inventory", type=Path, required=True, help="inventario publicado")
    observations.add_argument("--days", type=Path, required=True, help="reparto de días congelado")
    observations.add_argument("--purpose", choices=["ajuste", "comprobacion"], required=True)
    run = actions.add_parser("run", help="simula los candidatos y elige el mejor")
    run.add_argument("--case", type=Path, required=True, help="case.json del caso")
    run.add_argument("--observations", type=Path, required=True, help="observaciones.json")
    run.add_argument("--program", type=Path, required=True, help="programa vigente publicado")
    run.add_argument("--protocol", type=Path, required=True, help="protocolo (umbral de cola)")
    run.add_argument("--workers", type=int, default=4, help="simulaciones a la vez")
    run.add_argument("--sumo-bin", type=Path, default=None, help="SUMO; por defecto, SUMO_HOME")
    run.add_argument("--limit", type=int, default=None, help="solo los primeros N candidatos")
    return [observations, run]


def run_calibrate(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``calibrate`` pedido y devuelve su código de salida."""
    if arguments.action == "observations":
        folder = build_observations(
            workspace,
            Path(arguments.case),
            counts_folder=Path(arguments.counts_folder),
            queue_csv=Path(arguments.queues),
            inventory_folder=Path(arguments.inventory),
            days_folder=Path(arguments.days),
            purpose=arguments.purpose,
        )
        relative = folder.relative_to(workspace).as_posix()
        emit(with_exit({"status": "published", "folder": relative}, 0))
        say(f"Observaciones de {arguments.purpose} publicadas en {relative}")
        return 0

    def progress(done: int, total: int) -> None:
        say(f"{done} de {total} simulaciones")

    result = run_calibration(
        workspace,
        Path(arguments.case),
        Path(arguments.observations),
        program_folder=Path(arguments.program),
        protocol_path=Path(arguments.protocol),
        workers=arguments.workers,
        sumo=None if arguments.sumo_bin is None else Path(arguments.sumo_bin),
        candidate_limit=arguments.limit,
        progress=progress,
    )
    emit(with_exit(result.model_dump(mode="json"), 0))
    say(
        f"Calibración publicada en {result.folder}: elegido el candidato {result.best}"
        f" (equivalentes dentro del ruido: {result.equivalents})"
    )
    for item in result.ranges:
        state = "identificado" if item["identified"] else "no identificado con estos datos"
        say(f"{item['parameter']}: de {item['low']} a {item['high']} ({state})")
    for warning in result.warnings:
        say(f"Aviso: {warning}")
    return 0
