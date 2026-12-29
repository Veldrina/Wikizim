"""Install the pre-commit hook, which runs `just lint`."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Git for Windows brings the shell that runs this.
HOOK = """\
#!/usr/bin/env bash
# Installed by `just hooks-install`.
exec uv run --locked pre-commit run --hook-stage pre-commit
"""


def git(*arguments: str) -> str:
    finished = subprocess.run(
        ["git", *arguments], cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    )
    return finished.stdout.strip()


def git_path(*arguments: str) -> Path:
    return Path(git("rev-parse", "--path-format=absolute", *arguments)).resolve()


def main() -> int:
    repository = git_path("--show-toplevel")
    if not repository.samefile(ROOT):
        print(
            f"hooks-install: {ROOT} has no Git repository of its own.\n"
            f"hooks-install: It is inside {repository}, whose hooks stay as they are.",
            file=sys.stderr,
        )
        return 1

    # Without a default, Git fails when the setting is missing.
    hooks_path = git("config", "--default", "", "--get", "core.hooksPath")
    if not hooks_path:
        return subprocess.run([sys.executable, "-m", "pre_commit", "install"], cwd=ROOT).returncode

    # `pre-commit install` refuses to run while core.hooksPath is set, so
    # write a hook that calls the pre-commit runner at Git's effective path.
    # A hooks directory outside this repository is shared with other
    # repositories, and this project's hook must not replace theirs.
    hooks_directory = git_path("--git-path", "hooks")
    owned = [repository, git_path("--git-common-dir")]
    if not any(hooks_directory.is_relative_to(directory) for directory in owned):
        print(
            f"hooks-install: core.hooksPath is {hooks_path}, which is outside this repository.\n"
            "hooks-install: Call 'just lint' from the pre-commit hook there, or give this\n"
            "hooks-install: repository its own: git config core.hooksPath .git/hooks",
            file=sys.stderr,
        )
        return 1
    hook = hooks_directory / "pre-commit"
    if hook.is_file() and hook.read_bytes() == HOOK.encode():
        print(f"hooks-install: already installed at {hook}")
        return 0
    hooks_directory.mkdir(parents=True, exist_ok=True)
    if hook.exists() or hook.is_symlink():
        backup = Path(tempfile.mkdtemp(prefix="pre-commit.backup.", dir=hooks_directory))
        hook.rename(backup / hook.name)
        print(f"hooks-install: moved the existing hook to {backup / hook.name}")
    hook.write_text(HOOK, encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    print(f"hooks-install: installed {hook}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        # Git has already printed why it failed.
        raise SystemExit(error.returncode) from None
