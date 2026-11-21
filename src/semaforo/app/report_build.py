"""Vista de la construcción: cada fase del modelo, con sus insumos y su estado (DEV21 F1; D1 de F0).

«Construcción muestra fase, insumos y estado» (diseño técnico, «Vistas y experiencia»). Para el caso
pedido recorre lo publicado en ``datos/derivados/<familia>/<caso>/``, fase por fase y en el orden en
que se construye:

escenarios → partición → búsqueda de referencia → comparadores → conjunto de aprendizaje →
entrenamiento → selección → paquete → consultas → comparaciones.

De cada carpeta muestra cuándo se publicó, su estado propio (por ejemplo, un paquete «borrador» o
«congelado»), sus insumos (los identificadores y huellas que nombra su manifiesto) y si se pudo
**verificar con su lector oficial**: una carpeta alterada o incompatible aparece con su código, no
se esconde. La página solo lee: no publica nada en ``derivados``.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from semaforo.aprendizaje.boosting import read_xgboost
from semaforo.aprendizaje.bundle import BUNDLES, read_bundle
from semaforo.aprendizaje.dataset import DATASETS
from semaforo.aprendizaje.model_selection import SELECTIONS, read_selection
from semaforo.aprendizaje.split_store import SPLITS, read_split
from semaforo.aprendizaje.train import TRAININGS, read_training
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.datos.scenario_set import SCENARIO_SETS, read_scenario_set
from semaforo.dominio.case import Case
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.store import QUERIES, read_query
from semaforo.evaluacion.comparison_store import COMPARISONS, read_comparison
from semaforo.referencias.comparators import COMPARATORS, read_comparators
from semaforo.referencias.label import LABELS, read_label
from semaforo.trazabilidad.fs import INCOMPLETE_DIR, TEMP_PREFIX, is_plain_folder
from semaforo.trazabilidad.verify import MAX_MANIFEST_BYTES, verify_files

__all__ = ["BuildFolder", "BuildPhase", "collect_build"]

MANIFEST = "manifiesto.json"
OWN_ID = frozenset({"run_id"})
"""Claves de identidad que no son insumos (la carpeta se identifica por su nombre)."""


@dataclass(frozen=True)
class BuildFolder:
    """Una carpeta publicada de una fase: lo que dice su manifiesto y si se pudo verificar."""

    name: str
    created_at: str | None
    own_status: str | None
    inputs: tuple[tuple[str, str], ...]
    verified: bool
    problem_code: str | None
    problem: str | None


@dataclass(frozen=True)
class BuildPhase:
    """Una fase de la construcción, con sus carpetas en orden."""

    key: str
    title: str
    meaning: str
    family: str
    folders: tuple[BuildFolder, ...]


Reader = Callable[[Path], object]


def _generic(folder: Path) -> object:
    """Lo que no tiene lector propio (el conjunto de aprendizaje): las huellas de su manifiesto."""
    data = _manifest(folder)
    files = data.get("files")
    if not isinstance(files, Mapping):
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el manifiesto no lista sus archivos", MANIFEST)
    verify_files(folder, cast("Mapping[str, str]", files), manifest=MANIFEST)
    return data


def _training(folder: Path) -> object:
    """Mediana o XGBoost, cada uno con su lector, según lo que diga su manifiesto."""
    if _manifest(folder).get("algorithm") == "xgboost":
        return read_xgboost(folder)
    return read_training(folder)


def _phases(case: Case, case_path: Path) -> list[tuple[str, str, str, str, Reader]]:
    order = read_case_order(case_path)

    def bundle(folder: Path) -> object:
        return read_bundle(folder, case, order)

    return [
        (
            "escenarios",
            "Escenarios",
            "Las demandas sintéticas que se simulan.",
            SCENARIO_SETS,
            read_scenario_set,
        ),
        (
            "particion",
            "Partición",
            "Qué escenarios son de entrenamiento, validación y prueba.",
            SPLITS,
            read_split,
        ),
        (
            "busqueda",
            "Búsqueda de referencia",
            "El mejor plan encontrado en SUMO para cada "
            "escenario: la etiqueta que aprende el modelo.",
            LABELS,
            read_label,
        ),
        (
            "comparadores",
            "Comparadores",
            "El plan vigente y Webster, para comparar.",
            COMPARATORS,
            read_comparators,
        ),
        (
            "conjunto",
            "Conjunto de aprendizaje",
            "Las etiquetas que entran al entrenamiento.",
            DATASETS,
            _generic,
        ),
        (
            "entrenamiento",
            "Entrenamiento",
            "Cada modelo entrenado con el conjunto.",
            TRAININGS,
            _training,
        ),
        (
            "seleccion",
            "Selección del modelo",
            "Qué modelo se eligió con los escenarios de validación.",
            SELECTIONS,
            read_selection,
        ),
        (
            "paquete",
            "Paquete del modelo",
            "El modelo cerrado, listo para consultar.",
            BUNDLES,
            bundle,
        ),
        (
            "consultas",
            "Consultas",
            "Las veces que se pidió un plan al modelo.",
            QUERIES,
            read_query,
        ),
        (
            "comparaciones",
            "Comparaciones",
            "El modelo frente a las otras alternativas en SUMO.",
            COMPARISONS,
            read_comparison,
        ),
    ]


def _manifest(folder: Path) -> dict[str, object]:
    path = folder / MANIFEST
    if path.is_symlink() or not path.is_file():
        raise DomainError(ErrorCode.INPUT_SCHEMA, "falta el manifiesto", MANIFEST)
    raw = path.read_bytes()
    if len(raw) > MAX_MANIFEST_BYTES:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el manifiesto es demasiado grande", MANIFEST)
    try:
        data = json.loads(raw)
    except ValueError as error:
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el manifiesto no es JSON", MANIFEST) from error
    if not isinstance(data, dict):
        raise DomainError(ErrorCode.INPUT_SCHEMA, "el manifiesto no es un objeto", MANIFEST)
    return cast("dict[str, object]", data)


def _inputs(data: Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    found: list[tuple[str, str]] = []
    for key, value in data.items():
        if key in OWN_ID or not isinstance(value, str):
            continue
        if key.endswith(("_id", "_sha256", "_folder")):
            found.append((key, value))
    return tuple(sorted(found))


def _folder(folder: Path, reader: Reader) -> BuildFolder:
    try:
        data = _manifest(folder)
    except DomainError as error:
        return BuildFolder(folder.name, None, None, (), False, error.code.value, error.message)
    created = data.get("created_at")
    own = data.get("status")
    problem_code = problem = None
    try:
        reader(folder)
    except DomainError as error:
        problem_code, problem = error.code.value, error.message
    except (OSError, ValueError) as error:  # un lector no debería dejarlas pasar; si pasa, se ve
        problem_code, problem = ErrorCode.INPUT_SCHEMA.value, type(error).__name__
    return BuildFolder(
        name=folder.name,
        created_at=created if isinstance(created, str) else None,
        own_status=own if isinstance(own, str) else None,
        inputs=_inputs(data),
        verified=problem_code is None,
        problem_code=problem_code,
        problem=problem,
    )


def _children(root: Path) -> Sequence[Path]:
    if not root.is_dir():
        return []
    return sorted(
        path
        for path in root.iterdir()
        if is_plain_folder(path)
        and path.name != INCOMPLETE_DIR
        and not path.name.startswith(TEMP_PREFIX)
    )


def collect_build(workspace: Path, case_path: Path) -> tuple[Case, list[BuildPhase]]:
    """El caso y cada fase de su construcción, con sus carpetas verificadas.

    Raises:
        CasoError: si el caso no se puede leer.
    """
    case = read_case(case_path)
    phases: list[BuildPhase] = []
    for key, title, meaning, family, reader in _phases(case, case_path):
        folders = tuple(
            _folder(folder, reader) for folder in _children(workspace / family / case.case_id)
        )
        phases.append(BuildPhase(key, title, meaning, family, folders))
    return case, phases
