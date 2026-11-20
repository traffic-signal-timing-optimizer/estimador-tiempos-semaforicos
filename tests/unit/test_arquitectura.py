"""Prueba de aceptación de ADR01 (monolito modular): reglas de dependencia entre módulos.

Dirección permitida: interfaz (cli) → servicios de aplicación (app) → reglas de dominio.
Ningún módulo de negocio importa la capa de interfaz ni de aplicación, y la consulta
(estimacion) no depende de simulación, búsqueda ni evaluación. La base de datos (bd, DEV31)
depende del proyecto y nunca al revés: ningún módulo de cálculo la importa (F0, sección 4.2).
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "semaforo"
MODULES = {
    "app",
    "cli",
    "dominio",
    "datos",
    "caso",
    "simulacion",
    "referencias",
    "aprendizaje",
    "estimacion",
    "evaluacion",
    "trazabilidad",
    "bd",
}

# módulo de origen -> módulos que no puede importar
FORBIDDEN: dict[str, frozenset[str]] = {
    "dominio": frozenset(MODULES - {"dominio"}),
    "estimacion": frozenset({"simulacion", "referencias", "evaluacion", "app", "cli", "bd"}),
    "cli": frozenset(MODULES - {"cli", "app"}),
    "datos": frozenset({"app", "cli", "bd"}),
    "caso": frozenset({"app", "cli", "bd"}),
    "simulacion": frozenset({"app", "cli", "bd"}),
    "referencias": frozenset({"app", "cli", "bd"}),
    "aprendizaje": frozenset({"app", "cli", "bd"}),
    "evaluacion": frozenset({"app", "cli", "bd"}),
    "trazabilidad": frozenset({"app", "cli", "bd"}),
    "bd": frozenset({"app", "cli"}),
}


def _targets(node: ast.AST) -> set[str]:
    """Módulos semaforo.* que referencia un nodo de import."""
    found: set[str] = set()
    if isinstance(node, ast.Import):
        for alias in node.names:
            parts = alias.name.split(".")
            if parts[0] == "semaforo" and len(parts) > 1:
                found.add(parts[1])
    elif isinstance(node, ast.ImportFrom):
        if node.level == 0 and node.module and node.module.split(".")[0] == "semaforo":
            parts = node.module.split(".")
            if len(parts) > 1:
                found.add(parts[1])
        elif node.level >= 2:
            # Desde semaforo.<paquete>.<archivo>, ".." apunta a semaforo.
            if node.module:
                found.add(node.module.split(".")[0])
            else:
                found.update(alias.name for alias in node.names)
    return found


def dependencies(path: Path, owner: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    targets: set[str] = set()
    for node in ast.walk(tree):
        targets |= _targets(node)
    targets.discard(owner)
    return targets & MODULES


def violations(source: Path) -> list[str]:
    result: list[str] = []
    for owner, forbidden in FORBIDDEN.items():
        package = source / owner
        if not package.is_dir():
            continue
        for file in sorted(package.rglob("*.py")):
            bad = dependencies(file, owner) & forbidden
            relative = file.relative_to(source).as_posix()
            result.extend(f"{relative} -> {mod}" for mod in sorted(bad))
    return result


def test_module_dependencies_follow_adr01() -> None:
    assert not violations(SOURCE), "\n".join(violations(SOURCE))


def test_detector_flags_forbidden_import(tmp_path: Path) -> None:
    (tmp_path / "estimacion").mkdir()
    (tmp_path / "estimacion" / "servicio.py").write_text(
        "from semaforo.simulacion import runner\n", encoding="utf-8"
    )
    assert violations(tmp_path) == ["estimacion/servicio.py -> simulacion"]


def test_detector_flags_relative_import_into_cli(tmp_path: Path) -> None:
    (tmp_path / "dominio").mkdir()
    (tmp_path / "dominio" / "reglas.py").write_text("from .. import cli\n", encoding="utf-8")
    assert violations(tmp_path) == ["dominio/reglas.py -> cli"]


def test_detector_flags_a_calculation_module_that_imports_the_database(tmp_path: Path) -> None:
    (tmp_path / "evaluacion").mkdir()
    (tmp_path / "evaluacion" / "metricas.py").write_text(
        "from semaforo.bd import conexion\n", encoding="utf-8"
    )
    assert violations(tmp_path) == ["evaluacion/metricas.py -> bd"]


# --- importaciones indirectas de la consulta (I2 de DEV17; DEV18 F1) ------------------------------

# Lo que la consulta abre además de su propio paquete: el paquete del modelo, el caso, su orden de
# ajuste y las reglas. Ninguno puede llevar, ni de forma indirecta, a la simulación, la búsqueda o
# la evaluación (QA21: la consulta funciona sin SUMO).
QUERY_SEEDS = (
    "semaforo.aprendizaje.bundle",
    "semaforo.caso.case_validation",
    "semaforo.caso.adjust_order_file",
    "semaforo.dominio.feasibility",
)
QUERY_FORBIDDEN = frozenset({"simulacion", "referencias", "evaluacion", "app", "cli", "bd"})


def _module_file(source: Path, name: str) -> Path | None:
    """El archivo de ``semaforo.<...>`` dentro de ``source`` (la carpeta ``semaforo``)."""
    relative = Path(*name.split(".")[1:])
    for candidate in (source / relative.with_suffix(".py"), source / relative / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _imported(source: Path, path: Path) -> set[str]:
    """Los módulos ``semaforo.*`` que importa ``path``, también los nombres que son submódulos."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names if a.name.split(".")[0] == "semaforo")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] != "semaforo":
                continue
            found.add(node.module)
            for alias in node.names:
                if _module_file(source, f"{node.module}.{alias.name}") is not None:
                    found.add(f"{node.module}.{alias.name}")
    with_parents: set[str] = set()
    for name in found:
        parts = name.split(".")
        with_parents.update(".".join(parts[:end]) for end in range(2, len(parts) + 1))
    return with_parents


def reachable(source: Path, seeds: list[str]) -> dict[str, str]:
    """Cada módulo alcanzable desde ``seeds``, con el módulo que lo importó primero."""
    parent: dict[str, str] = {seed: "" for seed in seeds}
    pending = list(seeds)
    while pending:
        name = pending.pop()
        path = _module_file(source, name)
        if path is None:
            continue
        for target in sorted(_imported(source, path)):
            if target not in parent:
                parent[target] = name
                pending.append(target)
    return parent


def query_violations(source: Path, extra: tuple[str, ...] = QUERY_SEEDS) -> list[str]:
    """Las cadenas de importación que llevan de la consulta a un módulo prohibido."""
    seeds = [
        "semaforo." + file.relative_to(source).with_suffix("").as_posix().replace("/", ".")
        for file in sorted((source / "estimacion").rglob("*.py"))
    ]
    parent = reachable(source, [*seeds, *extra])
    first: dict[str, str] = {}  # paquete prohibido -> el primer módulo suyo alcanzado
    for name in sorted(parent):
        package = name.split(".")[1]
        if package in QUERY_FORBIDDEN:
            first.setdefault(package, name)
    result: list[str] = []
    for name in first.values():
        chain = [name]
        while parent[chain[-1]]:
            chain.append(parent[chain[-1]])
        result.append(" <- ".join(chain))
    return result


def test_the_query_does_not_reach_simulation_search_or_evaluation() -> None:
    found = query_violations(SOURCE)
    assert not found, "\n".join(found)


def test_the_indirect_detector_follows_a_chain(tmp_path: Path) -> None:
    for folder in ("estimacion", "aprendizaje", "simulacion"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "estimacion" / "servicio.py").write_text(
        "from semaforo.aprendizaje.paquete import abrir\n", encoding="utf-8"
    )
    (tmp_path / "aprendizaje" / "paquete.py").write_text(
        "from semaforo.simulacion import runner\n", encoding="utf-8"
    )
    (tmp_path / "simulacion" / "runner.py").write_text("", encoding="utf-8")
    assert query_violations(tmp_path, ()) == [
        "semaforo.simulacion <- semaforo.aprendizaje.paquete <- semaforo.estimacion.servicio"
    ]


def test_detector_allows_own_package_and_app_to_dominio(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "servicio.py").write_text(
        "from semaforo.dominio import reglas\nfrom semaforo.estimacion import servicio\n",
        encoding="utf-8",
    )
    assert violations(tmp_path) == []
