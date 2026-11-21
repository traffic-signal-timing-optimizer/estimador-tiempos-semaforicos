"""``export`` y ``reproduce`` (DEV21 F2; D3 y D4 de F0; HU14, QA09 y QA29).

``export_object`` arma un paquete de **un objeto** con todo lo que necesita para verificarse, y solo
eso (la lista permitida está en ``trazabilidad.export``). Cada objeto se lee antes con su lector
oficial: lo alterado no se exporta. «El caso» es su ``case.json``, su red (con la huella que
declara), su orden de ajuste y, si existen, sus rutas y tipos de vehículo (``escenarios/<caso>/``).

| Objeto | Qué lleva |
|---|---|
| ``run`` | ``manifest.json`` y entradas de la corrida, sus métricas publicadas y el caso |
| ``query`` | La consulta, el paquete del modelo con que se hizo y el caso |
| ``model`` | El paquete del modelo y el caso |
| ``comparison`` | La comparación, sus consultas y paquetes, el resumen de cada corrida y el caso |

De cada corrida se exporta **solo el resumen** (decisión del PO, D3): sus entradas y sus cifras
medidas. Las salidas completas de SUMO quedan fuera y el manifiesto lo dice (``left_out``). Con
las entradas, la corrida se puede volver a simular.

``reproduce_run`` vuelve a simular una corrida publicada con sus mismas entradas y semilla y la
compara con la original con la réplica de DEV08: primero las huellas de las entradas, después las
salidas dentro de la tolerancia, sin comparar horas ni duraciones (QA09). Publica la corrida nueva
y el reporte de réplica; nunca toca la original.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from semaforo.app.replica import Tolerance, replicate
from semaforo.app.simulate import run_prepared
from semaforo.aprendizaje.bundle import read_bundle
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.caso.field_count_file import FIELD_COUNT_FILE, read_field_count
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.field_count import count_pairs
from semaforo.estimacion.store import QUERIES, read_query
from semaforo.evaluacion.comparison_store import COMPARISONS, read_comparison
from semaforo.evaluacion.published_metrics import METRICS, read_run_metrics
from semaforo.simulacion.environment import PROJECT_ROOT, process_environment
from semaforo.simulacion.replica import ReplicaReport
from semaforo.trazabilidad.export import ExportManifest, ExportObject, export_files, read_export
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.store import read_run, scan_files, utc_now

__all__ = ["ExportKind", "Reproduction", "export_object", "reproduce_run", "verify_export"]

ExportKind = Literal["run", "query", "model", "comparison"]
RUNS = "ejecuciones"
CASES = "casos"
BUNDLES = "derivados/paquetes"
ORDER_FILE = "orden_de_ajuste.json"
SHARED = "escenarios"
SHARED_FILES = ("rutas.json", "tipos.json")


@dataclass
class _Package:
    files: set[str]
    left_out: set[str]
    runs_without_outputs: int = 0
    """Corridas cuyas salidas completas de SUMO quedaron fuera (se informa una sola línea)."""

    def notes(self) -> list[str]:
        found = set(self.left_out)
        if self.runs_without_outputs:
            found.add(
                f"ejecuciones/<corrida>/outputs/ de {self.runs_without_outputs} corrida(s): las "
                "salidas completas de SUMO quedan fuera; se exporta solo el resumen (entradas y "
                "métricas)"
            )
        return sorted(found)


def _relative(workspace: Path, path: Path) -> str:
    return path.resolve().relative_to(workspace.resolve()).as_posix()


def _inside(workspace: Path, folder: Path, family: str, field: str) -> None:
    if not folder.resolve().is_relative_to((workspace / family).resolve()):
        raise DomainError(ErrorCode.PATH_NOT_ALLOWED, f"debe estar publicado en {family}", field)


def _folder_files(workspace: Path, folder: Path) -> Iterable[str]:
    base = _relative(workspace, folder)
    return (f"{base}/{name}" for name in scan_files(folder))


def _case(workspace: Path, case_id: str, package: _Package) -> None:
    """El caso, su red, su orden de ajuste y su conteo de campo, verificados (E1 de DEV21 F5).

    La red debe tener la huella que declara el caso; el orden de ajuste se lee con su lector. Solo
    se exporta lo que el caso usa, no cualquier archivo que haya en su carpeta.
    """
    folder = workspace / CASES / case_id
    case_path = folder / "case.json"
    if not case_path.is_file():
        raise DomainError(ErrorCode.INPUT_SCHEMA, f"falta el caso {case_id}", "case")
    case = read_case(case_path)
    base = _relative(workspace, folder)
    package.files.add(f"{base}/case.json")
    if case.network is not None:
        network = folder / case.network.path
        if not network.is_file() or sha256_file(network) != case.network.sha256:
            raise DomainError(
                ErrorCode.HASH_MISMATCH, "la red no es la que declara el caso", "network"
            )
        package.files.add(f"{base}/{case.network.path}")
    if (folder / ORDER_FILE).is_file():
        read_case_order(case_path)
        package.files.add(f"{base}/{ORDER_FILE}")
    if (folder / FIELD_COUNT_FILE).is_file():  # DEV22: las líneas del conteo de campo
        count_pairs(case, read_field_count(folder / FIELD_COUNT_FILE))
        package.files.add(f"{base}/{FIELD_COUNT_FILE}")
    shared = workspace / SHARED / case_id
    for name in SHARED_FILES:  # rutas y tipos: con ellos se arman entradas para otros planes
        if (shared / name).is_file():
            package.files.add(f"{SHARED}/{case_id}/{name}")


def _metrics(workspace: Path, case_id: str, run_id: str) -> Iterable[str]:
    """Las métricas publicadas de la corrida, leídas antes con su lector (hallazgo E1)."""
    folder = workspace / METRICS / case_id / run_id
    if not folder.is_dir():
        return ()
    read_run_metrics(folder)
    return _folder_files(workspace, folder)


def _run(workspace: Path, run_id: str, package: _Package) -> str:
    manifest = read_run(workspace / RUNS, run_id)
    base = f"{RUNS}/{run_id}"
    package.files.add(f"{base}/manifest.json")
    package.files.update(f"{base}/{artifact.path}" for artifact in manifest.inputs)
    if manifest.outputs:
        package.runs_without_outputs += 1
    metrics = list(_metrics(workspace, manifest.case_id, run_id))
    if not metrics:
        package.left_out.add(f"{base}: la corrida no tiene métricas publicadas")
    package.files.update(metrics)
    return manifest.case_id


def _bundle(workspace: Path, folder: Path, case_id: str, package: _Package) -> None:
    case_path = workspace / CASES / case_id / "case.json"
    read_bundle(folder, read_case(case_path), read_case_order(case_path))
    package.files.update(_folder_files(workspace, folder))


def _query(workspace: Path, folder: Path, package: _Package) -> str:
    stored = read_query(folder)
    package.files.update(_folder_files(workspace, folder))
    bundle = workspace / stored.manifest.bundle_folder
    _inside(workspace, bundle, BUNDLES, "bundle_folder")
    _bundle(workspace, bundle, stored.manifest.case_id, package)
    return stored.manifest.case_id


def _comparison(workspace: Path, folder: Path, package: _Package) -> str:
    stored = read_comparison(folder)
    package.files.update(_folder_files(workspace, folder))
    for query in sorted(set(stored.trace.queries.values())):
        if query:
            path = workspace / query
            _inside(workspace, path, QUERIES, "queries")
            _query(workspace, path, package)
    for run in stored.trace.runs:
        if run.run_id is not None:
            _run(workspace, run.run_id, package)
    return stored.manifest.case_id


def export_object(  # noqa: PLR0913  (los opcionales son de solo palabra clave)
    workspace: Path,
    kind: ExportKind,
    target: str,
    destination: Path,
    *,
    clock: Callable[[], datetime] = utc_now,
    environment: dict[str, str] | None = None,
) -> ExportManifest:
    """Exporta ``target`` (un ``run_id`` o una carpeta publicada) a ``destination``.

    Raises:
        DomainError: PATH_NOT_ALLOWED si la carpeta no está publicada donde corresponde o algo está
            fuera de la lista permitida; lo que lancen los lectores oficiales (alterado,
            incompleto, incompatible); RUN_EXISTS si el destino ya existe.
    """
    package = _Package(set(), set())
    if kind == "run":
        case_id = _run(workspace, target, package)
    else:
        folder = Path(target)
        family = {"query": QUERIES, "model": BUNDLES, "comparison": COMPARISONS}[kind]
        _inside(workspace, folder, family, kind)
        if kind == "query":
            case_id = _query(workspace, folder, package)
        elif kind == "comparison":
            case_id = _comparison(workspace, folder, package)
        else:
            case_id = folder.resolve().parent.name
            _bundle(workspace, folder, case_id, package)
        target = _relative(workspace, folder)
    _case(workspace, case_id, package)
    return export_files(
        workspace,
        sorted(package.files),
        destination,
        objects=[ExportObject(kind=kind, id=target)],
        left_out=package.notes(),
        environment=environment if environment is not None else process_environment(PROJECT_ROOT),
        clock=clock,
    )


@dataclass(frozen=True)
class Reproduction:
    """La corrida nueva y su comparación con la original."""

    original: str
    repeated: str
    repeated_status: str
    report: ReplicaReport | None
    report_folder: Path | None


def reproduce_run(
    workspace: Path,
    run_id: str,
    *,
    sumo: Path | None = None,
    tolerance: Tolerance | None = None,
) -> Reproduction:
    """Vuelve a simular ``run_id`` con sus entradas y la compara con la original (QA09).

    Raises:
        DomainError: lo de ``read_run`` (la original alterada o inexistente no se repite); lo de
            ``run_prepared`` y ``replicate``.
    """
    original = read_run(workspace / RUNS, run_id)
    if original.status != "succeeded":
        raise DomainError(
            ErrorCode.INPUT_SCHEMA, "solo se repite una corrida que terminó bien", "run_id"
        )
    report = run_prepared(workspace / RUNS / run_id / "inputs", workspace, sumo=sumo)
    if report.status != "succeeded":
        return Reproduction(run_id, report.run_id, report.status, None, None)
    replica, folder = replicate(workspace, run_id, report.run_id, tolerance=tolerance)
    return Reproduction(run_id, report.run_id, report.status, replica, folder)


def verify_export(package: Path) -> ExportManifest:
    """El manifiesto de un paquete exportado, después de verificarlo (huellas y lista permitida).

    Raises:
        TrazabilidadError: lo de ``read_export``.
    """
    return read_export(package)
