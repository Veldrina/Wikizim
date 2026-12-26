"""Install the wiki command in editable mode, with the locked dependencies.

`uv tool install` reads neither uv.lock nor .python-version, so pass on the
locked versions and the Python version of the project's environment.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    export = ["uv", "export", "--quiet", "--locked", "--no-dev", "--no-emit-project"]
    locked = subprocess.run(
        [*export, "--no-hashes", "--no-annotate", "--no-header"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ).stdout
    install = ["uv", "tool", "install", "--force", "--editable"]
    install += ["--python", f"{sys.version_info.major}.{sys.version_info.minor}"]
    for package in re.findall(r"^[\w.-]+", locked, re.MULTILINE):
        install += ["--no-build-package", package]
    with tempfile.TemporaryDirectory() as scratch:
        constraints = Path(scratch) / "constraints.txt"
        constraints.write_text(locked, encoding="utf-8")
        install += ["--constraints", str(constraints), "."]
        return subprocess.run(install, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
