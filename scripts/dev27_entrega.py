"""DEV27: paquete de entrega ENT4 de la prueba final, con su manifiesto (HU14, QA29).

Arma una carpeta **nueva** fuera de ``datos`` con tres partes y un índice:

- ``comparacion/``: ``export comparison`` de DEV21 (la comparación, sus consultas y paquetes, el
  resumen de cada corrida y el caso), con su ``exportacion.json``.
- ``congelamientos/``: los hitos de la prueba (protocolo, partición, modelo y apertura), el archivo
  del protocolo y la partición, exportados con la misma lista permitida.
- ``documentos/``: la página de resultados, la salida de ``dev26_indicadores.py``, las bitácoras
  de la réplica (``dev27_replica.py``) y las actas, copiadas del repositorio en el commit actual.
- ``entrega.json``: qué se entrega, de dónde sale, la huella de cada archivo de ``documentos/`` y
  de cada ``exportacion.json``, el resultado de la réplica (I9) y lo que quedó fuera.

Antes de copiar nada verifica: la comparación y cada hito con sus lectores oficiales; que cada hito
apunte al objeto de esta prueba; que sus actas y sus commits existan en git; y que el repositorio
no tenga cambios sin confirmar en lo que se entrega. Después de copiar, vuelve a verificar los dos
paquetes y comprueba que no haya ningún video. Nunca sobrescribe.

Uso, desde la raíz del proyecto:

    .venv\\Scripts\\python.exe scripts\\dev27_entrega.py --destination entregas\\<carpeta nueva>
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from semaforo.app.export_commands import export_object, verify_export
from semaforo.bd.carga.hitos import read_milestone
from semaforo.evaluacion.comparison_store import read_comparison
from semaforo.simulacion.environment import PROJECT_ROOT, process_environment
from semaforo.trazabilidad.export import (
    VIDEO_SUFFIXES,
    ExportObject,
    export_files,
    read_export,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datos"
COMPARISON = "derivados/comparaciones/caso-001/20261201T175341Z_9ad046a1"
PROTOCOL = "derivados/protocolos/caso-001/dev24-m1.json"
SPLIT = "derivados/particiones/caso-001/da718bd47f338f99"
MILESTONES = (
    "derivados/hitos/hito-20261201T170211Z-2500e198",
    "derivados/hitos/hito-20261201T170613Z-f592cdce",
    "derivados/hitos/hito-20261201T171134Z-82cd3a17",
    "derivados/hitos/hito-20261201T184040Z-53656ae0",
)
REPORT = "reportes/comparaciones/caso-001/20261201T205703Z_9ad046a1"
DOCUMENTS_FROM_DATA = (
    f"{REPORT}/informe.html",
    f"{REPORT}/manifiesto.json",
    "reportes/dev26-final/indicadores.txt",
    "evidencia/dev27/replica_consultas.jsonl",
    "evidencia/dev27/replica_corridas.jsonl",
    "evidencia/dev27/resumen_replica.txt",
)
ACTAS = (
    "docs/actas/2026-11-29-dev26-f0-decisiones.md",
    "docs/actas/2026-11-30-dev26-f1-cadena-final.md",
    "docs/actas/2026-12-01-dev26-hitos-congelamiento.md",
    "docs/actas/2026-12-01-dev26-apertura.md",
    "docs/actas/2026-12-01-dev26-resultado.md",
)
SCRIPTS = ("scripts/dev26_indicadores.py", "scripts/dev27_replica.py", "scripts/dev27_entrega.py")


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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _fail(message: str) -> None:
    raise SystemExit(f"No se arma la entrega: {message}")


def _check_milestones(experiment: str) -> list[dict[str, Any]]:
    """Lee cada hito verificado y comprueba que sea de esta prueba, con acta y commit en git."""
    out: list[dict[str, Any]] = []
    for folder in MILESTONES:
        milestone, _ = read_milestone(DATA, folder)
        data = milestone.model_dump(mode="json")
        acta = ROOT / data["acta"]
        if not acta.is_file():
            _fail(f"falta el acta {data['acta']} del hito {data['hito_id']}")
        committed = _git("show", f"{data['commit_codigo']}:{data['acta']}")
        if not committed:
            _fail(f"el acta {data['acta']} no está en el commit {data['commit_codigo']}")
        if data["tipo"] == "test_opened" and data["experimento_id"] != experiment:
            _fail(f"el hito {data['hito_id']} abre otro experimento: {data['experimento_id']}")
        out.append(
            {
                "carpeta": folder,
                "hito_id": data["hito_id"],
                "tipo": data["tipo"],
                "registrado_en": data["registrado_en"],
                "huella_objeto": data["huella_objeto"],
                "acta": data["acta"],
                "acta_sha256": data["acta_sha256"],
                "commit_codigo": data["commit_codigo"],
            }
        )
    return out


def _replica() -> dict[str, Any]:
    """Cuenta las bitácoras de la réplica (I9), la última línea de cada objeto."""
    out: dict[str, Any] = {}
    for name, log, key, good in (
        ("consultas", "replica_consultas.jsonl", "request_id", "equal"),
        ("corridas", "replica_corridas.jsonl", "original", "equivalent"),
    ):
        path = DATA / "evidencia" / "dev27" / log
        if not path.is_file():
            _fail(f"falta la bitácora de la réplica {log}")
        latest = {
            json.loads(line)[key]: json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line
        }
        same = sum(
            1
            for r in latest.values()
            if (r.get("equal") is True if good == "equal" else r.get("verdict") == good)
        )
        out[name] = {
            "repetidas": len(latest),
            "iguales": same,
            "porcentaje": round(same / len(latest) * 100, 2) if latest else None,
        }
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition(chr(10))[0])
    parser.add_argument("--destination", type=Path, required=True, help="carpeta nueva")
    destination = parser.parse_args().destination.resolve()
    if destination.exists():
        _fail(f"el destino ya existe: {destination}")
    if destination.is_relative_to(DATA.resolve()):
        _fail("el destino no puede estar dentro de datos")

    # 1. Verificar antes de copiar.
    pending = _git("status", "--porcelain", "--", *ACTAS, *SCRIPTS)
    if pending:
        _fail(f"hay cambios sin confirmar en lo que se entrega:\n{pending}")
    commit = _git("rev-parse", "HEAD")
    stored = read_comparison(DATA / COMPARISON)
    experiment = f"{stored.manifest.experiment_id}/{Path(COMPARISON).name}"
    milestones = _check_milestones(experiment)
    replica = _replica()
    print(f"Verificado: comparación {stored.manifest.content_id[:12]}, {len(milestones)} hitos")

    # 2. Exportar con la lista permitida.
    comparison = export_object(
        DATA, "comparison", str(DATA / COMPARISON), destination / "comparacion"
    )
    print(f"comparacion/: {len(comparison.files)} archivos")
    frozen_files = [PROTOCOL, *(f"{SPLIT}/{p.name}" for p in sorted((DATA / SPLIT).iterdir()))]
    for folder in MILESTONES:
        frozen_files.extend(f"{folder}/{p.name}" for p in sorted((DATA / folder).iterdir()))
    frozen = export_files(
        DATA,
        frozen_files,
        destination / "congelamientos",
        objects=[ExportObject(kind="comparison", id=COMPARISON)],
        left_out=[],
        environment=process_environment(PROJECT_ROOT),
    )
    print(f"congelamientos/: {len(frozen.files)} archivos")

    # 3. Documentos, copiados con su huella.
    documents: dict[str, str] = {}
    for relative in DOCUMENTS_FROM_DATA:
        source = DATA / relative
        if not source.is_file():
            _fail(f"falta {relative}")
        target = destination / "documentos" / "datos" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        documents[f"documentos/datos/{relative}"] = _sha256(target)
    for relative in (*ACTAS, *SCRIPTS):
        target = destination / "documentos" / "repositorio" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            subprocess.run(  # noqa: S603
                ["git", "show", f"HEAD:{relative}"],  # noqa: S607
                cwd=ROOT,
                check=True,
                capture_output=True,
            ).stdout
        )
        documents[f"documentos/repositorio/{relative}"] = _sha256(target)

    # 4. Verificar lo copiado.
    for package in ("comparacion", "congelamientos"):
        read_export(destination / package)
        verify_export(destination / package)
    videos = [p for p in destination.rglob("*") if p.suffix.lower() in VIDEO_SUFFIXES]
    if videos:
        _fail(f"apareció un video: {videos[0]}")
    for relative, digest in documents.items():
        if _sha256(destination / relative) != digest:
            _fail(f"cambió al copiarse: {relative}")

    size = sum(p.stat().st_size for p in destination.rglob("*") if p.is_file())
    count = sum(1 for p in destination.rglob("*") if p.is_file())
    manifest = {
        "schema_version": "1.0.0",
        "entrega": "ENT4",
        "creada_en": datetime.now(UTC).isoformat(),
        "origen_de_la_evidencia": stored.manifest.evidence_origin,
        "aviso": (
            "Datos sintéticos: ninguna cifra es observada en el cruce. Sin videos, originales "
            "ni salidas completas de SUMO."
        ),
        "commit": commit,
        "entorno": process_environment(PROJECT_ROOT),
        "experimento": experiment,
        "comparacion": {
            "carpeta": COMPARISON,
            "huella": stored.manifest.content_id,
            "commit_de_la_corrida": stored.manifest.environment.get("commit"),
        },
        "hitos": milestones,
        "paquetes": {
            name: {
                "exportacion_sha256": _sha256(destination / name / "exportacion.json"),
                "archivos": len(result.files),
                "quedo_fuera": list(result.left_out),
            }
            for name, result in (("comparacion", comparison), ("congelamientos", frozen))
        },
        "documentos": documents,
        "replica_I9": replica,
        "totales": {"archivos": count + 1, "bytes": size},
        "como_verificar": (
            "python -m semaforo export verify --package comparacion (y congelamientos); "
            "sha256 de cada archivo de documentos/ contra esta lista"
        ),
    }
    (destination / "entrega.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Entrega lista en {destination}: {count + 1} archivos, {size / 1e6:.0f} MB")
    print(f"entrega.json {_sha256(destination / 'entrega.json')}")
    print(f"Réplica: {replica}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
