"""Build the container image for every platform and push it. `just image-publish` runs this."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLATFORMS = "linux/amd64,linux/arm64"


def main() -> int:
    # GitHub Actions sets both of these.
    repository = os.environ.get("GITHUB_REPOSITORY")
    tag = os.environ.get("GITHUB_REF_NAME")
    if not repository or not tag:
        print("image-publish: set GITHUB_REPOSITORY and GITHUB_REF_NAME", file=sys.stderr)
        return 1
    version = subprocess.run(
        ["uv", "version", "--short"], cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout.strip()
    if tag != f"v{version}":
        print(f"image-publish: tag {tag} is not the version, {version}", file=sys.stderr)
        return 1
    # An image name must be in lower case, but an account name need not be.
    image = f"ghcr.io/{repository.lower()}"
    # The registry uses the source to link the image to its repository.
    source = f"https://github.com/{repository}"
    # Labels describe the image of one platform, and annotations the whole set.
    facts = {
        "org.opencontainers.image.source": source,
        "org.opencontainers.image.version": version,
        "org.opencontainers.image.licenses": "CC0-1.0",
    }
    command = ["docker", "buildx", "build", "--push", f"--platform={PLATFORMS}"]
    for name, value in facts.items():
        command += [f"--label={name}={value}", f"--annotation=index:{name}={value}"]
    command += [f"--tag={image}:{version}", f"--tag={image}:latest", "."]
    return subprocess.run(command, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
