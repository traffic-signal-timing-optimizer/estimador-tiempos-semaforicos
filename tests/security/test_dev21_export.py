"""La exportación autorizada y la reproducción (DEV21 F2; D3 y D4 de F0; QA09 y QA29), sin SUMO.

- Lista permitida: nunca ``originales/``, ningún video (por su extensión, esté donde esté) ni las
  salidas completas de una corrida; nada fuera de ``casos``, ``derivados`` y ``ejecuciones``.
- El destino no se sobrescribe ni puede estar dentro de ``datos``.
- Un paquete alterado (un byte, un archivo de más o de menos, un video agregado con las huellas
  rehechas) no se verifica.
- Exportar una corrida lleva su manifiesto, sus entradas, sus métricas y el caso, y dice qué quedó
  fuera; una corrida alterada no se exporta.
- Reproducir: solo una corrida que terminó bien; la corrida nueva se compara con la original.
"""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from semaforo.app import export_commands
from semaforo.app.export_commands import export_object, reproduce_run
from semaforo.cli.main import main
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.trazabilidad.export import (
    EXPORT_MANIFEST,
    ExportObject,
    check_exportable,
    export_files,
    read_export,
)
from semaforo.trazabilidad.hashing import sha256_file
from semaforo.trazabilidad.manifest import Error as RunError
from semaforo.trazabilidad.manifest import TerminalStatus
from semaforo.trazabilidad.store import RunSpec, RunWriter

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 21, 12, 0, 0, tzinfo=UTC)
CASE_ID = "SYNTHETIC_DEMO"
OBJECT = [ExportObject(kind="run", id="r")]


def clock() -> datetime:
    return NOW


@pytest.mark.parametrize(
    "path",
    [
        "originales/video.json",
        "originales/aforos.csv",
        "derivados/x/grabacion.mp4",
        "casos/c/CLIP.MOV",
        "derivados/a/b.mkv",
        "ejecuciones/r/outputs/fcd.xml.gz",
        "ejecuciones/r/outputs/tripinfo.xml",
        "ejecuciones/r/otra.txt",
        "ejecuciones/manifest.json",
        "reportes/panel/x/index.html",
        "evidencia/x.log",
        "../fuera.json",
        "/absoluta.json",
        "C:/absoluta.json",
    ],
)
def test_what_is_not_allowed_is_never_exported(path: str) -> None:
    with pytest.raises(DomainError) as caught:
        check_exportable(path)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED


@pytest.mark.parametrize(
    "path",
    [
        "casos/c/case.json",
        "escenarios/c/rutas.json",
        "derivados/metricas/c/r/metricas.json",
        "ejecuciones/r/manifest.json",
        "ejecuciones/r/inputs/red.net.xml.gz",
    ],
)
def test_what_is_allowed_is_exported(path: str) -> None:
    assert check_exportable(path) == path


def workspace_with(tmp_path: Path, files: dict[str, str]) -> Path:
    workspace = tmp_path / "datos"
    for relative, text in files.items():
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return workspace


def test_a_package_has_each_file_with_its_hash_and_verifies(tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"casos/c/case.json": "{}", "derivados/x/a.json": "1"})
    destination = tmp_path / "paquete"
    manifest = export_files(
        workspace,
        ["casos/c/case.json", "derivados/x/a.json"],
        destination,
        objects=OBJECT,
        left_out=["algo"],
        clock=clock,
    )
    assert manifest.files["derivados/x/a.json"] == sha256_file(workspace / "derivados/x/a.json")
    assert read_export(destination) == manifest
    assert manifest.left_out == ["algo"]


def test_the_destination_is_never_overwritten_nor_inside_the_workspace(tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"casos/c/case.json": "{}"})
    existing = tmp_path / "existe"
    existing.mkdir()
    (existing / "mio.txt").write_text("no se toca", encoding="utf-8")
    with pytest.raises(DomainError) as caught:
        export_files(workspace, ["casos/c/case.json"], existing, objects=OBJECT, clock=clock)
    assert caught.value.code == ErrorCode.RUN_EXISTS
    assert sorted(p.name for p in existing.iterdir()) == ["mio.txt"]
    with pytest.raises(DomainError) as caught:
        export_files(
            workspace, ["casos/c/case.json"], workspace / "reportes/x", objects=OBJECT, clock=clock
        )
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED
    assert not (workspace / "reportes").exists()


def test_a_missing_file_stops_the_export_and_leaves_nothing(tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"casos/c/case.json": "{}"})
    destination = tmp_path / "paquete"
    with pytest.raises(DomainError) as caught:
        export_files(
            workspace, ["casos/c/case.json", "casos/c/falta.json"], destination, objects=OBJECT
        )
    assert caught.value.code == ErrorCode.INPUT_SCHEMA
    assert not destination.exists()


def test_a_video_is_refused_even_if_asked_for(tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"derivados/x/clip.mp4": "video"})
    destination = tmp_path / "paquete"
    with pytest.raises(DomainError) as caught:
        export_files(workspace, ["derivados/x/clip.mp4"], destination, objects=OBJECT)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED
    assert not destination.exists()


def published(tmp_path: Path) -> Path:
    workspace = workspace_with(tmp_path, {"casos/c/case.json": "{}", "derivados/x/a.json": "1"})
    destination = tmp_path / "paquete"
    export_files(
        workspace, ["casos/c/case.json", "derivados/x/a.json"], destination, objects=OBJECT
    )
    return destination


def _writable(path: Path) -> Path:
    path.chmod(0o644)
    return path


def test_an_altered_package_does_not_verify(tmp_path: Path) -> None:
    destination = published(tmp_path)
    target = _writable(destination / "derivados/x/a.json")
    target.write_text("2", encoding="utf-8")
    with pytest.raises(DomainError) as caught:
        read_export(destination)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_an_extra_or_missing_file_does_not_verify(tmp_path: Path) -> None:
    destination = published(tmp_path)
    (destination / "derivados/x/extra.json").write_text("{}", encoding="utf-8")
    with pytest.raises(DomainError) as caught:
        read_export(destination)
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    _writable(destination / "derivados/x/extra.json").unlink()
    _writable(destination / "casos/c/case.json").unlink()
    with pytest.raises(DomainError) as caught:
        read_export(destination)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_a_video_added_with_its_hash_rewritten_does_not_verify(tmp_path: Path) -> None:
    destination = published(tmp_path)
    video = destination / "derivados/x/clip.mp4"
    video.write_bytes(b"video")
    manifest_path = _writable(destination / EXPORT_MANIFEST)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["derivados/x/clip.mp4"] = sha256_file(video)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(DomainError) as caught:
        read_export(destination)
    assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED


# --- exportar y reproducir una corrida ---------------------------------------------------------


def published_run(tmp_path: Path, status: TerminalStatus = "succeeded") -> tuple[Path, str]:
    workspace = tmp_path / "datos"
    case_dir = workspace / "casos" / CASE_ID
    case_dir.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/case.json", case_dir / "case.json")
    source = tmp_path / "red.net.xml"
    source.write_text("<net/>", encoding="utf-8")
    spec = RunSpec(kind="simulation", case_id=CASE_ID, case_version="1.0.0", seed=1)
    with RunWriter(workspace / "ejecuciones", spec, clock=clock) as writer:
        writer.add_input(source, "red.net.xml")
        writer.output_path("fcd.xml").write_text("<fcd/>", encoding="utf-8")
        error = (
            None if status == "succeeded" else RunError(code="SIM_FAILED", field=None, message="x")
        )
        manifest = writer.publish(
            status=status,
            command=["sumo"],
            environment={},
            exit_code=0 if error is None else 1,
            error=error,
        )
    return workspace, manifest.run_id


def test_a_run_is_exported_with_its_summary_and_says_what_was_left_out(tmp_path: Path) -> None:
    workspace, run_id = published_run(tmp_path)
    destination = tmp_path / "paquete"
    manifest = export_object(workspace, "run", run_id, destination, clock=clock, environment={})
    assert sorted(manifest.files) == [
        f"casos/{CASE_ID}/case.json",
        f"ejecuciones/{run_id}/inputs/red.net.xml",
        f"ejecuciones/{run_id}/manifest.json",
    ]
    assert not any("outputs" in name for name in manifest.files)
    assert any("salidas completas de SUMO quedan fuera" in note for note in manifest.left_out)
    assert any("no tiene métricas publicadas" in note for note in manifest.left_out)
    assert read_export(destination) == manifest


def test_an_altered_run_is_not_exported(tmp_path: Path) -> None:
    workspace, run_id = published_run(tmp_path)
    target = _writable(workspace / "ejecuciones" / run_id / "inputs/red.net.xml")
    target.write_text("<net>cambio</net>", encoding="utf-8")
    destination = tmp_path / "paquete"
    with pytest.raises(DomainError) as caught:
        export_object(workspace, "run", run_id, destination, environment={})
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    assert not destination.exists()


def test_a_folder_outside_its_family_is_not_exported(tmp_path: Path) -> None:
    workspace, _ = published_run(tmp_path)
    for kind in ("query", "model", "comparison"):
        with pytest.raises(DomainError) as caught:
            export_object(
                workspace, kind, str(workspace / "casos"), tmp_path / kind, environment={}
            )
        assert caught.value.code == ErrorCode.PATH_NOT_ALLOWED


def test_only_a_run_that_succeeded_is_reproduced(tmp_path: Path) -> None:
    workspace, run_id = published_run(tmp_path, status="failed")
    with pytest.raises(DomainError) as caught:
        reproduce_run(workspace, run_id)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_reproduce_reruns_the_inputs_of_the_run_and_compares_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, run_id = published_run(tmp_path)
    calls: list[Path] = []

    class Report:
        status = "succeeded"
        run_id = "nueva"

    def fake_run(inputs: Path, space: Path, *, sumo: Path | None = None) -> Report:
        calls.append(inputs)
        return Report()

    def fake_replicate(space: Path, a: str, b: str, *, tolerance: object) -> tuple[str, Path]:
        return f"{a}|{b}", space / "replica"

    monkeypatch.setattr(export_commands, "run_prepared", fake_run)
    monkeypatch.setattr(export_commands, "replicate", fake_replicate)
    result = reproduce_run(workspace, run_id)
    assert calls == [workspace / "ejecuciones" / run_id / "inputs"]
    assert result.report == f"{run_id}|nueva"


def test_cli_export_and_verify(tmp_path: Path) -> None:
    workspace, run_id = published_run(tmp_path)
    destination = tmp_path / "paquete"
    args = ["--workspace", str(workspace)]
    assert (
        main(["export", "run", "--run-id", run_id, "--destination", str(destination), *args]) == 0
    )
    assert main(["export", "verify", "--package", str(destination), *args]) == 0
    again = ["export", "run", "--run-id", run_id, "--destination", str(destination), *args]
    assert main(again) == 5  # el destino ya existe: no se sobrescribe


def test_unverifiable_metrics_stop_the_export(tmp_path: Path) -> None:
    """E1 de DEV21 F5: unas métricas alteradas o inválidas no se sellan en un paquete nuevo."""
    workspace, run_id = published_run(tmp_path)
    metrics = workspace / "derivados/metricas" / CASE_ID / run_id
    metrics.mkdir(parents=True)
    (metrics / "metricas.json").write_text("{}", encoding="utf-8")
    (metrics / "manifiesto.json").write_text("{}", encoding="utf-8")
    destination = tmp_path / "paquete"
    with pytest.raises(DomainError):
        export_object(workspace, "run", run_id, destination, environment={})
    assert not destination.exists()


def test_an_altered_case_network_stops_the_export(tmp_path: Path) -> None:
    """E1 de DEV21 F5: la red debe tener la huella que declara el caso."""
    workspace, run_id = published_run(tmp_path)
    case_path = workspace / "casos" / CASE_ID / "case.json"
    data = json.loads(case_path.read_text(encoding="utf-8"))
    network = case_path.parent / "red.net.xml"
    network.write_text("<net/>", encoding="utf-8")
    data["network"] = {"artifact_id": "red", "path": "red.net.xml", "sha256": sha256_file(network)}
    case_path.write_text(json.dumps(data), encoding="utf-8")
    ok = export_object(workspace, "run", run_id, tmp_path / "sano", environment={})
    assert f"casos/{CASE_ID}/red.net.xml" in ok.files
    (case_path.parent / "otro.txt").write_text("no es del caso", encoding="utf-8")
    network.write_text("<net>cambio</net>", encoding="utf-8")
    destination = tmp_path / "paquete"
    with pytest.raises(DomainError) as caught:
        export_object(workspace, "run", run_id, destination, environment={})
    assert caught.value.code == ErrorCode.HASH_MISMATCH
    assert not destination.exists()


def test_the_routes_and_vehicle_types_of_the_case_go_with_it(tmp_path: Path) -> None:
    """D3: con las rutas y los tipos se pueden armar entradas para otros planes."""
    workspace, run_id = published_run(tmp_path)
    shared = workspace / "escenarios" / CASE_ID
    shared.mkdir(parents=True)
    (shared / "rutas.json").write_text("{}", encoding="utf-8")
    (shared / "tipos.json").write_text("{}", encoding="utf-8")
    (shared / "otro.json").write_text("{}", encoding="utf-8")
    manifest = export_object(workspace, "run", run_id, tmp_path / "paquete", environment={})
    assert f"escenarios/{CASE_ID}/rutas.json" in manifest.files
    assert f"escenarios/{CASE_ID}/tipos.json" in manifest.files
    assert f"escenarios/{CASE_ID}/otro.json" not in manifest.files
