# Task runner for wikizim. Run `uv run just` to list the recipes.

set shell := ["bash", "-euo", "pipefail", "-c"]
# Windows has no bash of its own, so keep recipes to commands that both shells
# read alike, and put anything longer in scripts/.
set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

# List the recipes.
default:
    @just --list

# Install the locked development environment.
sync:
    uv sync --locked

# Regenerate uv.lock after changing dependencies in pyproject.toml.
lock:
    uv lock

# Run every read-only static check.
lint:
    uv run --locked ruff check .
    uv run --locked ruff format --check .
    uv run --locked actionlint
    uv run --locked zizmor --pedantic --quiet .

# Apply the formatter and the safe lint fixes.
format:
    uv run --locked ruff format .
    uv run --locked ruff check --fix .

# Type-check the package and the tests.
type-check:
    uv run --locked mypy src tests scripts

# Check that every dependency has a wheel on every supported platform.
wheel-check:
    uv run --locked python scripts/wheel_check.py

# Run the test suite. Extra arguments go to pytest.
test *args:
    uv run --locked pytest {{ args }}

# Test against a real Kiwix archive.
test-archive $TEST_WIKI_ZIM_PATH:
    uv run --locked pytest --no-cov tests/test_real_archive.py

# Run every check that CI runs on the source tree.
check: lint type-check wheel-check test

# Install the pre-commit hook, which runs `just lint`.
hooks-install:
    uv run --locked python scripts/install_hook.py

# Build the sdist and the wheel into dist/.
build:
    uv build --clear --out-dir dist

# Install the built wheel into a clean environment and smoke-test it.
package-check: build
    uv run --locked python scripts/package_check.py

# Bump the version, then commit and tag it. Does not push.
release bump:
    uv run --locked python scripts/release.py {{ quote(bump) }} {{ quote(just_executable()) }}

# Install the wiki command with the locked dependencies.
install-command:
    uv run --locked python scripts/install_command.py

# Install the wiki command, and link its skill for Claude Code and Codex. Needs bash.
install-tool:
    #!/usr/bin/env bash
    set -euo pipefail
    source_dir="$(pwd -P)/skills/wikipedia"
    for skills_dir in "$HOME/.claude/skills" "$HOME/.agents/skills"; do
        link="$skills_dir/wikipedia"
        # -ef compares the directories themselves, because several paths can
        # lead to this project.
        if [[ -e "$link" || -L "$link" ]] && ! [[ "$link" -ef "$source_dir" ]]; then
            echo "install-tool: $link already exists and is not this skill" >&2
            exit 1
        fi
    done
    {{ quote(just_executable()) }} install-command
    for skills_dir in "$HOME/.claude/skills" "$HOME/.agents/skills"; do
        mkdir -p "$skills_dir"
        ln -sfn "$source_dir" "$skills_dir/wikipedia"
        echo "install-tool: linked $skills_dir/wikipedia"
    done

# Remove build output, tool caches, and, except on Windows, the virtual environment.
clean:
    uv run --locked python scripts/clean.py
