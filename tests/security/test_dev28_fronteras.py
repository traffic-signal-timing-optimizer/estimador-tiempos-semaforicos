"""DEV28: las fronteras del programa, vigiladas en todo ``src/semaforo`` (QA10, QA20, QA29).

Cada módulo ya se protege por su cuenta (pruebas de seguridad de DEV06 a DEV21). Esta guardia mira
**todo** el código, también el que se agregue después, y falla si aparece algo de lo que la
documentación prohíbe:

- leer XML con la librería estándar (sin protección contra entidades): se usa ``defusedxml``;
  de ``xml.etree`` solo se admiten los tipos y las funciones para **escribir** XML;
- lanzar procesos a través de la consola (``shell=True``, ``os.system``, ``os.popen``);
- cargar objetos que ejecutan código al leerse (``pickle``, ``marshal``, ``shelve``, ``dill``,
  ``joblib``, ``yaml.load``) o ejecutar texto (``eval``, ``exec``);
- abrir conexiones de red (el programa es local; PostgreSQL va por ``psycopg`` en la laptop);
- descomprimir archivos con ``tarfile`` o ``zipfile`` (rutas que escapan de la carpeta).
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "semaforo"

FORBIDDEN_MODULES = {
    "pickle": "carga objetos que ejecutan código",
    "_pickle": "carga objetos que ejecutan código",
    "cPickle": "carga objetos que ejecutan código",
    "marshal": "carga código",
    "shelve": "usa pickle",
    "dill": "carga objetos que ejecutan código",
    "joblib": "usa pickle",
    "yaml": "yaml.load ejecuta etiquetas",
    "xml.dom": "XML sin protección",
    "xml.dom.minidom": "XML sin protección",
    "xml.sax": "XML sin protección",
    "xml.parsers.expat": "XML sin protección",
    "lxml": "XML sin protección por omisión",
    "socket": "red",
    "http": "red",
    "http.client": "red",
    "urllib": "red",
    "urllib.request": "red",
    "requests": "red",
    "httpx": "red",
    "ftplib": "red",
    "smtplib": "red",
    "tarfile": "descompresión que puede escapar de la carpeta",
    "zipfile": "descompresión que puede escapar de la carpeta",
}
# De la librería estándar de XML solo se admite construir y escribir; leer va por defusedxml.
ETREE_ALLOWED = {"Element", "SubElement", "ElementTree", "ParseError", "indent", "tostring"}
ETREE = {"xml.etree.ElementTree", "xml.etree.cElementTree"}
FORBIDDEN_CALLS = {
    "eval": "ejecuta texto como código",
    "exec": "ejecuta texto como código",
    "os.system": "pasa por la consola",
    "os.popen": "pasa por la consola",
    "subprocess.getoutput": "pasa por la consola",
    "subprocess.getstatusoutput": "pasa por la consola",
}


def _sources() -> list[Path]:
    return sorted(path for path in SRC.rglob("*.py") if "__pycache__" not in path.parts)


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value)}.{node.attr}"
    return ""


ROOTS = {"pickle", "socket", "requests", "httpx", "lxml", "yaml"}


def _imports(node: ast.Import) -> Iterator[tuple[int, str]]:
    for alias in node.names:
        if alias.name in FORBIDDEN_MODULES:
            yield node.lineno, f"import {alias.name}: {FORBIDDEN_MODULES[alias.name]}"
        if alias.name in ETREE:
            yield node.lineno, f"import {alias.name}: leer XML va por defusedxml"


def _imports_from(node: ast.ImportFrom) -> Iterator[tuple[int, str]]:
    module = node.module or ""
    if module in FORBIDDEN_MODULES or module.split(".")[0] in ROOTS:
        yield node.lineno, f"from {module}: {FORBIDDEN_MODULES.get(module, 'prohibido')}"
    if module in ETREE:
        for alias in node.names:
            if alias.name not in ETREE_ALLOWED:
                yield node.lineno, f"from {module} import {alias.name}: leer XML va por defusedxml"
    if module in {"xml", "xml.etree"}:
        for alias in node.names:
            if alias.name in {"etree", "ElementTree", "cElementTree", "dom", "sax"}:
                yield node.lineno, f"from {module} import {alias.name}: leer XML va por defusedxml"


def _calls(node: ast.Call) -> Iterator[tuple[int, str]]:
    called = _name(node.func)
    if called in FORBIDDEN_CALLS:
        yield node.lineno, f"{called}(): {FORBIDDEN_CALLS[called]}"
    for keyword in node.keywords:
        if keyword.arg != "shell":
            continue
        if not isinstance(keyword.value, ast.Constant):
            yield node.lineno, "shell=<expresión>: podría pasar por la consola"
        elif keyword.value.value is not False:
            yield node.lineno, "shell=True: pasa por la consola"


def findings(tree: ast.AST) -> Iterator[tuple[int, str]]:
    """Cada uso prohibido del árbol: (línea, motivo)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from _imports(node)
        elif isinstance(node, ast.ImportFrom):
            yield from _imports_from(node)
        elif isinstance(node, ast.Call):
            yield from _calls(node)


def test_the_guard_looks_at_the_whole_package() -> None:
    assert len(_sources()) > 100


@pytest.mark.parametrize("path", _sources(), ids=lambda path: path.relative_to(SRC).as_posix())
def test_no_module_crosses_a_forbidden_boundary(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assert list(findings(tree)) == []


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("import pickle", "import pickle"),
        ("from pickle import loads", "from pickle"),
        ("import yaml", "import yaml"),
        ("from xml.etree.ElementTree import parse", "import parse"),
        ("from xml.etree.ElementTree import fromstring", "import fromstring"),
        ("import xml.etree.ElementTree as ET", "import xml.etree.ElementTree"),
        ("from xml.dom import minidom", "from xml.dom"),
        ("from xml.etree import ElementTree", "import ElementTree"),
        ("import urllib.request", "import urllib.request"),
        ("import socket", "import socket"),
        ("import zipfile", "import zipfile"),
        ("eval('1')", "eval()"),
        ("os.system('dir')", "os.system()"),
        ("subprocess.run('dir', shell=True)", "shell=True"),
        ("subprocess.run('dir', shell=flag)", "shell=<expresión>"),
    ],
)
def test_the_guard_catches_each_forbidden_use(code: str, expected: str) -> None:
    found = [reason for _, reason in findings(ast.parse(code))]
    assert len(found) == 1
    assert expected in found[0]


@pytest.mark.parametrize(
    "code",
    [
        "from xml.etree.ElementTree import Element, SubElement, indent, tostring",
        "from defusedxml.ElementTree import parse",
        "subprocess.run(['sumo', '-c', 'a.sumocfg'], shell=False)",
        "subprocess.run(['sumo'])",
        "import json",
    ],
)
def test_the_guard_lets_the_safe_uses_through(code: str) -> None:
    assert list(findings(ast.parse(code))) == []
