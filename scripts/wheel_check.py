"""Check that every locked dependency has a wheel wherever wikizim is supported.

A sync proves this only for the platform and the Python version it runs on.
"""

import re
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# libzim has no wheel for Windows on ARM.
PLATFORMS = [
    "x86_64-pc-windows-msvc",
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
    "x86_64-apple-darwin",
    "aarch64-apple-darwin",
]


def main() -> int:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    classifiers = " ".join(project["project"]["classifiers"])
    pythons = re.findall(r"Python :: (3\.\d+)", classifiers)
    export = ["uv", "export", "--quiet", "--locked", "--all-groups"]
    export += ["--no-emit-project", "--no-hashes", "--no-annotate", "--no-header"]
    for package in project["tool"]["uv"]["no-binary-package"]:
        export += ["--no-emit-package", package]
    requirements = subprocess.run(
        export, cwd=ROOT, check=True, capture_output=True, encoding="utf-8"
    ).stdout

    with tempfile.TemporaryDirectory() as scratch:
        requirements_path = Path(scratch) / "requirements.txt"
        requirements_path.write_text(requirements, encoding="utf-8")

        def missing_wheels(target: tuple[str, str]) -> str:
            platform, python = target
            install = ["uv", "pip", "install", "--no-config", "--dry-run", "--no-deps"]
            install += ["--only-binary", ":all:", "--target", str(Path(scratch) / "target")]
            install += ["--python-platform", platform, "--python-version", python]
            finished = subprocess.run(
                [*install, "--requirements", str(requirements_path)],
                capture_output=True,
                encoding="utf-8",
            )
            return finished.stderr if finished.returncode else ""

        targets = list(product(PLATFORMS, pythons))
        with ThreadPoolExecutor(max_workers=4) as executor:
            problems = list(executor.map(missing_wheels, targets))

    for (platform, python), problem in zip(targets, problems, strict=True):
        if problem:
            print(f"wheel-check: Python {python} on {platform}:\n{problem}", file=sys.stderr)
    if any(problems):
        return 1
    print(f"wheel-check: every dependency has a wheel on all {len(targets)} targets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
