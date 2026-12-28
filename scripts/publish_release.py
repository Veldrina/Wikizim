"""Create a GitHub release for the current version. `just release-publish` runs this."""

import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    # GitHub Actions sets this. Do not let gh choose, because in a fork it can
    # choose the original repository.
    repository = os.environ.get("GITHUB_REPOSITORY")
    if not repository:
        print("release-publish: set GITHUB_REPOSITORY", file=sys.stderr)
        return 1
    version = subprocess.run(
        ["uv", "version", "--short"], cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout.strip()
    tag = f"v{version}"
    files = [
        ROOT / "dist" / f"wikizim-{version}-py3-none-any.whl",
        ROOT / "compose.yaml",
        pack_skill(ROOT / "dist"),
    ]
    guide = f"https://github.com/{repository}/blob/{tag}/README.md#run-on-a-server"
    command = ["gh", "release", "create", tag, f"--repo={repository}", f"--title={tag}"]
    # Without --verify-tag, gh creates a tag that does not exist.
    command += ["--verify-tag", "--generate-notes", f"--notes=[How to set it up]({guide})"]
    return subprocess.run([*command, *map(str, files)], cwd=ROOT).returncode


def pack_skill(directory: Path) -> Path:
    """Write a ZIP file to unpack in the skills directory of an agent."""
    skill = ROOT / "skills" / "wikipedia"
    archive = directory / "wikipedia-skill.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as pack:
        for path in sorted(skill.rglob("*")):
            pack.write(path, path.relative_to(skill.parent))
    return archive


if __name__ == "__main__":
    raise SystemExit(main())
