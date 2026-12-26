"""Install the built wheel into a clean environment and smoke-test it."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRINT_VERSION = 'import importlib.metadata, wikizim; print(importlib.metadata.version("wikizim"))'


def output(*command: str | Path) -> str:
    finished = subprocess.run(
        command, cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    )
    return finished.stdout.strip()


def main() -> int:
    wheels = list((ROOT / "dist").glob("*.whl"))
    if len(wheels) != 1:
        print(f"package-check: expected one wheel in dist/, found {len(wheels)}", file=sys.stderr)
        return 1
    expected = output("uv", "version", "--short")
    # Windows can hold on to a program for a moment after it exits.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        environment = Path(scratch) / "venv"
        programs = environment / ("Scripts" if sys.platform == "win32" else "bin")
        output("uv", "venv", "--quiet", environment)
        output("uv", "pip", "install", "--quiet", "--python", environment, wheels[0])
        # -I keeps the source tree and PYTHONPATH off sys.path, so only the
        # installed wheel can satisfy the import.
        installed = output(programs / "python", "-I", "-c", PRINT_VERSION)
        if installed != expected:
            print(
                f"package-check: wheel reports version {installed}, pyproject.toml has {expected}",
                file=sys.stderr,
            )
            return 1
        output(programs / "wiki", "--help")
    print(f"package-check: {wheels[0].name} installs and reports version {installed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
