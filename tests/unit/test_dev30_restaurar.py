"""QA31: la restauración del respaldo de la versión aceptada (``scripts/dev30_restaurar.py``).

Solo restaura un respaldo que tiene exactamente sus archivos y sin cambios; lo único que admite de
más es el comprobante que deja ``bd probar-respaldo`` junto al ``.dump``. Nunca sobrescribe.
"""

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "dev30_restaurar.py"
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="hace falta git")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("dev30_restaurar", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


restore = _load()


def _git(*arguments: str, cwd: Path) -> str:
    return subprocess.run(  # noqa: S603
        ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo", *arguments],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _manifest(backup: Path, commit: str = "0" * 40, branch: str = "rama") -> None:
    files = {
        path.relative_to(backup).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(backup.rglob("*"))
        if path.is_file()
    }
    record = {"commit": commit, "rama": branch, "archivos": files}
    (backup / restore.MANIFEST).write_text(json.dumps(record), encoding="utf-8")


@pytest.fixture
def backup(tmp_path: Path) -> Path:
    root = tmp_path / "respaldo"
    _write(root, "datos/casos/caso-001/case.json", "{}")
    _write(root, "entrega/ENT4/entrega.json", "{}")
    _write(root, "base/20261201T000000Z.dump", "volcado")
    _manifest(root)
    return root


def test_an_intact_backup_is_verified(backup: Path) -> None:
    record = restore.verify(backup)
    assert record.branch == "rama"
    assert set(record.files) == {
        "datos/casos/caso-001/case.json",
        "entrega/ENT4/entrega.json",
        "base/20261201T000000Z.dump",
    }


def test_a_changed_file_stops_the_restoration(backup: Path) -> None:
    _write(backup, "datos/casos/caso-001/case.json", '{"cambiado": true}')
    with pytest.raises(SystemExit, match=r"cambió un archivo: datos/casos/caso-001/case\.json"):
        restore.verify(backup)


def test_a_missing_file_stops_the_restoration(backup: Path) -> None:
    (backup / "entrega" / "ENT4" / "entrega.json").unlink()
    with pytest.raises(SystemExit, match="falta un archivo"):
        restore.verify(backup)


def test_an_extra_file_stops_the_restoration(backup: Path) -> None:
    _write(backup, "datos/extra.txt", "de más")
    with pytest.raises(SystemExit, match=r"sobra un archivo: datos/extra\.txt"):
        restore.verify(backup)


def test_the_check_left_by_the_backup_probe_is_accepted_and_reported(
    backup: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(backup, "base/20261201T000000Z.dump.verificacion-20261202T002429Z.json", "{}")
    restore.verify(backup)
    assert "Comprobante de bd probar-respaldo" in capsys.readouterr().out


@pytest.mark.parametrize(
    "name",
    [
        "base/otro.json",
        "datos/20261201T000000Z.dump.verificacion-20261202T002429Z.json",
        "base/20261201T000000Z.dump.verificacion-ayer.json",
    ],
)
def test_anything_else_that_looks_like_a_check_is_still_an_extra_file(
    backup: Path, name: str
) -> None:
    _write(backup, name, "{}")
    with pytest.raises(SystemExit, match="sobra un archivo"):
        restore.verify(backup)


def test_a_backup_without_its_manifest_is_not_restored(backup: Path) -> None:
    (backup / restore.MANIFEST).unlink()
    with pytest.raises(SystemExit, match=r"falta respaldo.json"):
        restore.verify(backup)


@needs_git
def test_a_backup_is_restored_in_a_new_folder_with_its_commit_and_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git("init", "--quiet", "--initial-branch", "principal", cwd=repo)
    _write(repo, "LEEME.md", "hola")
    _git("add", ".", cwd=repo)
    _git("commit", "--quiet", "-m", "inicio", cwd=repo)
    commit = _git("rev-parse", "HEAD", cwd=repo)
    root = tmp_path / "respaldo"
    (root / "codigo").mkdir(parents=True)
    _git("bundle", "create", str(root / "codigo" / "repositorio.bundle"), "--all", cwd=repo)
    _write(root, "datos/casos/caso-001/case.json", "{}")
    _write(root, "entrega/ENT4/entrega.json", "{}")
    _manifest(root, commit=commit, branch="principal")
    target = tmp_path / "limpia"
    monkeypatch.setattr(
        sys, "argv", ["dev30_restaurar.py", "--respaldo", str(root), "--destino", str(target)]
    )
    assert restore.main() == 0
    project = target / restore.PROJECT
    assert _git("rev-parse", "HEAD", cwd=project) == commit
    assert _git("rev-parse", "--abbrev-ref", "HEAD", cwd=project) == "principal"
    assert (project / "LEEME.md").read_text(encoding="utf-8") == "hola"
    assert (project / "datos" / "casos" / "caso-001" / "case.json").is_file()
    assert (project / "entregas" / "ENT4" / "entrega.json").is_file()


def test_an_existing_destination_is_never_overwritten(
    backup: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "ya-existe"
    target.mkdir()
    (target / "mio.txt").write_text("no tocar", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv", ["dev30_restaurar.py", "--respaldo", str(backup), "--destino", str(target)]
    )
    with pytest.raises(SystemExit, match="el destino ya existe"):
        restore.main()
    assert [path.name for path in target.iterdir()] == ["mio.txt"]
