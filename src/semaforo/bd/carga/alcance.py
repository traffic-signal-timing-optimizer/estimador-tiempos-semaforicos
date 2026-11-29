"""El alcance declarado de la base: qué parte de ``datos/`` se carga (ADR12, enmienda B1).

Desde el 2026-11-29 la base se regenera desde **un alcance escrito en git**
(``configs/bd/alcance.json``), no necesariamente desde todo ``datos/``. El alcance nombra los
protocolos que entran; el resto se deduce de los archivos, siguiendo lo que cada uno cita:

- **caso e hito:** siempre;
- **protocolo, búsqueda, conjunto de aprendizaje, selección y comparación:** si su protocolo está
  en el alcance;
- **corrida:** si la cita una búsqueda, una selección o una comparación del alcance, o si es la
  anterior de un reintento que entra;
- **entrenamiento:** si es de un conjunto de aprendizaje del alcance;
- **paquete:** si es de un entrenamiento del alcance;
- **consulta:** si respondió con un paquete del alcance;
- **conjunto de escenarios:** si es el de una partición que usa un conjunto de aprendizaje o una
  selección del alcance, o si tiene un escenario (nombre y huella) que buscó una búsqueda del
  alcance;
- **partición:** si es la de un conjunto de escenarios del alcance;
- **comparadores:** si su escenario está en un conjunto de escenarios del alcance;
- **decisión:** si decide sobre un archivo principal de una unidad del alcance;
- **escenario escrito a mano:** si lo buscó una búsqueda del alcance (nombre y huella).

**Lo que no se puede leer no se oculta:** queda en el alcance, y el cargador dice por qué no
entra. Lo que queda fuera no se borra: sigue en sus archivos, y la conciliación lo cuenta como
«fuera del alcance declarado», no como faltante.

El alcance describe solo la carpeta ``datos/`` de **su propio repositorio**. Para otra carpeta
(las pruebas, la demo del asesor) o sin archivo de alcance, todo está en el alcance, como antes.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from pydantic import Field, ValidationError

from semaforo.aprendizaje.bundle import MODEL_MANIFEST_FILE, ModelManifest
from semaforo.aprendizaje.dataset import read_dataset
from semaforo.aprendizaje.model_selection import read_selection
from semaforo.aprendizaje.split_store import read_split
from semaforo.aprendizaje.train import TrainingManifest
from semaforo.bd.carga.evaluacion import comparison_runs, selection_runs
from semaforo.bd.carga.fuentes import Source, Sources, discover
from semaforo.bd.carga.identidad import scenario_sha
from semaforo.bd.carga.modelo import CargaError
from semaforo.bd.carga.referencias import read_trace, trace_runs
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.store import read_query
from semaforo.evaluacion.comparison_store import read_comparison
from semaforo.referencias.comparators import ComparatorsManifest
from semaforo.simulacion.demand_inputs import read_scenario
from semaforo.trazabilidad.hashing import sha256_bytes

__all__ = ["SCOPE_FILE", "Scope", "Scoped", "apply_scope", "read_scope", "scoped_sources"]

SCOPE_FILE = "configs/bd/alcance.json"
MANIFEST = "manifiesto.json"
DATA_FOLDER = "datos"
MAX_SCOPE_BYTES = 64 * 1024


class Scope(FrozenModel):
    """El alcance declarado: los protocolos que entran, el motivo y el acta que lo aprobó."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    scope_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    protocols: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)
    acta: str = Field(min_length=1)


@dataclass(frozen=True)
class Scoped:
    """Lo que entra (``sources``) y lo que queda fuera, con el alcance y su huella."""

    scope: Scope
    sha256: str
    sources: Sources
    outside: tuple[Source, ...]

    def identity(self) -> dict[str, object]:
        """Lo que se registra de la carga: qué alcance se usó y cuánto dejó fuera."""
        return {
            "id": self.scope.scope_id,
            "sha256": self.sha256,
            "protocolos": list(self.scope.protocols),
            "fuera": len(self.outside),
        }


def read_scope(repository: Path | None) -> tuple[Scope, str] | None:
    """El alcance de ``repository`` y la huella de su archivo; ``None`` si no hay archivo.

    Raises:
        CargaError: INPUT_SCHEMA si el archivo existe pero no es un alcance válido (nunca se carga
            «todo» por un alcance roto).
    """
    if repository is None:
        return None
    path = repository / SCOPE_FILE
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file():
        raise CargaError(
            ErrorCode.PATH_NOT_ALLOWED, "el alcance no es un archivo común", SCOPE_FILE
        )
    data = path.read_bytes()
    if len(data) > MAX_SCOPE_BYTES:
        raise CargaError(ErrorCode.INPUT_SCHEMA, "el alcance es demasiado grande", SCOPE_FILE)
    try:
        scope = Scope.model_validate_json(data)
    except ValidationError as error:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA,
            f"el alcance no es válido ({error.error_count()} problemas)",
            SCOPE_FILE,
        ) from error
    return scope, sha256_bytes(data)


def _same_folder(first: Path, second: Path) -> bool:
    try:
        return first.resolve() == second.resolve()
    except OSError:
        return False


def _field(data: object, name: str) -> object:
    return cast("Mapping[str, object]", data).get(name) if isinstance(data, dict) else None


def _searched_scenario(trace: Mapping[str, object]) -> tuple[str, str] | None:
    """El escenario de una traza de búsqueda (nombre y huella), si la traza la guardó."""
    identity = trace.get("identity")
    name = _field(identity, "scenario_id")
    sha = _field(_field(identity, "inputs"), "scenario_sha256")
    if isinstance(name, str) and isinstance(sha, str):
        return name, sha
    return None


def _read[T](read: Callable[[], T]) -> T | None:
    """Lo leído, o ``None`` si no se puede leer (entonces la unidad queda en el alcance)."""
    try:
        return read()
    except (DomainError, CargaError, ValidationError, OSError, ValueError, KeyError):
        return None


class _Resolver:
    def __init__(self, workspace: Path, sources: Sources, scope: Scope) -> None:
        self.workspace = workspace
        self.sources = sources
        self.protocols = set(scope.protocols)
        self.inside: set[str] = set()
        self.runs: set[str] = set()
        self.datasets: set[str] = set()
        self.splits: set[str] = set()
        self.set_contents: set[str] = set()
        self.scenarios: set[str] = set()
        self.searched: set[tuple[str, str]] = set()
        self.trainings: set[str] = set()
        self.models: set[str] = set()

    def keep(self, source: Source, decided: bool | None) -> None:
        """``decided`` es ``None`` si no se pudo leer: entra igual (ver el módulo)."""
        if decided is None or decided:
            self.inside.add(source.key)

    def of(self, kind: str) -> list[Source]:
        return self.sources.of(kind)

    def path(self, relative: str) -> Path:
        return self.workspace / relative

    def json(self, relative: str) -> dict[str, object]:
        loaded = json.loads(self.path(relative).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(relative)
        return loaded  # pyright: ignore[reportUnknownVariableType]

    # --- cada clase ------------------------------------------------------------------------

    def protocols_(self) -> None:
        for source in self.of("protocol"):
            found = _read(lambda s=source: self.json(s.main)["protocol_id"])
            self.keep(source, None if found is None else found in self.protocols)

    def searches(self) -> None:
        for source in self.of("search"):
            trace = _read(lambda s=source: read_trace(self.workspace, s.folder))
            if trace is None:
                self.keep(source, None)
                continue
            inside = trace.stored.label.protocol_id in self.protocols
            if inside:
                found = _read(lambda t=trace: trace_runs(t))
                self.runs |= set(found or {})
                searched = _searched_scenario(trace.trace)
                if searched is not None:
                    self.searched.add(searched)
            self.keep(source, inside)

    def datasets_(self) -> None:
        for source in self.of("dataset"):
            stored = _read(lambda s=source: read_dataset(self.path(s.folder)))
            if stored is None:
                self.keep(source, None)
                continue
            inside = stored.dataset.protocol_id in self.protocols
            if inside:
                self.datasets.add(stored.dataset.dataset_id)
                self.splits.add(stored.dataset.split_id)
            self.keep(source, inside)

    def selections(self) -> None:
        for source in self.of("selection"):
            stored = _read(lambda s=source: read_selection(self.path(s.folder)))
            if stored is None:
                self.keep(source, None)
                continue
            inside = stored.selection.protocol_id in self.protocols
            if inside:
                self.splits.add(stored.selection.split_id)
                found = _read(lambda s=source: selection_runs(self.workspace, s.folder))
                self.runs |= set(found or {})
            self.keep(source, inside)

    def comparisons(self) -> None:
        for source in self.of("comparison"):
            stored = _read(lambda s=source: read_comparison(self.path(s.folder)))
            if stored is None:
                self.keep(source, None)
                continue
            inside = stored.content.protocol_id in self.protocols
            if inside:
                found = _read(lambda s=source: comparison_runs(self.workspace, s.folder))
                self.runs |= set(found or {})
            self.keep(source, inside)

    def trainings_(self) -> None:
        for source in self.of("training"):
            manifest = _read(
                lambda s=source: TrainingManifest.model_validate_json(
                    self.path(s.main).read_bytes()
                )
            )
            if manifest is None:
                self.keep(source, None)
                continue
            inside = manifest.dataset_id in self.datasets
            if inside:
                self.trainings.add(manifest.training_id)
            self.keep(source, inside)

    def bundles(self) -> None:
        for source in self.of("bundle"):
            contract = _read(
                lambda s=source: ModelManifest.model_validate_json(
                    self.path(f"{s.folder}/{MODEL_MANIFEST_FILE}").read_bytes()
                )
            )
            if contract is None:
                self.keep(source, None)
                continue
            inside = contract.training_run_id in self.trainings
            if inside:
                self.models.add(contract.model_id)
            self.keep(source, inside)

    def queries(self) -> None:
        for source in self.of("query"):
            stored = _read(lambda s=source: read_query(self.path(s.folder)))
            if stored is None:
                self.keep(source, None)
                continue
            self.keep(source, stored.response.model_id in self.models)

    def splits_(self) -> None:
        """Las particiones de los conjuntos y selecciones del alcance, y luego las de cada
        conjunto de escenarios que entra (un conjunto se carga con su partición)."""
        stored_splits = [
            (source, _read(lambda s=source: read_split(self.path(s.folder))))
            for source in self.of("split")
        ]
        for _, stored in stored_splits:
            if stored is not None and stored.manifest.split_id in self.splits:
                self.set_contents.add(stored.manifest.scenario_set_content_id)
        self.scenario_sets()
        for source, stored in stored_splits:
            self.keep(
                source,
                None
                if stored is None
                else stored.manifest.scenario_set_content_id in self.set_contents,
            )

    def scenario_sets(self) -> None:
        """Los conjuntos de una partición del alcance o con un escenario que buscó una búsqueda
        del alcance (por nombre y huella: dos conjuntos pueden repetir un nombre)."""
        for source in self.of("scenario_set"):
            published = _read(lambda s=source: read_scenario_set(self.path(s.folder)))
            if published is None:
                self.keep(source, None)
                continue
            content = published.manifest.content_id
            pairs = {
                (scenario.scenario_id, scenario_sha(scenario)) for scenario in published.scenarios
            }
            inside = content in self.set_contents or bool(pairs & self.searched)
            if inside:
                self.set_contents.add(content)
                self.scenarios |= {name for name, _ in pairs}
            self.keep(source, inside)

    def hand_scenarios(self) -> None:
        """Un escenario escrito a mano entra si lo buscó una búsqueda del alcance."""
        cases = {
            (case.case_id, case.case_version): case
            for source in self.of("case")
            if (
                case := _read(
                    lambda s=source: Case.model_validate_json(self.path(s.main).read_bytes())
                )
            )
            is not None
        }
        for source in self.of("scenario"):
            raw = _read(lambda s=source: self.json(s.main))
            case = (
                None
                if raw is None
                else cases.get((str(raw.get("case_id")), str(raw.get("case_version"))))
            )
            scenario = (
                None
                if case is None
                else _read(lambda s=source, c=case: read_scenario(self.path(s.main), c))
            )
            if scenario is None:
                self.keep(source, None)
                continue
            inside = (scenario.scenario_id, scenario_sha(scenario)) in self.searched
            if inside:
                self.scenarios.add(scenario.scenario_id)
            self.keep(source, inside)

    def comparators(self) -> None:
        for source in self.of("comparators"):
            manifest = _read(
                lambda s=source: ComparatorsManifest.model_validate_json(
                    self.path(f"{s.folder}/{MANIFEST}").read_bytes()
                )
            )
            self.keep(source, None if manifest is None else manifest.scenario_id in self.scenarios)

    def runs_(self) -> None:
        """Las corridas citadas, más la anterior de cada reintento que entra."""
        names = {source.name for source in self.of("run")}
        pending = [run for run in self.runs if run in names]
        while pending:
            run = pending.pop()
            manifest = _read(lambda r=run: self.json(f"ejecuciones/{r}/manifest.json"))
            previous = None if manifest is None else manifest.get("retry_of")
            if isinstance(previous, str) and previous not in self.runs:
                self.runs.add(previous)
                pending.append(previous)
        for source in self.of("run"):
            self.keep(source, source.name in self.runs)

    def decisions(self) -> None:
        mains = {main for s in self.sources.items if s.key in self.inside for main in s.mains}
        for source in self.of("decision"):
            ruta = _read(lambda s=source: self.json(f"{s.folder}/decision.json")["ruta"])
            self.keep(source, None if ruta is None else ruta in mains)

    def resolve(self) -> set[str]:
        for source in self.sources.items:
            if source.kind in ("case", "milestone"):
                self.inside.add(source.key)
        self.protocols_()
        self.searches()
        self.datasets_()
        self.selections()
        self.comparisons()
        self.trainings_()
        self.bundles()
        self.queries()
        self.splits_()
        self.hand_scenarios()
        self.comparators()
        self.runs_()
        self.decisions()
        return self.inside


def apply_scope(workspace: Path, sources: Sources, found: tuple[Scope, str]) -> Scoped:
    """Separa lo que entra en el alcance de lo que queda fuera (ver el módulo)."""
    scope, digest = found
    inside = _Resolver(workspace, sources, scope).resolve()
    kept: Iterable[Source] = (s for s in sources.items if s.key in inside)
    outside = tuple(s for s in sources.items if s.key not in inside)
    return Scoped(scope=scope, sha256=digest, sources=Sources(tuple(kept)), outside=outside)


def scoped_sources(workspace: Path, repository: Path | None) -> tuple[Sources, Scoped | None]:
    """Lo publicado en ``workspace`` dentro del alcance declarado en ``repository`` (si hay)."""
    sources = discover(workspace)
    if repository is None or not _same_folder(workspace, repository / DATA_FOLDER):
        return sources, None  # el alcance describe solo el datos/ de su propio repositorio
    found = read_scope(repository)
    if found is None:
        return sources, None
    scoped = apply_scope(workspace, sources, found)
    return scoped.sources, scoped
