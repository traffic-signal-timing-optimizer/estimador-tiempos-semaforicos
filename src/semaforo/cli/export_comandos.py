"""Los grupos ``export`` y ``reproduce`` de la CLI (DEV21 F2; HU14, QA09 y QA29).

Solo traduce argumentos y resultados; la lógica está en ``semaforo.app.export_commands``.

- ``export run --run-id`` / ``query --query`` / ``model --bundle`` / ``comparison --comparison``,
  con ``--destination`` (una carpeta nueva, fuera de ``datos``): el paquete con su
  ``exportacion.json``.
- ``export verify --package``: comprueba un paquete exportado (huellas y lista permitida).
- ``reproduce --run-id [--sumo-bin]``: vuelve a simular la corrida y la compara con la original.

Códigos de salida (documento 01): 0 si terminó (en ``reproduce``, si la réplica es equivalente);
1 si la réplica no es equivalente o la corrida nueva no terminó; 2 si algo no es válido; 5 si algo
fue alterado o el destino ya existe.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from semaforo.app.export_commands import export_object, reproduce_run, verify_export
from semaforo.cli.salida import emit, say, with_exit

__all__ = ["add_export_commands", "run_export", "run_reproduce"]

NOT_EQUIVALENT = 1
TARGETS = {"run": "run_id", "query": "query", "model": "bundle", "comparison": "comparison"}


def add_export_commands(
    add_group: Callable[..., argparse.ArgumentParser],
) -> list[argparse.ArgumentParser]:
    """Los grupos ``export`` y ``reproduce``; devuelve sus comandos."""
    export = add_group("export", help="exporta evidencia autorizada con sus huellas (DEV21)")
    actions = export.add_subparsers(dest="action", required=True)
    commands: list[argparse.ArgumentParser] = []
    for kind, option, help_text in (
        ("run", "--run-id", "el resumen de una corrida: entradas y métricas"),
        ("query", "--query", "una consulta publicada y su paquete"),
        ("model", "--bundle", "un paquete del modelo"),
        ("comparison", "--comparison", "una comparación, sus consultas y sus corridas"),
    ):
        command = actions.add_parser(kind, help=help_text)
        command.add_argument(option, dest=TARGETS[kind], required=True)
        command.add_argument(
            "--destination", type=Path, required=True, help="carpeta nueva, fuera de datos"
        )
        commands.append(command)
    verify = actions.add_parser("verify", help="comprueba un paquete exportado")
    verify.add_argument("--package", type=Path, required=True, help="carpeta del paquete")
    commands.append(verify)
    reproduce = add_group("reproduce", help="vuelve a simular una corrida y la compara (DEV21)")
    reproduce.add_argument("--run-id", required=True, help="la corrida publicada que se repite")
    reproduce.add_argument(
        "--sumo-bin", type=Path, default=None, help="SUMO; por defecto, SUMO_HOME"
    )
    commands.append(reproduce)
    return commands


def run_export(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta el comando ``export`` pedido y devuelve su código de salida."""
    if arguments.action == "verify":
        manifest = verify_export(Path(arguments.package))
        emit(with_exit(manifest.model_dump(mode="json"), 0))
        say(f"Paquete íntegro: {len(manifest.files)} archivos con su huella")
        return 0
    kind = arguments.action
    manifest = export_object(
        workspace, kind, str(getattr(arguments, TARGETS[kind])), Path(arguments.destination)
    )
    emit(with_exit(manifest.model_dump(mode="json"), 0))
    say(f"Exportados {len(manifest.files)} archivos en {Path(arguments.destination).resolve()}")
    for item in manifest.left_out:
        say(f"Queda fuera: {item}")
    return 0


def run_reproduce(arguments: argparse.Namespace, workspace: Path) -> int:
    """Ejecuta ``reproduce`` y devuelve su código de salida."""
    sumo = None if arguments.sumo_bin is None else Path(arguments.sumo_bin)
    result = reproduce_run(workspace, str(arguments.run_id), sumo=sumo)
    data: dict[str, object] = {
        "original": result.original,
        "repeated": result.repeated,
        "repeated_status": result.repeated_status,
        "verdict": None if result.report is None else result.report.verdict,
        "report_folder": None if result.report_folder is None else str(result.report_folder),
    }
    if result.report is None:
        emit(with_exit(data, NOT_EQUIVALENT))
        say(f"La corrida nueva {result.repeated} terminó con estado {result.repeated_status}")
        return NOT_EQUIVALENT
    equivalent = result.report.verdict == "equivalent"
    code = 0 if equivalent else NOT_EQUIVALENT
    emit(with_exit(data, code))
    say(f"Réplica {result.original} y {result.repeated}: {result.report.verdict}")
    return code
