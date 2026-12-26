"""Remove build output and tool caches.

The virtual environment stays, because Windows cannot delete it while the
`just` inside it runs.
"""

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIRECTORIES = [".mypy_cache", ".pytest_cache", ".ruff_cache", "build", "dist", "htmlcov"]


def main() -> None:
    (ROOT / ".coverage").unlink(missing_ok=True)
    for name in DIRECTORIES:
        if (ROOT / name).exists():
            shutil.rmtree(ROOT / name)


if __name__ == "__main__":
    main()
