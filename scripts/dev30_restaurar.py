"""DEV30: restaura el respaldo de la versión aceptada en una carpeta limpia (QA31).

1. Verifica **todo** el respaldo contra ``respaldo.json`` antes de copiar: si sobra, falta o
   cambió un archivo, no restaura nada. Solo admite de más los comprobantes que deja
   ``bd probar-respaldo`` junto al ``.dump`` en ``base/``, y los informa.
2. Clona el repositorio desde ``codigo/repositorio.bundle`` en
   ``<destino>/estimador-tiempos-semaforicos`` y deja el commit y la rama del respaldo.
3. Copia ``datos/`` y ``entrega/`` dentro del proyecto restaurado (``datos/`` y ``entregas/``) y
   vuelve a comprobar cada huella después de copiar.

No crea el entorno de Python ni toca la base: eso se hace después con los comandos del manual de
operación (``uv sync --frozen``, ``doctor`` y ``bd probar-respaldo``). Nunca sobrescribe.

Uso:

    python scripts\\dev30_restaurar.py --respaldo D:\\respaldos\\semaforo\\<respaldo>
        --destino <carpeta nueva>
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

MANIFEST = "respaldo.json"
PROJECT = "estimador-tiempos-semaforicos"
# ``bd probar-respaldo`` deja su comprobante junto al .dump: es lo único que puede sobrar.
PROBE_CHECK = re.compile(r"base/[^/]+\.dump\.verificacion-\d{8}T\d{6}Z\.json")


@dataclass(frozen=True)
class Backup:
    """Lo que hace falta de ``respaldo.json``."""

    commit: str
    branch: str
    files: dict[str, str]


def sha256(path: Path) -> str:
    """Huella SHA-256 de un archivo."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _fail(message: str) -> None:
    raise SystemExit(f"No se restaura: {message}")


def _git(*arguments: str) -> str:
    result = subprocess.run(  # noqa: S603  (git con argumentos fijos, sin shell)
        ["git", *arguments],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def verify(backup: Path) -> Backup:
    """El respaldo, después de comprobar que tiene exactamente sus archivos y sin cambios."""
    manifest_path = backup / MANIFEST
    if not manifest_path.is_file():
        _fail(f"falta {MANIFEST}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = {str(k): str(v) for k, v in dict(raw["archivos"]).items()}
    present = {
        path.relative_to(backup).as_posix()
        for path in backup.rglob("*")
        if path.is_file() and path.name != MANIFEST
    }
    extra = present - set(files)
    checks = {name for name in extra if PROBE_CHECK.fullmatch(name)}
    for name in sorted(checks):
        print(f"Comprobante de bd probar-respaldo agregado después del respaldo: {name}")
    if extra - checks:
        _fail(f"sobra un archivo: {sorted(extra - checks)[0]}")
    if set(files) - present:
        _fail(f"falta un archivo: {sorted(set(files) - present)[0]}")
    for relative, digest in sorted(files.items()):
        if sha256(backup / relative) != digest:
            _fail(f"cambió un archivo: {relative}")
    return Backup(commit=str(raw["commit"]), branch=str(raw["rama"]), files=files)


def _clone(backup: Path, record: Backup, project: Path) -> None:
    _git("clone", "--quiet", str(backup / "codigo" / "repositorio.bundle"), str(project))
    _git("-C", str(project), "checkout", "--quiet", "-B", record.branch, record.commit)
    head = _git("-C", str(project), "rev-parse", "HEAD")
    if head != record.commit:
        _fail(f"el clon quedó en {head}, no en {record.commit}")


def _place(project: Path, relative: str) -> Path | None:
    if relative.startswith("datos/"):
        return project / relative
    if relative.startswith("entrega/"):
        return project / "entregas" / relative.removeprefix("entrega/")
    return None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition(chr(10))[0])
    parser.add_argument("--respaldo", type=Path, required=True, help="carpeta del respaldo")
    parser.add_argument("--destino", type=Path, required=True, help="carpeta nueva")
    arguments = parser.parse_args()
    backup = arguments.respaldo.resolve()
    target = arguments.destino.resolve()
    if target.exists():
        _fail(f"el destino ya existe: {target}")
    record = verify(backup)
    print(f"Respaldo íntegro: {len(record.files)} archivos, commit {record.commit}")
    project = target / PROJECT
    target.mkdir(parents=True)
    _clone(backup, record, project)
    copied = 0
    for relative, digest in sorted(record.files.items()):
        destination = _place(project, relative)
        if destination is None:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(backup / relative, destination)
        if sha256(destination) != digest:
            _fail(f"cambió al copiarse: {relative}")
        copied += 1
    print(f"Restaurado en {project}: commit {record.commit}, {copied} archivos de datos y entrega")
    print("Sigue: uv sync --frozen, doctor y las comprobaciones del manual de operación")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
