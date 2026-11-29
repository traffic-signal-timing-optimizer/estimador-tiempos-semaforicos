"""El grupo ``model`` de la CLI (DEV17 F3): entrenar, elegir y empaquetar el modelo.

Solo traduce argumentos y resultados; la lógica está en ``semaforo.app.model_commands``.

- ``model train --dataset --algorithm [--config]``: publica un entrenamiento.
- ``model select --dataset --config [--proposals-only] [--workers] [--min-free-mb]``: propone,
  simula en validación, elige y publica la selección. Usa SUMO.
- ``model package --dataset --training --case``: publica el paquete del modelo (borrador).
- ``model freeze --bundle --dataset --protocol --case``: publica el paquete congelado.
- ``model verify --bundle --case``: abre un paquete con todas sus comprobaciones.
- ``model activate --bundle --case``: lo verifica y lo deja como modelo activo (DEV21 F3).
- ``model rollback --case``: vuelve al modelo activo anterior, si sigue siendo compatible.
- ``model active --case``: dice qué modelo está activo y si todavía se puede abrir.

Códigos de salida: 0 hecho; 2 argumentos, archivos o demanda inválidos; 3 modelo incompatible o
SUMO ausente; 4 fallo de una simulación; 5 algo alterado, una ruta no permitida o una carpeta que
ya existe; 6 congelar sin el protocolo congelado.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from semaforo.app.model_commands import (
    MAX_WORKERS,
    ActivePointer,
    BundleResult,
    SeedRecord,
    activate_model,
    freeze_model,
    package_model,
    rollback_model,
    select_model,
    show_active,
    train_model,
    verify_model,
)
from semaforo.cli.salida import emit, say, with_exit

__all__ = ["add_model_commands", "run_model"]


def _workers(text: str) -> int:
    try:
        value = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"no es un entero: {text!r}") from error
    if not 1 <= value <= MAX_WORKERS:
        raise argparse.ArgumentTypeError(f"debe ir de 1 a {MAX_WORKERS}")
    return value


def _megabytes(text: str) -> int:
    try:
        value = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"no es un entero: {text!r}") from error
    if value < 0:
        raise argparse.ArgumentTypeError("no puede ser negativo")
    return value


def add_model_commands(
    add_group: Callable[..., argparse.ArgumentParser],
) -> list[argparse.ArgumentParser]:
    """El grupo ``model``; devuelve sus comandos."""
    model = add_group("model", help="entrenar, elegir y empaquetar el modelo (DEV16 y DEV17)")
    actions = model.add_subparsers(dest="action", required=True)
    dataset_help = "carpeta del conjunto (derivados/conjuntos/<caso>/<fecha>_<huella>)"
    train = actions.add_parser("train", help="entrena con el conjunto y publica el entrenamiento")
    train.add_argument("--dataset", type=Path, required=True, help=dataset_help)
    train.add_argument(
        "--algorithm",
        choices=("median", "xgboost", "xgboost_plan"),
        required=True,
        help="xgboost_plan: XGBoost que elige un plan completo entre las etiquetas (ADR13)",
    )
    train.add_argument(
        "--config",
        type=Path,
        default=None,
        help=(
            "configuraciones (JSON); por defecto, las 12 de D14 para xgboost y las 4 de A4 para "
            "xgboost_plan"
        ),
    )
    select = actions.add_parser(
        "select", help="propone, simula en validación, elige y publica la selección (usa SUMO)"
    )
    select.add_argument("--dataset", type=Path, required=True, help=dataset_help)
    select.add_argument(
        "--config", type=Path, required=True, help="insumos y opciones de SUMO del caso (JSON)"
    )
    select.add_argument(
        "--proposals-only", action="store_true", help="solo las propuestas: no simula ni publica"
    )
    select.add_argument(
        "--workers", type=_workers, default=MAX_WORKERS, help="simulaciones a la vez (1 a 4)"
    )
    select.add_argument(
        "--min-free-mb",
        type=_megabytes,
        default=2000,
        help="memoria libre para lanzar una simulación (por defecto 2000)",
    )
    package = actions.add_parser("package", help="publica el paquete de un entrenamiento")
    package.add_argument("--dataset", type=Path, required=True, help=dataset_help)
    package.add_argument("--training", type=Path, required=True, help="carpeta del entrenamiento")
    package.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    freeze = actions.add_parser(
        "freeze", help="publica el paquete congelado (exige el protocolo congelado)"
    )
    freeze.add_argument("--bundle", type=Path, required=True, help="carpeta del paquete borrador")
    freeze.add_argument("--dataset", type=Path, required=True, help=dataset_help)
    freeze.add_argument("--protocol", type=Path, required=True, help="protocolo congelado (JSON)")
    freeze.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    verify = actions.add_parser("verify", help="abre un paquete con todas sus comprobaciones")
    verify.add_argument("--bundle", type=Path, required=True, help="carpeta del paquete")
    verify.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    activate = actions.add_parser(
        "activate", help="verifica el paquete y lo deja como modelo activo (DEV21)"
    )
    activate.add_argument("--bundle", type=Path, required=True, help="carpeta del paquete")
    activate.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    back = actions.add_parser("rollback", help="vuelve al modelo activo anterior, si es compatible")
    back.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    show = actions.add_parser("active", help="qué modelo está activo y si se puede abrir")
    show.add_argument("--case", type=Path, required=True, help="archivo case.json vigente")
    return [train, select, package, freeze, verify, activate, back, show]


def _pointer(pointer: ActivePointer, problem: str | None = None) -> int:
    emit(with_exit({**pointer.model_dump(mode="json"), "problem": problem}, 0))
    draft = " (borrador: no está congelado)" if pointer.bundle_status == "draft" else ""
    say(f"Modelo activo: {pointer.bundle_id}{draft}")
    say(f"Anterior: {pointer.previous_bundle_folder or 'ninguno'}")
    if problem is not None:
        say(f"Aviso: el paquete activo ya no se puede abrir ({problem})")
    return 0


def _bundle(result: BundleResult, workspace: Path) -> int:
    emit(with_exit(result.model_dump(mode="json"), 0))
    say(f"Paquete {result.bundle_id} ({result.bundle_status}): {result.status}")
    say(f"Carpeta: {(workspace / result.folder).resolve()}")
    return 0


def _progress(record: SeedRecord, done: int, total: int) -> None:
    delay = "sin cifra" if record.mean_delay_s is None else f"{record.mean_delay_s:.1f} s"
    say(f"[{done}/{total}] {record.scenario_id} {record.plan_key} {record.seed}: {delay}")


ACTIVE_ACTIONS = frozenset({"activate", "rollback", "active"})


def _active(arguments: argparse.Namespace, workspace: Path) -> int:
    """``activate``, ``rollback`` y ``active``: el modelo activo del caso (DEV21 F3)."""
    case = Path(arguments.case)
    if arguments.action == "activate":
        return _pointer(activate_model(workspace, Path(arguments.bundle), case))
    if arguments.action == "rollback":
        return _pointer(rollback_model(workspace, case))
    pointer, problem = show_active(workspace, case)
    if pointer is None:
        emit(with_exit({"active": None}, 0))
        say("No hay modelo activo para este caso")
        return 0
    return _pointer(pointer, problem)


def run_model(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``model`` pedido y devuelve su código de salida."""
    action = arguments.action
    if action == "train":
        config = None if arguments.config is None else Path(arguments.config)
        trained = train_model(workspace, Path(arguments.dataset), arguments.algorithm, config)
        emit(with_exit(trained.model_dump(mode="json"), 0))
        say(f"Entrenamiento {trained.training_id} ({trained.algorithm}) publicado")
        say(f"Error medio en entrenamiento: {trained.train_mae_s.get('all', float('nan')):.2f} s")
        return 0
    if action == "select":
        selected = select_model(
            workspace,
            Path(arguments.dataset),
            Path(arguments.config),
            proposals_only=bool(arguments.proposals_only),
            workers=int(arguments.workers),
            min_free_mb=int(arguments.min_free_mb),
            progress=_progress,
        )
        emit(with_exit(selected.model_dump(mode="json"), 0))
        say(f"{selected.proposals} propuestas ({selected.admissible} admisibles)")
        if selected.status == "published":
            say(f"Elegido: {selected.winner}. {selected.reason}")
        return 0
    if action == "package":
        return _bundle(
            package_model(
                workspace, Path(arguments.dataset), Path(arguments.training), Path(arguments.case)
            ),
            workspace,
        )
    if action == "freeze":
        return _bundle(
            freeze_model(
                workspace,
                Path(arguments.bundle),
                Path(arguments.dataset),
                Path(arguments.protocol),
                Path(arguments.case),
            ),
            workspace,
        )
    if action in ACTIVE_ACTIONS:
        return _active(arguments, workspace)
    return _bundle(verify_model(workspace, Path(arguments.bundle), Path(arguments.case)), workspace)
