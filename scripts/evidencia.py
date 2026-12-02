"""Genera el registro de ejecución de pruebas de la suite y del catálogo QA (DEV10; DEV29 F2).

Corre toda la suite con ``pytest``, lee el resultado y escribe:

- ``docs/evidencia/<fecha>_<commit>/``: ``informe.md`` y ``registro.json``, **sin rutas de la
  máquina** (se versiona: el repositorio es público);
- ``datos/reportes/evidencia/<fecha>_<commit>/``: el registro completo de pytest (``pytest.log`` y
  ``junit.xml``; no se versiona).

Con ``--sensibilidad`` corre antes el ensayo de ``scripts/sensibilidad.py`` (varios minutos) y lo
incluye. Se niega a correr con cambios sin guardar, salvo ``--allow-dirty``, para que el commit que
queda registrado sea el que se probó. Devuelve 1 si hay fallos críticos.

DEV29 F2:

- ``--cobertura`` corre pytest con ``coverage`` y resume la cobertura de ``src/semaforo`` en el
  registro (informa, no bloquea); el detalle (``coverage.json`` y la página ``cobertura/``) queda
  en la carpeta no versionada.
- ``--estricto`` devuelve 1 si la validación no está cumplida: alguna prueba falla o algún salto no
  está declarado. Es lo que usa ``scripts/check.ps1``.
- ``--sin-versionar`` no escribe en ``docs/evidencia/`` (para las revisiones de todos los días).

Uso:  .venv\\Scripts\\python.exe scripts\\evidencia.py [--sensibilidad] [--allow-dirty]
          [--cobertura] [--estricto] [--sin-versionar]
"""

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from evidence_lib import (  # noqa: E402
    CoverageSummary,
    classify,
    command_text,
    environment_facts,
    fixtures_digest,
    git_state,
    parse_junit,
    render_markdown,
    scrub,
)
from semaforo.simulacion.resources import available_memory_bytes  # noqa: E402
from semaforo.simulacion.runner import find_sumo, sumo_version  # noqa: E402


def sumo_text() -> str | None:
    try:
        return sumo_version(find_sumo())
    except Exception:
        return None


def run_sensitivity(out: Path) -> dict[str, int] | None:
    run = subprocess.run(  # noqa: S603
        [sys.executable, str(ROOT / "scripts" / "sensibilidad.py"), "--out", str(out)],
        cwd=ROOT,
        check=False,
    )
    if not out.is_file():
        print(f"El ensayo de sensibilidad no produjo resultado (código {run.returncode}).")
        return None
    results = json.loads(out.read_text(encoding="utf-8"))["results"]
    return {
        "ensayados": sum(1 for item in results if item["result"] != "skipped"),
        "detectados": sum(1 for item in results if item["result"] == "detected"),
        "sobrevivieron": sum(1 for item in results if item["result"] == "survived"),
    }


LOWEST = 10


def coverage_summary(private: Path, data_file: Path) -> CoverageSummary | None:
    """Resumen de cobertura, y su detalle en ``private`` (``coverage.json`` y ``cobertura/``)."""
    report = private / "coverage.json"
    common = ["--data-file", str(data_file)]
    for command in (
        ["json", *common, "-o", str(report)],
        ["html", *common, "-d", str(private / "cobertura")],
    ):
        subprocess.run(  # noqa: S603
            [sys.executable, "-m", "coverage", *command],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
    if not report.is_file():
        return None
    raw = json.loads(report.read_text(encoding="utf-8"))
    totals = raw["totals"]
    modules = sorted(
        (
            (Path(name).as_posix().removeprefix("src/"), float(item["summary"]["percent_covered"]))
            for name, item in raw["files"].items()
            if item["summary"]["num_statements"]
        ),
        key=lambda pair: (pair[1], pair[0]),
    )
    return CoverageSummary(
        percent=round(float(totals["percent_covered"]), 1),
        statements=int(totals["num_statements"]),
        covered=int(totals["covered_lines"]),
        lowest=[(name, round(percent, 1)) for name, percent in modules[:LOWEST]],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--sensibilidad", action="store_true", help="incluye el ensayo")
    parser.add_argument("--allow-dirty", action="store_true", help="permite cambios sin guardar")
    parser.add_argument("--cobertura", action="store_true", help="mide la cobertura")
    parser.add_argument(
        "--estricto", action="store_true", help="devuelve 1 si la validación no está cumplida"
    )
    parser.add_argument("--sin-versionar", action="store_true", help="no escribe en docs/evidencia")
    arguments = parser.parse_args()

    commit, dirty = git_state()
    if dirty and not arguments.allow_dirty:
        print("Hay cambios sin guardar: guarde (commit) antes de generar la evidencia.")
        return 2
    now = datetime.now(UTC)
    stamp = f"{now:%Y%m%dT%H%M%SZ}_{commit[:8]}"
    public = ROOT / "docs" / "evidencia" / stamp
    private = ROOT / "datos" / "reportes" / "evidencia" / stamp
    private.mkdir(parents=True)

    sensitivity = run_sensitivity(private / "sensibilidad.json") if arguments.sensibilidad else None

    junit = private / "junit.xml"
    data_file = private / ".coverage"
    runner = (
        ["-m", "coverage", "run", "--data-file", str(data_file), "-m"]
        if arguments.cobertura
        else ["-m"]
    )
    with (private / "pytest.log").open("w", encoding="utf-8") as log:
        run = subprocess.run(  # noqa: S603
            [
                sys.executable,
                *runner,
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                f"--junitxml={junit}",
                "-rs",
                "tests",
            ],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if not junit.is_file():
        print(
            f"pytest no produjo resultado (código {run.returncode}); vea {private / 'pytest.log'}"
        )
        return 2

    coverage = coverage_summary(private, data_file) if arguments.cobertura else None
    report = classify(
        parse_junit(junit),
        generated_at=now.isoformat(timespec="seconds"),
        command=command_text(coverage=arguments.cobertura),
        commit=commit,
        dirty=dirty,
        environment=environment_facts(sumo_text(), available_memory_bytes()),
        fixtures=fixtures_digest(),
        sensitivity=sensitivity,
        coverage=coverage,
    )
    targets = [private] if arguments.sin_versionar else [public, private]
    for target in targets:
        target.mkdir(parents=True, exist_ok=True)
        (target / "registro.json").write_text(
            scrub(report.model_dump_json(indent=2)) + "\n", encoding="utf-8", newline="\n"
        )
        (target / "informe.md").write_text(
            scrub(render_markdown(report)), encoding="utf-8", newline="\n"
        )
    totals = report.totals
    print(
        f"Pruebas: {totals.passed} pasan, {totals.failed} fallan, {totals.errors} con error, "
        f"{totals.skipped} se saltan ({len(report.undeclared_skips)} sin declarar)"
    )
    if coverage is not None:
        print(f"Cobertura de src/semaforo: {coverage.percent:.1f} % (informa, no bloquea)")
    print(f"Resultado de la puerta: {report.gate.result}")
    print(f"Validación: {report.validation}")
    if not arguments.sin_versionar:
        print(f"Resumen versionable: {public.relative_to(ROOT)}")
    print(f"Registro completo (no versionado): {private.relative_to(ROOT)}")
    if report.gate.critical_failures:
        return 1
    return 1 if arguments.estricto and report.validation != "cumplida" else 0


if __name__ == "__main__":
    sys.exit(main())
