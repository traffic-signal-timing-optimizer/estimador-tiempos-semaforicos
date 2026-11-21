"""Seguridad de la comparación de alternativas (DEV20 F5; QA18 y QA30), sin SUMO.

- S1: lo que el archivo del experimento lleva a la consola y a los mensajes (familia, protocolo y
  regla) no admite caracteres de control ni invisibles;
- S2: el informe se hace solo de una comparación publicada en ``derivados/comparaciones``, no de
  una carpeta cualquiera con las huellas en orden;
- I1: una comparación con las huellas rehechas cuyos archivos no cuadran entre sí no se lee: un
  manifiesto «final» con un resultado de desarrollo, una fila sin su plan, una corrida que falta en
  la traza o una diferencia sin sus filas;
- una cifra cambiada (una demora, un resumen o un veredicto) con las huellas rehechas no se lee:
  al leer, las filas, las diferencias y los resúmenes se recalculan desde las corridas.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from comparison_tools import NOW, publish_comparison
from semaforo.app.evaluate_report import report_comparison
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.evaluacion.comparison_store import (
    CONTENT_FILE,
    MANIFEST_FILE,
    TRACE_FILE,
    read_comparison,
)
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.experiment import read_experiment
from semaforo.trazabilidad.hashing import sha256_bytes

ROOT = Path(__file__).resolve().parents[2]
ESC = chr(27)
RTL_OVERRIDE = chr(0x202E)
Json = dict[str, Any]


def setting(**values: object) -> Callable[[Json], None]:
    """Un cambio que pone ``values`` en el objeto de arriba."""

    def change(data: Json) -> None:
        data.update(values)

    return change


def family(value: str) -> Callable[[Json], None]:
    """Un cambio que pone ``value`` como familia del primer escenario."""

    def change(data: Json) -> None:
        data["scenarios"][0]["family_id"] = value

    return change


# --- S1: el archivo del experimento --------------------------------------------------------------


def experiment_with(tmp_path: Path, change: Callable[[Json], None]) -> Path:
    data: Json = json.loads(
        (ROOT / "configs/experimentos/dev20-ensayo-f2.json").read_text(encoding="utf-8")
    )
    change(data)
    target = tmp_path / "experimento.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def test_the_real_experiment_files_are_still_valid() -> None:
    for name in ("dev20-ensayo-f2.json", "dev20-desarrollo-01.json"):
        read_experiment(ROOT / "configs/experimentos" / name)


@pytest.mark.parametrize(
    "change",
    [
        family(f"P1{ESC}[2J"),
        family(f"P1{RTL_OVERRIDE}580N"),
        family("x" * 65),
        setting(protocol_id=f"CASO{ESC}]0;titulo"),
        setting(selection_rule=f"selection-1.2.0{chr(7)}"),
    ],
    ids=["escape", "texto-invertido", "familia-larga", "protocolo", "regla"],
)
def test_text_shown_in_messages_has_no_control_characters(
    tmp_path: Path, change: Callable[[Json], None]
) -> None:
    with pytest.raises(EvaluacionError) as caught:
        read_experiment(experiment_with(tmp_path, change))
    assert caught.value.code == ErrorCode.INPUT_SCHEMA
    shown = f"{caught.value.message} {caught.value.field}"
    assert ESC not in shown
    assert RTL_OVERRIDE not in shown
    assert chr(7) not in shown


# --- S2: el informe, solo de lo publicado ---------------------------------------------------------


def test_the_report_is_only_of_a_published_comparison(tmp_path: Path) -> None:
    published = publish_comparison(tmp_path / "otro")  # huellas en orden, pero fuera de datos
    workspace = tmp_path / "datos"
    workspace.mkdir()
    with pytest.raises(EvaluacionError) as caught:
        report_comparison(workspace, published, NOW)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED
    assert not (workspace / "reportes").exists()


def test_a_path_that_climbs_out_of_the_comparisons_is_rejected(tmp_path: Path) -> None:
    published = publish_comparison(tmp_path)
    sneaky = tmp_path / "derivados/comparaciones/.." / "comparaciones/../.." / published.name
    with pytest.raises(EvaluacionError) as caught:
        report_comparison(tmp_path, sneaky, NOW)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED


# --- I1: archivos que no cuadran, con las huellas rehechas ----------------------------------------


def rewrite(folder: Path, name: str, change: Callable[[Json], None]) -> None:
    """Cambia ``name`` y rehace las huellas del manifiesto, como lo haría quien la falsifica."""
    manifest_path = folder / MANIFEST_FILE
    manifest: Json = json.loads(manifest_path.read_text(encoding="utf-8"))
    if name == MANIFEST_FILE:
        change(manifest)
    else:
        target = folder / name
        data: Json = json.loads(target.read_text(encoding="utf-8"))
        change(data)
        raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        target.chmod(0o644)
        target.write_bytes(raw)
        manifest["files"][name] = sha256_bytes(raw)
        if name == CONTENT_FILE:
            manifest["content_id"] = sha256_bytes(raw)
    manifest_path.chmod(0o644)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def drop_plan(data: Json) -> None:
    data["plans"] = [p for p in data["plans"] if p["alternative"] != "current_plan"]


def drop_traced_run(data: Json) -> None:
    data["runs"] = data["runs"][1:]


def drop_rows_keep_differences(data: Json) -> None:
    data["rows"] = [r for r in data["rows"] if r["alternative"] != "current_plan"]
    plans = [p for p in data["plans"] if p["alternative"] != "current_plan"]
    data["plans"] = plans


def lower_delay(data: Json) -> None:
    """Una demora 10 s menor en una corrida, sin tocar lo que se deriva de ella."""
    for run in data["runs"]:
        delay = run["measures"].get("delay", {}).get("total")
        if delay and delay.get("value") is not None:
            delay["value"] -= 10.0
            return


def better_summary(data: Json) -> None:
    data["summaries"][0]["mean_difference"] = -99.0


def other_verdict(data: Json) -> None:
    data["differences"][0]["verdict"] = "a_lower"
    data["differences"][0]["difference"] = -50.0


@pytest.mark.parametrize(
    ("name", "change"),
    [
        (MANIFEST_FILE, setting(kind="final")),
        (MANIFEST_FILE, setting(experiment_id="OTRO-01")),
        (MANIFEST_FILE, setting(case_version="9.9.9")),
        (MANIFEST_FILE, setting(evidence_origin="field")),
        (CONTENT_FILE, drop_plan),
        (TRACE_FILE, drop_traced_run),
        (CONTENT_FILE, drop_rows_keep_differences),
        (CONTENT_FILE, lower_delay),
        (CONTENT_FILE, better_summary),
        (CONTENT_FILE, other_verdict),
        (TRACE_FILE, setting(queries={})),
    ],
    ids=[
        "final-en-el-manifiesto",
        "otro-experimento",
        "otra-version-del-caso",
        "datos-de-campo",
        "fila-sin-plan",
        "corrida-sin-traza",
        "diferencia-sin-filas",
        "demora-cambiada",
        "resumen-cambiado",
        "veredicto-cambiado",
        "traza-sin-consultas",
    ],
)
def test_files_that_do_not_agree_are_not_read(
    tmp_path: Path, name: str, change: Callable[[Json], None]
) -> None:
    folder = publish_comparison(tmp_path)
    read_comparison(folder)  # sana, se lee
    rewrite(folder, name, change)
    with pytest.raises(DomainError) as caught:
        read_comparison(folder)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_a_coherent_copy_is_still_read(tmp_path: Path) -> None:
    """La comprobación no rechaza una comparación sana copiada a otra carpeta."""
    folder = publish_comparison(tmp_path)
    copy = folder.with_name("20261120T120001Z_copia")
    shutil.copytree(folder, copy)
    assert read_comparison(copy).content.experiment_id == "PRUEBA-01"
