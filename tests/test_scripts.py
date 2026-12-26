"""Tests for the scripts that delete, move, or link files."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
INSTALL_COMMAND_STUB = """\
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
def main() -> int:
    print("command installed")
    return 0
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Return a repository for copies of the scripts, which act on their own project."""
    root = tmp_path / "it's a project"
    (root / "scripts").mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet", str(root)], check=True, env=environment(tmp_path))
    return root


def environment(home: Path) -> dict[str, str]:
    # Git sets variables such as GIT_DIR for a hook. They would lead a script
    # from the test's repository to this one.
    kept = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    return kept | {"HOME": str(home), "USERPROFILE": str(home)}


def run_script(project: Path, name: str) -> subprocess.CompletedProcess[str]:
    copy = shutil.copy(SCRIPTS / name, project / "scripts")
    return subprocess.run(
        [sys.executable, copy],
        cwd=project,
        env=environment(project.parent) | {"PYTHONUTF8": "1"},
        capture_output=True,
        encoding="utf-8",
    )


def test_clean_removes_only_generated_files(project: Path) -> None:
    for name in ("build", "dist", ".venv", "src"):
        (project / name).mkdir()
        (project / name / "file").touch()
    (project / ".coverage").touch()

    finished = run_script(project, "clean.py")

    assert finished.returncode == 0, finished.stderr
    # Windows cannot delete the environment that runs just.
    kept = {".venv"} if sys.platform == "win32" else set()
    assert {path.name for path in project.iterdir()} == {".git", "scripts", "src"} | kept
    assert (project / "src" / "file").exists()
    assert ("Remove-Item" in finished.stdout) == bool(kept)


def test_install_hook_backs_up_the_existing_hook_once(project: Path) -> None:
    hooks = project / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("mine")
    set_hooks_path(project, "hooks")

    assert run_script(project, "install_hook.py").returncode == 0
    assert "pre-commit run" in (hooks / "pre-commit").read_text()
    assert [path.read_text() for path in hooks.glob("pre-commit.backup.*/*")] == ["mine"]

    assert "already installed" in run_script(project, "install_hook.py").stdout
    assert len(list(hooks.glob("pre-commit.backup.*"))) == 1


def test_install_hook_leaves_a_shared_hooks_directory_alone(project: Path) -> None:
    shared = project.parent / "shared"
    shared.mkdir()
    (shared / "pre-commit").write_text("shared")
    set_hooks_path(project, shared.as_posix())

    assert run_script(project, "install_hook.py").returncode == 1
    assert [path.name for path in shared.iterdir()] == ["pre-commit"]
    assert (shared / "pre-commit").read_text() == "shared"


def set_hooks_path(project: Path, value: str) -> None:
    subprocess.run(
        ["git", "config", "core.hooksPath", value],
        cwd=project,
        check=True,
        env=environment(project.parent),
    )


def test_install_tool_links_the_skill(project: Path) -> None:
    links = prepare_skill(project)
    for _ in range(2):
        finished = run_script(project, "install_tool.py")
        assert finished.returncode == 0, finished.stderr
        assert [(link / "SKILL.md").read_text() for link in links] == ["skill", "skill"]

    # An edit shows through a link, but not through a copy.
    (project / "skills" / "wikipedia" / "SKILL.md").write_text("edited")
    assert [(link / "SKILL.md").read_text() for link in links] == ["edited", "edited"]


def test_install_tool_keeps_another_skill(project: Path) -> None:
    ours, other = prepare_skill(project)
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("other")

    finished = run_script(project, "install_tool.py")

    assert finished.returncode == 1
    assert "command installed" not in finished.stdout
    assert (other / "SKILL.md").read_text() == "other"
    assert not ours.exists()


def prepare_skill(project: Path) -> list[Path]:
    """Create the skill, and return where its links belong."""
    (project / "scripts" / "install_command.py").write_text(INSTALL_COMMAND_STUB)
    skill = project / "skills" / "wikipedia"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("skill")
    return [project.parent / agent / "skills" / "wikipedia" for agent in (".claude", ".agents")]
