"""La clave de un escenario en la base: dos conjuntos pueden repetir un nombre (DEV24/25, D12).

- Dos conjuntos con los mismos nombres y otra demanda dan filas distintas, no un choque de claves.
- El mismo escenario publicado dos veces es una sola fila.
- Un nombre que está en dos versiones no se adivina: se pide la huella, la partición o el archivo.
"""

from pathlib import Path

import pytest
from tests.scenario_tools import publish_set, the_case

from semaforo.bd.carga import identidad
from semaforo.bd.carga.caso import scenario_set_unit
from semaforo.bd.carga.modelo import CargaError
from semaforo.datos.scenario_set import read_scenario_set

SEPARATOR = "@"


def _rows(workspace: Path, folder: Path, table: str) -> list[dict[str, object]]:
    relative = folder.relative_to(workspace).as_posix()
    unit = scenario_set_unit(
        workspace, relative, read_scenario_set(folder), the_case(), None, preliminary=True
    )
    return [dict(row) for row in unit.rows[table]]


def _names(rows: list[dict[str, object]]) -> set[str]:
    return {str(row["escenario_id"]).split(SEPARATOR)[0] for row in rows}


@pytest.fixture
def two_sets(tmp_path: Path) -> tuple[Path, Path, Path]:
    workspace = tmp_path / "datos"
    first = publish_set(workspace, families=2, seed=7).folder
    second = publish_set(workspace, families=2, seed=8).folder
    return workspace, first, second


def test_a_key_is_the_name_and_the_start_of_the_fingerprint() -> None:
    assert identidad.scenario_key("P1-N055-V01-S01", "ab" * 32) == "P1-N055-V01-S01@abababababab"


def test_two_sets_with_the_same_names_give_different_rows(
    two_sets: tuple[Path, Path, Path],
) -> None:
    workspace, first, second = two_sets
    one = _rows(workspace, first, "experimento.escenarios")
    two = _rows(workspace, second, "experimento.escenarios")
    assert _names(one) == _names(two)  # los mismos nombres
    assert {r["escenario_id"] for r in one}.isdisjoint({r["escenario_id"] for r in two})
    assert all(SEPARATOR in str(r["escenario_id"]) for r in one + two)


def test_the_family_and_the_demand_follow_the_scenario_key(
    two_sets: tuple[Path, Path, Path],
) -> None:
    workspace, first, _ = two_sets
    scenarios = _rows(workspace, first, "experimento.escenarios")
    families = {str(r["familia_id"]) for r in _rows(workspace, first, "experimento.familias")}
    demand = {str(r["escenario_id"]) for r in _rows(workspace, first, "experimento.demanda")}
    assert {str(r["familia_id"]) for r in scenarios} <= families
    assert demand == {str(r["escenario_id"]) for r in scenarios}


def test_the_same_set_gives_the_same_keys_every_time(two_sets: tuple[Path, Path, Path]) -> None:
    workspace, first, _ = two_sets
    again = [r["escenario_id"] for r in _rows(workspace, first, "experimento.escenarios")]
    assert again == [r["escenario_id"] for r in _rows(workspace, first, "experimento.escenarios")]


def test_a_name_in_two_versions_is_not_guessed(two_sets: tuple[Path, Path, Path]) -> None:
    workspace, _first, _second = two_sets
    known = identidad.build(workspace)
    name = next(iter(known.by_name))
    assert len(known.by_name[name]) == 2
    with pytest.raises(CargaError, match="versiones distintas"):
        known.lookup(name)
    sets = {entry.set_id for entry in known.by_name[name]}
    assert len(sets) == 2
    for set_id in sets:
        assert known.by_set[str(set_id)][name].set_id == set_id


def test_a_name_that_is_only_in_one_set_is_found_by_name(tmp_path: Path) -> None:
    workspace = tmp_path / "datos"
    publish_set(workspace, families=2, seed=7)
    known = identidad.build(workspace)
    name = next(iter(known.by_name))
    assert known.lookup(name) is not None
    assert known.lookup("NO-EXISTE") is None


def test_an_unknown_fingerprint_is_refused(two_sets: tuple[Path, Path, Path]) -> None:
    workspace, _, _ = two_sets
    known = identidad.build(workspace)
    name = next(iter(known.by_name))
    with pytest.raises(CargaError, match="falta el escenario"):
        known.with_sha(name, "0" * 64)
