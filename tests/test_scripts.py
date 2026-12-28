"""Tests for the scripts that change files, links, or the Git history."""

import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Return a repository for copies of the scripts, which act on their own project."""
    root = tmp_path / "it's a project"
    (root / "scripts").mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet", str(root)], check=True, env=environment(tmp_path))
    return root


def environment(home: Path) -> dict[str, str]:
    # Git sets variables such as GIT_DIR for a hook. They would lead a script
    # from the test's repository to this one. XDG_CONFIG_HOME would lead Git to
    # the developer's own settings, such as signed commits.
    kept = {
        name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "XDG_"))
    }
    return kept | {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        # The temporary directory can be inside a repository.
        "GIT_CEILING_DIRECTORIES": str(home),
    }


def run_script(
    project: Path, name: str, *arguments: str, home: Path | None = None
) -> subprocess.CompletedProcess[str]:
    copy = shutil.copy(SCRIPTS / name, project / "scripts")
    return subprocess.run(
        [sys.executable, copy, *arguments],
        cwd=project,
        # uv looks for its own Pythons in the home directory, so name one.
        env=environment(home or project.parent) | {"PYTHONUTF8": "1", "UV_PYTHON": sys.executable},
        capture_output=True,
        encoding="utf-8",
    )


def test_install_hook_uses_the_default_hooks_directory(project: Path) -> None:
    finished = run_script(project, "install_hook.py")

    assert finished.returncode == 0, finished.stderr
    assert "pre-commit" in (project / ".git" / "hooks" / "pre-commit").read_text()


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


def test_install_hook_writes_nothing_outside_a_repository(project: Path) -> None:
    # A downloaded copy of the project has no repository, but Git still reads
    # the user's settings there.
    shutil.rmtree(project / ".git")
    (project.parent / ".gitconfig").write_text("[core]\n\thooksPath = hooks\n")

    finished = run_script(project, "install_hook.py")

    # Git's own status shows that the script stopped there, and did not crash.
    assert finished.returncode == 128, finished.stderr
    assert [path.name for path in project.iterdir()] == ["scripts"]


def test_install_hook_leaves_an_enclosing_repository_alone(project: Path) -> None:
    download = project / "download"
    (download / "scripts").mkdir(parents=True)

    finished = run_script(download, "install_hook.py", home=project.parent)

    assert finished.returncode == 1
    assert "Traceback" not in finished.stderr
    assert not (project / ".git" / "hooks" / "pre-commit").exists()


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
    assert (other / "SKILL.md").read_text() == "other"
    assert not ours.exists()


def prepare_skill(project: Path) -> list[Path]:
    """Create the skill, and return where its links belong."""
    skill = project / "skills" / "wikipedia"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("skill")
    return [project.parent / agent / "skills" / "wikipedia" for agent in (".claude", ".agents")]


def test_release_commits_and_tags_the_new_version(project: Path) -> None:
    prepare_release(project, check="")

    finished = run_script(project, "release.py", "minor")

    assert finished.returncode == 0, finished.stderr
    assert git(project, "log", "--format=%s") == "Release v0.2.0\nStart"
    # An annotated tag is an object of its own.
    assert git(project, "cat-file", "-t", "v0.2.0") == "tag"
    assert git(project, "rev-parse", "v0.2.0^{commit}") == git(project, "rev-parse", "HEAD")
    assert 'version = "0.2.0"' in git(project, "show", "HEAD:pyproject.toml")
    assert 'version = "0.2.0"' in git(project, "show", "HEAD:uv.lock")
    assert git(project, "status", "--porcelain") == ""


@pytest.mark.parametrize("obstacle", ["untracked file", "existing tag", "failed check"])
def test_release_changes_nothing_when_it_stops(project: Path, obstacle: str) -> None:
    prepare_release(project, check="exit 1" if obstacle == "failed check" else "")
    if obstacle == "untracked file":
        (project / "notes.txt").write_text("mine")
    elif obstacle == "existing tag":
        git(project, "tag", "v0.2.0")
    before = [git(project, *command) for command in (["status", "--porcelain"], ["show-ref"])]

    assert run_script(project, "release.py", "minor").returncode == 1

    after = [git(project, *command) for command in (["status", "--porcelain"], ["show-ref"])]
    assert after == before


def prepare_release(project: Path, check: str) -> None:
    """Commit a project at version 0.1.0 whose `just check` runs the given command."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
    )
    (project / "justfile").write_text(
        f'set windows-shell := ["powershell.exe", "-NoProfile", "-Command"]\ncheck:\n    {check}\n'
    )
    shutil.copy(SCRIPTS / "release.py", project / "scripts")
    git(project, "config", "user.name", "Test")
    git(project, "config", "user.email", "test@example.com")
    git(project, "add", ".")
    git(project, "commit", "--quiet", "--message", "Start")


def git(project: Path, *arguments: str) -> str:
    finished = subprocess.run(
        ["git", *arguments],
        cwd=project,
        check=True,
        env=environment(project.parent),
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    return finished.stdout.strip()


@pytest.mark.parametrize("tag", ["v1.2.4", "main"])
def test_publish_image_refuses_a_tag_that_is_not_the_version(
    project: Path, monkeypatch: pytest.MonkeyPatch, tag: str
) -> None:
    (project / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "1.2.3"\n')
    monkeypatch.setenv("GITHUB_REPOSITORY", "Someone/Example")
    monkeypatch.setenv("GITHUB_REF_NAME", tag)
    finished = run_script(project, "publish_image.py")
    assert finished.returncode == 1
    assert "1.2.3" in finished.stderr


def test_publish_release_attaches_the_files(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare_skill(project)
    (project / "dist").mkdir()
    script = shutil.copy(SCRIPTS / "publish_release.py", project / "scripts")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Someone/Example")
    commands: list[list[str]] = []

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="1.2.3\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert runpy.run_path(str(script))["main"]() == 0

    [_, command] = commands
    assert command[:5] == ["gh", "release", "create", "v1.2.3", "--repo=Someone/Example"]
    assert "--verify-tag" in command
    wheel, compose, skill = map(Path, command[-3:])
    assert wheel.name == "wikizim-1.2.3-py3-none-any.whl"
    assert compose == project.resolve() / "compose.yaml"
    with ZipFile(skill) as pack:
        assert pack.read("wikipedia/SKILL.md") == b"skill"


def test_publish_release_does_not_guess_the_repository(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    finished = run_script(project, "publish_release.py")
    assert finished.returncode == 1
    assert "GITHUB_REPOSITORY" in finished.stderr
