"""Corridas que usan dos búsquedas publicadas (sin base de datos).

La búsqueda que reclasifica un piloto con otra regla de selección reutiliza las corridas ya
simuladas. Es válido mientras ambas digan lo mismo de cada corrida; si no, la corrida es ambigua.
"""

from semaforo.bd.carga.corridas import SearchRun
from semaforo.bd.carga.referencias import conflicting_runs


def run(
    search: str = "search-a",
    *,
    stage: str = "search",
    protocol: str = "P",
    seed: int = 1001,
    plan: float = 80.0,
) -> SearchRun:
    return SearchRun(search, stage, protocol, seed, {"t1": plan})


def test_a_run_described_the_same_by_two_searches_is_shared() -> None:
    assert conflicting_runs({"r": run("search-b")}, {"r": run("search-a")}) == []


def test_runs_that_only_one_search_uses_are_not_conflicts() -> None:
    assert conflicting_runs({"r2": run()}, {"r1": run()}) == []


def test_a_run_with_another_stage_seed_protocol_or_plan_is_a_conflict() -> None:
    known = {"r": run()}
    assert conflicting_runs({"r": run(stage="finalists")}, known) == ["r"]
    assert conflicting_runs({"r": run(seed=1002)}, known) == ["r"]
    assert conflicting_runs({"r": run(protocol="Q")}, known) == ["r"]
    assert conflicting_runs({"r": run(plan=90.0)}, known) == ["r"]


def test_the_conflicts_are_listed_in_order() -> None:
    known = {"b": run(), "a": run(), "c": run()}
    found = {"b": run(seed=1), "a": run(seed=2), "c": run()}
    assert conflicting_runs(found, known) == ["a", "b"]
