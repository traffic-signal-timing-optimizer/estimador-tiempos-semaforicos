"""DEV22 F1: inventario de videos (D1 y D2 de F0).

Los «videos» de estas pruebas son archivos de bytes al azar: la herramienta solo calcula su huella
y nunca los decodifica. Se comprueba que no se copian, que su carpeta no se publica, que las notas
libres no salen y que la carpeta de videos debe estar fuera del proyecto.
"""

import csv
import hashlib
import io
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.dev22_tools import copy_case

from semaforo.app.video_commands import inventory_videos
from semaforo.cli.main import main
from semaforo.datos.importer import CountImportError
from semaforo.dominio.errors import DomainError, ErrorCode

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
HEADER = [
    "video_id",
    "archivo (solo el nombre)",
    "fecha (AAAA-MM-DD)",
    "hora_inicio (hh:mm:ss)",
    "hora_fin (hh:mm:ss)",
    "duración (min)",
    "medio (dron, cámara fija…)",
    "ubicación o altura",
    "Javier Prado de este a oeste",
    "Javier Prado de oeste a este",
    "Los Frutales de norte a sur",
    "Los Frutales de sur a norte",
    "entradas menores",
    "semáforo visible",
    "calidad de imagen",
    "software de conteo",
    "notas",
]
PRIVATE_NOTE = "nota privada: placa ABC-123"
CRLF = chr(13) + chr(10)  # el fin de línea que escribe Excel


def _row(  # noqa: PLR0913, PLR0917  (una fila de la planilla y sus dos valores variables)
    video: str, name: str, start: str, end: str, seen: str = "sí", signal: str = "sí"
) -> list[str]:
    return [
        video,
        name,
        "2026-11-05",
        start,
        end,
        "15.0",
        "dron",
        "100 m",
        seen,
        "sí",
        "parcial",
        "no",
        "no",
        signal,
        "buena",
        "programa",
        PRIVATE_NOTE,
    ]


def _inventory(path: Path, rows: list[list[str]], delimiter: str = ";") -> Path:
    """La planilla como la guarda Excel en español: punto y coma, BOM, CRLF y filas vacías."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator=CRLF)
    writer.writerows([HEADER, *rows, [""] * len(HEADER), [""] * len(HEADER)])
    path.write_text(buffer.getvalue(), encoding="utf-8-sig", newline="")
    return path


def _video(folder: Path, name: str, size: int = 4096) -> bytes:
    folder.mkdir(parents=True, exist_ok=True)
    data = os.urandom(size)
    (folder / name).write_bytes(data)
    return data


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path, Path]:
    case = copy_case(tmp_path / "caso")
    videos = tmp_path / "fuera" / "videos"
    return case, videos, tmp_path / "ws"


def test_inventory_publishes_hashes_coverage_and_nothing_private(
    setup: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    case, videos, workspace = setup
    first = _video(videos, "dron_01.mp4")
    _video(videos, "dron_02.mp4")
    _video(videos, "dron_03.mp4")
    rows = [
        _row("V01", "dron_01.mp4", "07:45:00", "08:00:00"),
        _row("V02", "dron_02.mp4", "07:55:00", "08:10:00", seen="no"),  # se solapa con V01
        _row("V03", "dron_03.mp4", "08:20:00", "08:21:00", signal="no"),  # hueco de 10 min
    ]
    result = inventory_videos(workspace, case, _inventory(tmp_path / "inv.csv", rows), videos, NOW)
    folder = workspace / result.folder
    assert result.folder.startswith("derivados/videos/replica-dev22/20261121T120000Z_")
    assert (result.videos, result.seconds, result.days) == (3, 1860.0, ["2026-11-05"])
    assert result.overlaps == [["V01", "V02"]]
    assert result.gaps == 1
    assert result.accesses_never_full == ["L1", "L3"]  # Frutales: «parcial» y «no»
    assert sorted(p.name for p in folder.iterdir()) == ["inventario.json", "manifiesto.json"]
    text = (folder / "inventario.json").read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["videos"][0]["sha256"] == hashlib.sha256(first).hexdigest()
    assert data["videos"][0]["accesses"] == {"L7": "si", "L5": "si", "L3": "parcial", "L1": "no"}
    assert data["signal_cycles"] == {"V01": 3, "V02": 3}  # 900 s y ciclo máximo del caso
    assert data["gaps"] == [
        {"start": "2026-11-05T08:10:00-05:00", "end": "2026-11-05T08:20:00-05:00"}
    ]
    published = text + (folder / "manifiesto.json").read_text(encoding="utf-8")
    assert PRIVATE_NOTE not in published
    assert str(videos) not in published and "fuera" not in published
    assert sorted(p.name for p in videos.iterdir()) == ["dron_01.mp4", "dron_02.mp4", "dron_03.mp4"]


def test_same_file_twice_is_reported(setup: tuple[Path, Path, Path], tmp_path: Path) -> None:
    case, videos, workspace = setup
    data = _video(videos, "a.mp4")
    (videos / "copia.mp4").write_bytes(data)
    rows = [
        _row("V01", "a.mp4", "07:00:00", "07:15:00"),
        _row("V02", "copia.mp4", "09:00:00", "09:15:00"),
    ]
    result = inventory_videos(workspace, case, _inventory(tmp_path / "i.csv", rows), videos, NOW)
    assert result.repeated == [["V01", "V02"]]


def test_videos_inside_the_workspace_or_the_project_are_refused(tmp_path: Path) -> None:
    project = tmp_path / "proyecto"
    project.mkdir()
    (project / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    case = copy_case(project / "datos" / "casos" / "caso-001")
    inventory = _inventory(tmp_path / "i.csv", [_row("V01", "a.mp4", "07:00:00", "07:15:00")])
    for inside in (project / "datos" / "videos", project / "videos"):
        _video(inside, "a.mp4")
        with pytest.raises(DomainError) as caught:
            inventory_videos(project / "datos", case, inventory, inside, NOW)
        assert caught.value.code is ErrorCode.PATH_NOT_ALLOWED
    assert not (project / "datos" / "derivados").exists()


def test_missing_video_and_bad_rows_are_all_reported(
    setup: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    case, videos, workspace = setup
    _video(videos, "a.mp4")
    with pytest.raises(DomainError) as caught:
        inventory_videos(
            workspace,
            case,
            _inventory(tmp_path / "i.csv", [_row("V01", "no-esta.mp4", "07:00:00", "07:15:00")]),
            videos,
            NOW,
        )
    assert "no-esta.mp4" in caught.value.message
    rows = [
        _row("V01", "../a.mp4", "07:00:00", "07:15:00"),
        _row("V01", "a.mp4", "08:00:00", "07:15:00"),
        _row("=cmd", "a.mp4", "25:00:00", "07:15:00", seen="tal vez"),
    ]
    with pytest.raises(CountImportError) as bad:
        inventory_videos(workspace, case, _inventory(tmp_path / "j.csv", rows), videos, NOW)
    found = {(issue.line, issue.field) for issue in bad.value.issues}
    assert {
        (2, "archivo"),
        (3, "hora_fin"),
        (4, "video_id"),
        (4, "hora_inicio"),
        (4, "javier prado de este a oeste"),
    } <= found
    assert not (workspace / "derivados").exists()


def test_missing_columns_are_named(setup: tuple[Path, Path, Path], tmp_path: Path) -> None:
    case, videos, workspace = setup
    _video(videos, "a.mp4")
    path = tmp_path / "i.csv"
    path.write_text("video_id,archivo\nV01,a.mp4\n", encoding="utf-8")
    with pytest.raises(CountImportError) as caught:
        inventory_videos(workspace, case, path, videos, NOW)
    assert "fecha" in caught.value.issues[0].message
    assert "los frutales de sur a norte" in caught.value.issues[0].message


def test_linked_video_is_not_followed(setup: tuple[Path, Path, Path], tmp_path: Path) -> None:
    case, videos, workspace = setup
    target = tmp_path / "otro" / "real.mp4"
    _video(target.parent, "real.mp4")
    videos.mkdir(parents=True)
    try:
        (videos / "a.mp4").symlink_to(target)
    except OSError:
        pytest.skip("este Windows no permite crear enlaces simbólicos")
    inventory = _inventory(tmp_path / "i.csv", [_row("V01", "a.mp4", "07:00:00", "07:15:00")])
    with pytest.raises(DomainError) as caught:
        inventory_videos(workspace, case, inventory, videos, NOW)
    assert "a.mp4" in caught.value.message


def test_cli_videos(
    setup: tuple[Path, Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case, videos, workspace = setup
    _video(videos, "a.mp4")
    inventory = _inventory(tmp_path / "i.csv", [_row("V01", "a.mp4", "07:00:00", "07:15:00")])
    code = main(
        [
            "data",
            "videos",
            "--case",
            str(case),
            "--inventory",
            str(inventory),
            "--videos",
            str(videos),
            "--workspace",
            str(workspace),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["videos"] == 1
    assert "Accesos que ningún video muestra completos: L1, L3" in captured.err


def test_comma_separated_inventory_is_read_too(
    setup: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    case, videos, workspace = setup
    _video(videos, "a.mp4")
    rows = [_row("V01", "a.mp4", "07:00:00", "07:15:00")]
    inventory = _inventory(tmp_path / "i.csv", rows, delimiter=",")
    assert inventory_videos(workspace, case, inventory, videos, NOW).videos == 1
