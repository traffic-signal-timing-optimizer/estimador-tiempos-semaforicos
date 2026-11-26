"""Cómo se identifica un escenario o una familia en la base (DEV31, cambio D12 de DEV24/25).

Dos conjuntos de escenarios pueden usar el mismo nombre para escenarios distintos (por ejemplo,
``P1-N055-V01-S01`` en DEV16 y en DEV24, con otra demanda y otra semilla). La base no puede
guardar dos filas con la misma clave, así que **la clave que se guarda no es solo el nombre**:

- escenario: ``<nombre>@<primeros 12 caracteres de la huella del escenario>``;
- familia: ``<nombre>@<primeros 12 caracteres de la huella de su contenido>``.

La huella sale del contenido, no del conjunto: el mismo escenario publicado en dos conjuntos es
una sola fila, y dos escenarios distintos con el mismo nombre son dos filas. Cada archivo que habla
de un escenario lo identifica con lo que ya trae: la corrida y la búsqueda traen la huella del
escenario; la comparación, el archivo del escenario; la selección, la partición de su conjunto.
Un nombre suelto que calza con más de un escenario no se adivina: se rechaza con su motivo.
"""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from semaforo.aprendizaje.split_store import read_split
from semaforo.bd.carga.modelo import CargaError
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.scenario import Scenario
from semaforo.dominio.scenario_spec import Family
from semaforo.simulacion.prepare import canonical_json_sha256

if TYPE_CHECKING:
    from semaforo.bd.carga.fuentes import Sources

__all__ = [
    "SHA_CHARS",
    "Entry",
    "Identities",
    "activate",
    "active",
    "current",
    "family_content",
    "family_key",
    "scenario_key",
]

SHA_CHARS = 12
MAX_SCENARIO_BYTES = 1024 * 1024
MANIFEST = "manifiesto.json"


def scenario_key(scenario_id: str, sha256: str) -> str:
    """La clave del escenario en la base: su nombre y los primeros caracteres de su huella."""
    return f"{scenario_id}@{sha256[:SHA_CHARS]}"


def scenario_sha(scenario: Scenario) -> str:
    """La huella del escenario completo (la misma que guardan las corridas)."""
    return canonical_json_sha256(scenario.model_dump(mode="json"))


def family_content(scenario: Scenario, family: Family | None) -> dict[str, object]:
    """Las columnas de la fila de la familia que no son su clave (con ellas se saca la huella)."""
    return {
        "caso_id": scenario.case_id,
        "caso_version": scenario.case_version,
        "nombre": scenario.group_id,
        "origen": scenario.origin,
        "variantes": None if family is None else family.variants,
        "semillas": None if family is None else family.seeds,
        "rangos_demanda": None
        if family is None
        else [row.model_dump(mode="json") for row in family.demand],
    }


def family_key(scenario: Scenario, family: Family | None) -> str:
    """La clave de la familia en la base: su nombre y los primeros caracteres de su huella."""
    digest = canonical_json_sha256(family_content(scenario, family))
    return f"{scenario.group_id}@{digest[:SHA_CHARS]}"


@dataclass(frozen=True)
class Entry:
    """Un escenario conocido: su nombre, su huella, sus claves en la base y su conjunto."""

    name: str
    sha256: str
    key: str
    family: str
    set_id: str | None


@dataclass
class Identities:
    """Los escenarios publicados en ``datos/``, para pasar de un nombre a su clave en la base."""

    entries: dict[str, Entry] = field(default_factory=dict[str, Entry])
    by_name: dict[str, list[Entry]] = field(default_factory=dict[str, list[Entry]])
    by_set: dict[str, dict[str, Entry]] = field(default_factory=dict[str, dict[str, Entry]])
    split_set: dict[str, str] = field(default_factory=dict[str, str])
    workspace: Path | None = None

    def add(self, entry: Entry) -> None:
        if entry.key in self.entries:
            return
        self.entries[entry.key] = entry
        self.by_name.setdefault(entry.name, []).append(entry)

    def add_set_member(self, set_id: str, entry: Entry) -> None:
        self.add(entry)
        self.by_set.setdefault(set_id, {})[entry.name] = self.entries[entry.key]

    def with_sha(self, name: str, sha256: str) -> Entry:
        """El escenario de ese nombre y esa huella (la corrida o la búsqueda la traen)."""
        found = self.entries.get(scenario_key(name, sha256))
        if found is None:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA,
                f"falta el escenario {name} con la huella {sha256[:SHA_CHARS]}",
                name,
            )
        return found

    def lookup(self, name: str) -> Entry | None:
        """El único escenario con ese nombre; ``None`` si no hay ninguno.

        Si hay varios, el archivo tiene que decir cuál: no se adivina.
        """
        found = self.by_name.get(name, [])
        if len(found) > 1:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA,
                f"el escenario {name} está en {len(found)} versiones distintas: "
                "el archivo no dice cuál",
                name,
            )
        return found[0] if found else None

    def in_split(self, split_id: str, name: str) -> Entry | None:
        """El escenario de ese nombre en el conjunto de esa partición."""
        set_id = self.split_set.get(split_id)
        if set_id is not None:
            found = self.by_set.get(set_id, {}).get(name)
            if found is not None:
                return found
        return self.lookup(name)

    def in_file(self, relative: str) -> Entry:
        """El escenario de un archivo de ``datos/`` (la comparación lo declara así)."""
        if self.workspace is None:
            raise CargaError(ErrorCode.INPUT_SCHEMA, "no hay carpeta de datos", relative)
        try:
            scenario = Scenario.model_validate_json(
                (self.workspace / relative).read_bytes()[:MAX_SCENARIO_BYTES]
            )
        except (OSError, ValueError) as error:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA, f"no se pudo leer el escenario {relative}", relative
            ) from error
        return self.with_sha(scenario.scenario_id, scenario_sha(scenario))


def _read_set(identities: Identities, workspace: Path, folder: str) -> None:
    try:
        stored = read_scenario_set(workspace / folder)
    except (DomainError, OSError, ValueError):
        return
    families = {family.family_id: family for family in stored.spec.families}
    set_id = stored.manifest.content_id
    for scenario in stored.scenarios:
        sha = scenario_sha(scenario)
        identities.add_set_member(
            set_id,
            Entry(
                name=scenario.scenario_id,
                sha256=sha,
                key=scenario_key(scenario.scenario_id, sha),
                family=family_key(scenario, families.get(scenario.group_id)),
                set_id=set_id,
            ),
        )


def _read_hand_written(identities: Identities, workspace: Path, main: str) -> None:
    try:
        data = (workspace / main).read_bytes()[:MAX_SCENARIO_BYTES]
        scenario = Scenario.model_validate_json(data)
    except (OSError, ValueError):
        return
    sha = scenario_sha(scenario)
    identities.add(
        Entry(
            name=scenario.scenario_id,
            sha256=sha,
            key=scenario_key(scenario.scenario_id, sha),
            family=family_key(scenario, None),
            set_id=None,
        )
    )


def _read_split(identities: Identities, workspace: Path, folder: str) -> None:
    try:
        stored = read_split(workspace / folder)
    except (DomainError, OSError, ValueError):
        return
    identities.split_set[stored.split.split_id] = stored.manifest.scenario_set_content_id


def build(workspace: Path, sources: "Sources | None" = None) -> Identities:
    """Lee los conjuntos, los escenarios a mano y las particiones de ``workspace``."""
    from semaforo.bd.carga.fuentes import discover  # noqa: PLC0415  (fuentes importa a caso)

    found = sources if sources is not None else discover(workspace)
    identities = Identities(workspace=workspace)
    for source in found.of("scenario_set"):
        _read_set(identities, workspace, source.folder)
    for source in found.of("scenario"):
        _read_hand_written(identities, workspace, source.main)
    for source in found.of("split"):
        _read_split(identities, workspace, source.folder)
    return identities


_ACTIVE: list[Identities] = []


@contextmanager
def activate(workspace: Path, sources: "Sources | None" = None) -> Generator[Identities]:
    """Deja disponibles los escenarios de ``workspace`` mientras dura una carga."""
    identities = build(workspace, sources)
    _ACTIVE.append(identities)
    try:
        yield identities
    finally:
        _ACTIVE.pop()


def current(workspace: Path) -> Identities:
    """Los escenarios de la carga en curso; sin carga en curso (una prueba), los lee de nuevo."""
    if _ACTIVE and _ACTIVE[-1].workspace == workspace:
        return _ACTIVE[-1]
    return build(workspace)


def active() -> Identities | None:
    """Los escenarios de la carga en curso, o ``None`` si no hay ninguna."""
    return _ACTIVE[-1] if _ACTIVE else None
