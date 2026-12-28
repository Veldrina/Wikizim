"""Build the container image for every platform and push it. `just image-publish` runs this."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "ghcr.io/veldrina/wikizim"


def main() -> int:
    version = subprocess.run(
        ["uv", "version", "--short"], cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout.strip()
    # GitHub Actions sets this to the tag that started the workflow.
    tag = os.environ.get("GITHUB_REF_NAME")
    if tag != f"v{version}":
        print(f"image-publish: tag {tag} is not the version, {version}", file=sys.stderr)
        return 1
    command = ["docker", "buildx", "build", "--push", "--platform=linux/amd64,linux/arm64"]
    command += [f"--tag={IMAGE}:{version}", f"--tag={IMAGE}:latest", "."]
    return subprocess.run(command, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
