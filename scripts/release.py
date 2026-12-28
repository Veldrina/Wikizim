"""Bump the version, then commit and tag it. Does not push."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*command: str) -> None:
    subprocess.run(command, cwd=ROOT, check=True)


def output(*command: str) -> str:
    finished = subprocess.run(
        command, cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    )
    return finished.stdout.strip()


def main() -> int:
    [bump] = sys.argv[1:]
    if output("git", "status", "--porcelain", "--untracked-files=all"):
        print("release: commit or remove every change, including untracked files", file=sys.stderr)
        return 1
    tag = "v" + output("uv", "version", "--bump", bump, "--dry-run", "--short")
    if output("git", "tag", "--list", tag):
        print(f"release: tag {tag} already exists", file=sys.stderr)
        return 1
    run("just", "check")
    run("uv", "version", "--bump", bump, "--frozen")
    run("uv", "lock")
    run("git", "add", "pyproject.toml", "uv.lock")
    run("git", "commit", "--quiet", "--message", f"Release {tag}")
    run("git", "tag", "--annotate", tag, "--message", f"Release {tag}")
    print(f"release: committed and tagged {tag}. Push this branch without the tag.")
    print(f"release: When CI has passed, run: git push origin HEAD:main {tag}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        # The command has already printed why it failed.
        raise SystemExit(error.returncode) from None
