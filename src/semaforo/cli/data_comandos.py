"""El grupo ``data`` de la CLI (DEV22 F1; documento 01, «data prepare / quality»).

Solo traduce argumentos y resultados; la lógica está en ``semaforo.app.data_commands`` y
``semaforo.app.video_commands``.

- ``data prepare --case --counts``: valida el archivo de aforos (por movimiento o por pares de
  líneas), lo reparte entre carriles si hace falta y publica la tabla por movimiento y los
  periodos normalizados.
- ``data quality --case --counts --control [--window-start --window-end]
  [--max-relative-error] [--min-coverage]``: compara con el control y publica el reporte de
  calidad.
- ``data videos --case --inventory --videos``: huellas e inventario de los videos, que deben
  estar fuera del espacio de trabajo.

Códigos de salida (documento 01): 0 si se publicó; 2 si un archivo no es válido (con todas las
filas con problemas en stderr); 5 si una ruta no está permitida o la publicación ya existe.
"""

import argparse
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from semaforo.app.data_commands import prepare_data, quality_data
from semaforo.app.video_commands import inventory_videos
from semaforo.cli.salida import emit, say, with_exit

__all__ = ["add_data_commands", "run_data"]


def _instant(text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"fecha no válida {text!r}") from error
    if moment.tzinfo is None:
        raise argparse.ArgumentTypeError(f"la fecha {text!r} no tiene zona horaria")
    return moment


def _fraction(text: str) -> float:
    try:
        value = float(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"número no válido {text!r}") from error
    return value


def add_data_commands(
    add_group: Callable[..., argparse.ArgumentParser],
) -> list[argparse.ArgumentParser]:
    """El grupo ``data``; devuelve sus comandos."""
    data = add_group("data", help="aforos de campo, calidad e inventario de videos (DEV22)")
    actions = data.add_subparsers(dest="action", required=True)
    prepare = actions.add_parser("prepare", help="valida y normaliza un archivo de aforos")
    prepare.add_argument("--case", type=Path, required=True, help="case.json del caso")
    prepare.add_argument("--counts", type=Path, required=True, help="CSV de aforos")
    quality = actions.add_parser("quality", help="compara con el control y publica la calidad")
    quality.add_argument("--case", type=Path, required=True, help="case.json del caso")
    quality.add_argument("--counts", type=Path, required=True, help="CSV del conteo principal")
    quality.add_argument("--control", type=Path, required=True, help="CSV del conteo de control")
    quality.add_argument("--window-start", type=_instant, default=None, help="inicio del estudio")
    quality.add_argument("--window-end", type=_instant, default=None, help="fin del estudio")
    quality.add_argument(
        "--max-relative-error", type=_fraction, default=None, help="límite para excluir"
    )
    quality.add_argument(
        "--min-coverage", type=_fraction, default=None, help="cobertura mínima (0 a 1)"
    )
    videos = actions.add_parser("videos", help="inventario y huellas de los videos")
    videos.add_argument("--case", type=Path, required=True, help="case.json del caso")
    videos.add_argument("--inventory", type=Path, required=True, help="CSV del inventario")
    videos.add_argument(
        "--videos", type=Path, required=True, help="carpeta de los videos, fuera del proyecto"
    )
    return [prepare, quality, videos]


def run_data(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``data`` pedido y devuelve su código de salida."""
    if arguments.action == "prepare":
        result = prepare_data(workspace, Path(arguments.case), Path(arguments.counts))
        emit(with_exit(result.model_dump(mode="json"), 0))
        say(
            f"Aforos ({result.file_format}) publicados en {result.folder}: "
            f"{result.periods_complete} periodos completos y "
            f"{result.periods_incomplete} incompletos"
        )
        if result.not_counted:
            say(f"No se cuentan en campo: {', '.join(result.not_counted)}")
        return 0
    if arguments.action == "quality":
        report = quality_data(
            workspace,
            Path(arguments.case),
            Path(arguments.counts),
            Path(arguments.control),
            window_start=arguments.window_start,
            window_end=arguments.window_end,
            max_relative_error=arguments.max_relative_error,
            min_coverage=arguments.min_coverage,
        )
        emit(with_exit(report.model_dump(mode="json"), 0))
        say(
            f"Calidad publicada en {report.folder}: {report.windows_comparable} ventanas "
            f"comparables, {report.windows_not_comparable} no comparables y "
            f"{report.windows_unpaired} sin pareja"
        )
        return 0
    result = inventory_videos(
        workspace, Path(arguments.case), Path(arguments.inventory), Path(arguments.videos)
    )
    emit(with_exit(result.model_dump(mode="json"), 0))
    say(f"Inventario publicado en {result.folder}: {result.videos} videos")
    for pair in result.overlaps:
        say(f"Se solapan: {pair[0]} y {pair[1]}")
    for pair in result.repeated:
        say(f"Mismo archivo (misma huella): {pair[0]} y {pair[1]}")
    if result.accesses_never_full:
        say(f"Accesos que ningún video muestra completos: {', '.join(result.accesses_never_full)}")
    return 0
