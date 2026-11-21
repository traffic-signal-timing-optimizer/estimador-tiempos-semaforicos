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
- ``data prepare`` acepta además ``--inventory`` (cada conteo debe ser de un video del inventario
  y caer en sus horas) y ``--counted-by`` (quién contó).
- ``data control --counts-folder --seed [--fraction --minimum]``: sorteo del control (D5).
- ``data days-propose --inventory --seed [--validation-fraction]`` y ``data days-freeze
  --inventory --approved-by (--proposal | --assignment)``: reparto de días (D8).
- ``data plan --case --plan --program``: plan medido frente al programa vigente (D7).
- ``data measures --case``: medidas de campo frente a la red (D6).

Códigos de salida (documento 01): 0 si se publicó; 2 si un archivo no es válido (con todas las
filas con problemas en stderr); 5 si una ruta no está permitida o la publicación ya existe.
"""

import argparse
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from semaforo.app.data_commands import prepare_data, quality_data
from semaforo.app.field_commands import (
    FieldResult,
    draw_control_periods,
    freeze_days,
    measure_report,
    observed_plan_report,
    propose_day_split,
)
from semaforo.app.video_commands import inventory_videos
from semaforo.cli.salida import emit, say, with_exit

__all__ = ["add_data_commands", "run_data"]

FIELD_ACTIONS = frozenset({"control", "days-propose", "days-freeze", "plan", "measures"})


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
    prepare.add_argument(
        "--inventory", type=Path, default=None, help="inventario publicado con data videos"
    )
    prepare.add_argument("--counted-by", default=None, help="quién contó")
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
    control = actions.add_parser("control", help="sortea los periodos que se recuentan (D5)")
    control.add_argument("--counts-folder", type=Path, required=True, help="aforos publicados")
    control.add_argument("--seed", type=int, required=True, help="semilla del sorteo")
    control.add_argument("--fraction", type=_fraction, default=None, help="fracción (0.10)")
    control.add_argument("--minimum", type=int, default=None, help="mínimo de periodos (2)")
    propose = actions.add_parser("days-propose", help="propone el reparto de días (D8)")
    propose.add_argument("--inventory", type=Path, required=True, help="inventario publicado")
    propose.add_argument("--seed", type=int, required=True, help="semilla del sorteo")
    propose.add_argument(
        "--validation-fraction", type=_fraction, default=None, help="fracción de comprobación"
    )
    freeze = actions.add_parser("days-freeze", help="congela el reparto aprobado (D8)")
    freeze.add_argument("--inventory", type=Path, required=True, help="inventario publicado")
    freeze.add_argument("--approved-by", required=True, help="quién aprueba")
    freeze.add_argument("--proposal", type=Path, default=None, help="propuesta publicada")
    freeze.add_argument("--assignment", type=Path, default=None, help="CSV fecha,grupo corregido")
    plan = actions.add_parser("plan", help="plan del semáforo medido en el video (D7)")
    plan.add_argument("--case", type=Path, required=True, help="case.json del caso")
    plan.add_argument("--plan", type=Path, required=True, help="CSV de la hoja Plan observado")
    plan.add_argument("--program", type=Path, required=True, help="programa vigente publicado")
    measures = actions.add_parser("measures", help="medidas de campo frente a la red (D6)")
    measures.add_argument("--case", type=Path, required=True, help="case.json del caso")
    return [prepare, quality, videos, control, propose, freeze, plan, measures]


def run_data(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``data`` pedido y devuelve su código de salida."""
    if arguments.action == "prepare":
        result = prepare_data(
            workspace,
            Path(arguments.case),
            Path(arguments.counts),
            inventory_folder=None if arguments.inventory is None else Path(arguments.inventory),
            counted_by=arguments.counted_by,
        )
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
    if arguments.action in FIELD_ACTIONS:
        return _field(arguments, workspace)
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


def _optional(arguments: argparse.Namespace, *names: str) -> dict[str, object]:
    """Solo las opciones que se dieron: las demás toman el valor por defecto del comando."""
    return {
        name: getattr(arguments, name) for name in names if getattr(arguments, name) is not None
    }


def _field(arguments: argparse.Namespace, workspace: Path) -> int:
    action = arguments.action
    result: FieldResult
    if action == "control":
        result = draw_control_periods(
            workspace,
            Path(arguments.counts_folder),
            seed=arguments.seed,
            **_optional(arguments, "fraction", "minimum"),  # type: ignore[arg-type]
        )
    elif action == "days-propose":
        result = propose_day_split(
            workspace,
            Path(arguments.inventory),
            seed=arguments.seed,
            **_optional(arguments, "validation_fraction"),  # type: ignore[arg-type]
        )
    elif action == "days-freeze":
        result = freeze_days(
            workspace,
            Path(arguments.inventory),
            approved_by=arguments.approved_by,
            proposal_folder=None if arguments.proposal is None else Path(arguments.proposal),
            assignment_csv=None if arguments.assignment is None else Path(arguments.assignment),
        )
    elif action == "plan":
        result = observed_plan_report(
            workspace, Path(arguments.case), Path(arguments.plan), Path(arguments.program)
        )
    else:
        result = measure_report(workspace, Path(arguments.case))
    emit(with_exit(result.model_dump(mode="json"), 0))
    say(f"Publicado en {result.folder}")
    for warning in result.warnings:
        say(f"Aviso: {warning}")
    return 0
