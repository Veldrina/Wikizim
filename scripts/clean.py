"""Remove build output, tool caches, and the virtual environment."""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIRECTORIES = [".mypy_cache", ".pytest_cache", ".ruff_cache", "build", "dist", "htmlcov"]
if sys.platform != "win32":
    # Windows cannot delete a running program, and this environment contains
    # the just and the Python that run this script.
    DIRECTORIES.append(".venv")


def main() -> None:
    (ROOT / ".coverage").unlink(missing_ok=True)
    for name in DIRECTORIES:
        if (ROOT / name).exists():
            shutil.rmtree(ROOT / name)


if __name__ == "__main__":
    main()
