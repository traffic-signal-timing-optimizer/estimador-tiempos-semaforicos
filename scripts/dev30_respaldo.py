"""DEV30: respaldo de la versión aceptada (documento 03, «Backup y restauración»; QA31).

Copia en una carpeta **nueva** lo que hace falta para volver a levantar la versión aceptada en otra
carpeta o en otra laptop, con la huella de cada archivo en ``respaldo.json``:

- ``codigo/repositorio.bundle``: el repositorio completo (``git bundle --all``). Contiene el código,
  ``uv.lock``, las actas y las huellas de la base. Solo lo confirmado en git.
- ``datos/``: ``casos/``, ``escenarios/`` y ``derivados/`` sin las entradas ni las métricas de las
  corridas de desarrollo (son decenas de GB y se regeneran simulando). Sí van el caso, los
  escenarios, las particiones, los protocolos, las etiquetas, los conjuntos, los entrenamientos, los
  paquetes del modelo, las selecciones, los hitos, las consultas, las comparaciones y el modelo
  activo si existe.
- ``datos/ejecuciones/`` y ``datos/derivados/metricas/``: **completas** (con las salidas de SUMO)
  solo las corridas de muestra que se piden con ``--muestra``, para probar la restauración con
  ``reproduce``.
- ``entrega/``: el paquete ENT4 de DEV27, tal cual.
- ``base/``: el respaldo de la base (``bd respaldar``) que se indica con ``--dump``, con su ficha y
  su huella.

Nunca copia ``originales/`` (videos y aforos crudos: se respaldan aparte, con su autorización),
``evidencia/`` ni ``reportes/`` (se regeneran), ni carpetas ocultas o a medio publicar.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev30_respaldo.py
        --destination D:\\respaldos\\semaforo\\<nueva>
        --dump D:\\respaldos\\semaforo\\<versión>\\<fecha>.dump --muestra <archivo con run_id>
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from semaforo.simulacion.environment import PROJECT_ROOT, process_environment
from semaforo.trazabilidad.store import read_run

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
DELIVERY = ROOT / "entregas" / "ENT4-DEV26-sintetico"
WHOLE = ("casos", "escenarios")
HEAVY = frozenset({"entradas", "metricas", "replicas"})
RUNS = "ejecuciones"
METRICS = "derivados/metricas"
MANIFEST = "respaldo.json"


def sha256(path: Path) -> str:
    """Huella SHA-256 de un archivo."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _visible(path: Path, base: Path) -> bool:
    return not any(part.startswith(".") for part in path.relative_to(base).parts)


def _copy_tree(source: Path, target: Path) -> int:
    count = 0
    for path in sorted(source.rglob("*")):
        if not path.is_file() or not _visible(path, source):
            continue
        destination = target / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        count += 1
    return count


def _git(*arguments: str) -> str:
    result = subprocess.run(  # noqa: S603  (git con argumentos fijos, sin shell)
        ["git", *arguments],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _fail(message: str) -> None:
    raise SystemExit(f"No se hace el respaldo: {message}")


def main() -> int:  # noqa: PLR0912, PLR0915  (un recorrido lineal, paso por paso)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition(chr(10))[0])
    parser.add_argument("--destination", type=Path, required=True, help="carpeta nueva")
    parser.add_argument("--dump", type=Path, required=True, help="respaldo de la base (.dump)")
    parser.add_argument("--muestra", type=Path, required=True, help="run_id, uno por línea")
    arguments = parser.parse_args()
    destination = arguments.destination.resolve()
    if destination.exists():
        _fail(f"el destino ya existe: {destination}")
    if destination.is_relative_to(ROOT):
        _fail("el destino no puede estar dentro del proyecto")
    dump = arguments.dump.resolve()
    card = dump.with_name(dump.name + ".ficha.json")
    digest_file = dump.with_name(dump.name + ".sha256")
    for needed in (dump, card, digest_file, DELIVERY / "entrega.json"):
        if not needed.is_file():
            _fail(f"falta {needed}")
    if digest_file.read_text(encoding="utf-8").split()[0] != sha256(dump):
        _fail("el respaldo de la base no coincide con su huella")
    sample = [
        line.strip()
        for line in arguments.muestra.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for run_id in sample:
        manifest = read_run(DATA / RUNS, run_id)  # verifica la corrida antes de copiarla
        if manifest.status != "succeeded":
            _fail(f"la corrida {run_id} no terminó bien")
    tracked_changes = _git("status", "--porcelain", "--untracked-files=no")
    if tracked_changes:
        _fail(f"hay cambios sin confirmar en el repositorio:\n{tracked_changes}")
    commit = _git("rev-parse", "HEAD")
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")

    temporary = destination.with_name(f".{destination.name}.parcial")
    if temporary.exists():
        _fail(f"quedó una copia a medias de un intento anterior: {temporary}")
    (temporary / "codigo").mkdir(parents=True)
    _git("bundle", "create", str(temporary / "codigo" / "repositorio.bundle"), "--all")
    counts: dict[str, int] = {}
    for name in WHOLE:
        counts[name] = _copy_tree(DATA / name, temporary / "datos" / name)
    for folder in sorted((DATA / "derivados").iterdir()):
        if folder.is_dir() and folder.name not in HEAVY and not folder.name.startswith("."):
            counts[f"derivados/{folder.name}"] = _copy_tree(
                folder, temporary / "datos" / "derivados" / folder.name
            )
    for run_id in sample:
        manifest = read_run(DATA / RUNS, run_id)
        counts[f"{RUNS}/{run_id}"] = _copy_tree(
            DATA / RUNS / run_id, temporary / "datos" / RUNS / run_id
        )
        metrics = DATA / METRICS / manifest.case_id / run_id
        if metrics.is_dir():
            counts[f"{METRICS}/{manifest.case_id}/{run_id}"] = _copy_tree(
                metrics, temporary / "datos" / METRICS / manifest.case_id / run_id
            )
    counts["entrega"] = _copy_tree(DELIVERY, temporary / "entrega" / DELIVERY.name)
    (temporary / "base").mkdir()
    for file in (dump, card, digest_file):
        shutil.copyfile(file, temporary / "base" / file.name)

    files = {
        path.relative_to(temporary).as_posix(): sha256(path)
        for path in sorted(temporary.rglob("*"))
        if path.is_file()
    }
    size = sum((temporary / relative).stat().st_size for relative in files)
    record = {
        "schema_version": "1.0.0",
        "creado_en": datetime.now(UTC).isoformat(),
        "commit": commit,
        "rama": branch,
        "entorno": process_environment(PROJECT_ROOT),
        "base": {
            "dump": f"base/{dump.name}",
            "version_del_esquema": dump.parent.name,
            "ficha": f"base/{card.name}",
        },
        "corridas_de_muestra": sample,
        "conteos": counts,
        "excluido": {
            "originales/": "videos y aforos crudos: se respaldan aparte, con su autorización",
            "derivados/entradas, derivados/metricas y ejecuciones/ (salvo la muestra)": (
                "corridas de desarrollo: decenas de GB que se regeneran simulando"
            ),
            "derivados/replicas, evidencia/, reportes/": "se regeneran con los comandos",
            "archivos sin confirmar en git": "solo va lo confirmado (git bundle)",
        },
        "totales": {"archivos": len(files), "bytes": size},
        "archivos": files,
    }
    (temporary / MANIFEST).write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    temporary.rename(destination)
    print(f"Respaldo en {destination}: {len(files)} archivos, {size / 1e6:.0f} MB, commit {commit}")
    print(f"{MANIFEST} {sha256(destination / MANIFEST)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
