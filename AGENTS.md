# AGENTS.md

Guidance for coding agents that work in this repository.

## Project

wikizim searches and reads a Kiwix ZIM copy of Wikipedia. It is a Python
package with a `src/` layout, and supports Python 3.11 and newer.

| Path | Role |
| --- | --- |
| `src/wikizim/archive.py` | Finds and fetches pages. The only module that imports libzim. |
| `src/wikizim/article.py`, `inline.py` | Turn article HTML into numbered sections of Markdown blocks. |
| `src/wikizim/wiki.py` | `ZimWiki`: the library interface. |
| `src/wikizim/render.py`, `cli.py` | The `wiki` command. |
| `src/wikizim/remote.py` | Sends a command to the server at `WIKI_SERVER`. Uses only the standard library. |
| `src/wikizim/discovery.py` | Finds a server by UDP broadcast. Uses only the standard library. |
| `src/wikizim/server.py`, `worker.py` | `wiki serve`: HTTP and MCP. Needs the `server` extra. |
| `Dockerfile`, `compose.yaml` | The container, which runs `wiki serve`. |
| `scripts/` | The recipes that are too long for the `justfile`. |
| `skills/wikipedia/` | The agent skill. Update it when the command changes. |

Facts about Kiwix archives that the code depends on:

- A redirect to a section is not a ZIM redirect. It is a small HTML page with
  a `refresh` tag, and about a third of all HTML entries are such pages.
- Kiwix removes the disambiguation box, but keeps the page's categories in a
  script as `wgCategories`. The lead's wording is only a fallback, because
  articles use the same phrases.
- The TeX in a formula's `annotation` element is sometimes cut short. The
  `alttext` attribute is complete.
- libzim's own snippets drop superscripts, which turns 10^{−31} into 10−31.

Facts about the server that the code depends on:

- Each request runs `python -m wikizim.worker` in its own process. This stops a
  regular expression that never ends, contains a crash in libzim, and picks up a
  new archive without a restart. Do not open the archive in the server instead.
- The server sends the client text that is ready to print, so anything that
  depends on the client's platform must come from the request. An example is a
  continuation command, which Windows needs quoted in another way.
- Docker's proxy passes a broadcast to a container but drops the answer. The
  request therefore has the client's address in it, and the server answers there
  too.
- Broadcasts always use UDP port 9454, because a client has to know where to ask.
  The HTTP port can change, as the answer contains it. A container cannot see how
  Docker publishes its port, so `compose.yaml` uses the same number on both sides.
- There is no mDNS on purpose. It uses multicast, which Docker's own network does
  not pass on, so it would need the network of the host. That works only on Linux
  and isolates the container less. The broadcast works everywhere.
- `wiki` searches for a server only if there is no archive and no saved server.
  Never replace a saved server without `wiki discover`: anybody on a foreign
  network could answer, and an agent reads the text.
- `wiki` falls back to a local archive only if no server answers. An answer that
  is wrong or an error must stay an error, or it would hide a bad setup.

## Commands

Use the `just` recipes. CI calls the same recipes, so a local pass predicts a
CI pass. `just` is a locked development dependency: run `uv run just <recipe>`,
unless it is also installed globally.

| Recipe | Effect |
| --- | --- |
| `just sync` | Installs the locked environment. |
| `just lint` | Runs ruff, ruff format in check mode, actionlint, and zizmor. Read-only. |
| `just format` | Applies ruff format and the safe ruff fixes. |
| `just type-check` | Runs mypy in strict mode. |
| `just test` | Runs pytest with a 90% branch-coverage floor. |
| `just test-archive <path>` | Tests against a real archive. Run it after changing the parser. |
| `just image-check` | Builds the container image and tests it. Requires Docker. Run it after changing the `Dockerfile` or the server. |
| `just image-publish` | Pushes the image for every platform. Only CI runs it, for a version tag. |
| `just release-publish` | Creates a GitHub release with the wheel, `compose.yaml`, and the skill. Only CI runs it, for a version tag. |
| `just check` | Runs lint, type-check, and test. Run it before every commit. |
| `just build package-check` | Builds the package, installs the wheel in a clean environment, and smoke-tests it. |
| `just install-command` | Installs the `wiki` command with the locked dependencies. |
| `just install-tool` | Links the skill into the home directory, then runs `install-command`. |
| `just lock` | Updates `uv.lock` after a dependency change. |
| `just clean` | Removes build output, tool caches, and, except on Windows, `.venv`. |
| `just release <bump>` | Bumps the version, commits, and tags. Does not push. |

## Rules

- Do not commit text copied from Wikipedia. It is CC BY-SA, and this
  repository is CC0. Write synthetic fixtures that imitate the markup.
- Use uv for every Python operation. Add dependencies with `uv add` or
  `uv add --dev`, and commit `uv.lock`.
- `exclude-newer = "7 days"` in `pyproject.toml` hides releases younger than
  a week. Do not remove it to get a newer release; wait for the release to
  age.
- Every dependency must have a wheel for every supported platform and Python
  version, so that nobody needs a compiler. `no-build` in `pyproject.toml`
  refuses to compile one, and `required-environments` makes `uv lock` refuse a
  version without a wheel for the newest Python on every platform. CI covers the
  older Pythons on Windows and x86-64 Linux. Nothing checks them on ARM Linux
  and macOS, so look at the wheels there when you add a dependency.
  The only exception is `actionlint-py`, whose build downloads a checksummed
  executable. On Windows it needs Python 3.13 or newer, and so does `just lint`.
- The project runs on Windows without bash. A recipe line must mean the same in
  bash and PowerShell. Put anything longer in a Python script in `scripts/`.
- `just` is locked in `.venv` on purpose, so that uv is the only tool to
  install. The cost is that `just clean` cannot delete `.venv` on Windows, where
  a running program cannot be deleted. Do not work around this with a
  background process; the recipe prints the command to run instead.
- The version exists only in `pyproject.toml`. Change it with
  `just release`. Code reads it with `importlib.metadata.version()`.
- Versions follow Semantic Versioning. They cover the `wiki` command, its
  `--json` output and exit codes, and the library interface. Before 1.0.0, use
  `minor` for a breaking change, a new feature, or an added or dropped platform
  or Python version, and `patch` for a fix. A change that affects only
  development needs no release.
- Only commits that passed CI reach `main`. Push a branch, wait for every job,
  and then merge. Make the release commit on the branch too, after the changes
  it covers, and push its tag only when that commit is on `main`.
- Workflows call `uv run --locked just` recipes and nothing else, apart from
  setup steps. To change what CI does, change a recipe.
- Actions are pinned to a full commit SHA with a `# vX.Y.Z` comment, every
  checkout sets `persist-credentials: false`, and each workflow starts from
  `permissions: {}`. zizmor enforces this in `just lint`.
- Dependabot does not update these pins, so bump them by hand:
  - The uv `version` in the CI test, build, and macOS jobs.
  - `build-constraint-dependencies` in `pyproject.toml`.
  - The uv `version` in the CI lint job. It matches the uv in Dependabot's
    updater, so the lint job proves that Dependabot can update `uv.lock`.
    Raise it, and `required-version` in `pyproject.toml`, only after a
    Dependabot job log shows a newer uv.
- The `Dockerfile` pins its base images by digest, and Dependabot updates them.
  It does not change the Python version there. Keep that the same as
  `.python-version`.
- `mcp`, `pydantic`, and `starlette` are in the `server` extra, and again in the
  `dev` group for the tests. Keep their versions equal. The `wiki` command must
  work without them.
- Each test-matrix leg sets `UV_PYTHON`. Without it, uv follows
  `.python-version` and every leg tests the same interpreter.
- CI tests macOS in one job, on the Python in `.python-version`, because GitHub's
  macOS runners can take a long time to start. Wait for it before merging.
- A Python version in the test matrix is a support claim. Keep the matrix,
  the classifiers, `requires-python`, `required-environments`, ruff's
  `target-version`, and mypy's `python_version` consistent.
- The pre-commit hook runs `just lint` and changes nothing. If it fails, run
  `just format`, then commit again.
