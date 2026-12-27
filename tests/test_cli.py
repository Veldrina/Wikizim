"""Tests for the wiki command-line interface."""

import json
import os
import re
import runpy
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from wikizim import __version__
from wikizim.cli import ARCHIVE_VARIABLE, main
from wikizim.render import render_command
from wikizim.shell import shell_among

SHELLS = [
    pytest.param(name, marks=pytest.mark.skipif(not shutil.which(name), reason=f"needs {name}"))
    for name in ("sh", "pwsh", "powershell", "cmd")
]


@pytest.fixture(autouse=True)
def configured_archive(archive_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ARCHIVE_VARIABLE, str(archive_path))


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"wiki {__version__}\n"


def test_module_entry_point_runs_main(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["wiki", "info"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("wikizim", run_name="__main__")
    assert exit_info.value.code == 0


@pytest.mark.parametrize(
    "arguments",
    [
        ["info"],
        ["search", "granite"],
        ["search", "granite", "--no-snippets"],
        ["search", "zzzz"],
        ["outline", "Rock cooling"],
        ["find", "Granite", "rock"],
        ["find", "Granite", "crystals underground", "--limit", "1"],
        ["find", "Granite", "zzzz"],
        ["read", "Granite", "--include-refs"],
        ["read", "Basalt"],
        ["read", "Slate", "--section", "lead"],
    ],
)
def test_command_prints_text_and_json(
    capsys: pytest.CaptureFixture[str], arguments: list[str]
) -> None:
    assert main(arguments) == 0
    assert capsys.readouterr().out.strip()
    assert main([*arguments, "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)
    assert captured.err == ""


@pytest.mark.parametrize(
    ("arguments", "exit_code"),
    [
        ([], 2),
        (["search"], 2),
        (["read", "Granite", "--bogus"], 2),
        (["read", "Granite", "--max-chars", "0"], 2),
        (["find", "Granite", "(", "--regex"], 2),
        (["info", "--zim", "/no/such.zim"], 1),
        (["read", "Granite ban"], 3),
        (["read", "Granite", "--section", "zzzz"], 3),
    ],
)
def test_failure_sets_the_exit_code_and_keeps_stdout_clean(
    capsys: pytest.CaptureFixture[str], arguments: list[str], exit_code: int
) -> None:
    assert main(arguments) == exit_code
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("wiki: ")

    assert main([*arguments, "--json"]) == exit_code
    captured = capsys.readouterr()
    assert captured.out == ""
    assert bool(json.loads(captured.err)["candidates"]) == (exit_code == 3)


@pytest.mark.parametrize("position", ["before", "after"])
def test_archive_flag_works_on_either_side_of_the_command(
    archive_path: Path, monkeypatch: pytest.MonkeyPatch, position: str
) -> None:
    monkeypatch.setenv(ARCHIVE_VARIABLE, "/no/such.zim")
    flag = ["--zim", str(archive_path)]
    assert main([*flag, "info"] if position == "before" else ["info", *flag]) == 0


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["physics_nopic_2026-12"], None),
        # A mini archive has only the lead of each article.
        (["all_mini_2026-12"], None),
        (["all_nopic_2026-03", "all_maxi_2026-08", "all_mini_2026-12"], "all_maxi_2026-08"),
        (["all_nopic_2026-08", "all_maxi_2026-08"], "all_nopic_2026-08"),
        (["all_maxi_2026-08", "all_nopic_2026-08"], "all_nopic_2026-08"),
        (["all_nopic_2026-06 (1)", "all_nopic_2026-08"], "all_nopic_2026-08"),
        (["all_nopic_2026-06", "all_nopic_2026-08 (1)"], "all_nopic_2026-08 (1)"),
        (["all_nopic_2026-06", "all_renamed"], "all_nopic_2026-06"),
    ],
)
def test_default_archive_is_the_newest_complete_one(
    archive_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    names: list[str],
    expected: str | None,
) -> None:
    monkeypatch.delenv(ARCHIVE_VARIABLE)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    directory = tmp_path / "wikizim"
    directory.mkdir()
    for name in names:
        shutil.copy(archive_path, directory / f"wikipedia_en_{name}.zim")
    # A dead link to a removed archive is not a choice.
    try:
        (directory / "wikipedia_en_all_nopic_2027-01.zim").symlink_to(tmp_path / "removed.zim")
    except OSError:
        # Windows reserves links for administrators and Developer Mode.
        if sys.platform != "win32":
            raise

    assert main(["info", "--json"]) == (0 if expected else 2)
    if expected:
        chosen = json.loads(capsys.readouterr().out)["archive_path"]
        assert Path(chosen).name == f"wikipedia_en_{expected}.zim"


def test_warning_goes_to_stderr(
    unindexed_archive_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["search", "granite", "--json", "--zim", str(unindexed_archive_path)]) == 0
    captured = capsys.readouterr()
    assert captured.err.startswith("wiki: warning: ")
    assert json.loads(captured.out)["hits"]


def test_query_that_looks_like_the_json_flag_is_a_query(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["find", "Granite", "--", "--json"]) == 0
    assert capsys.readouterr().out.startswith("# Granite")
    assert main(["read", "--", "--json"]) == 3
    assert capsys.readouterr().err.startswith("wiki: ")


def test_search_describes_each_hit(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["search", "granitic rock", "--mode", "title"]) == 0
    text = capsys.readouterr().out
    assert "1. Granite (" in text
    assert "via 'Granitic rock'" in text
    assert "path: Granite\n" in text

    assert main(["search", "basalt", "--mode", "title"]) == 0
    assert "disambiguation page" in capsys.readouterr().out


def test_search_past_the_last_hit_does_not_blame_the_query(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["search", "granite", "--offset", "100"]) == 0
    text = capsys.readouterr().out
    assert "offset 100" in text
    assert "keywords" not in text

    assert main(["search", "zzzz"]) == 0
    assert "keywords" in capsys.readouterr().out


def test_find_tells_that_matches_are_missing(capsys: pytest.CaptureFixture[str]) -> None:
    arguments = ["find", "List of quarries", "quarry"]
    assert main([*arguments, "--limit", "2"]) == 0
    assert "--limit" in capsys.readouterr().out
    assert main([*arguments, "--limit", "100"]) == 0
    assert "--limit" not in capsys.readouterr().out


def test_output_is_utf8_whatever_the_locale() -> None:
    environment = {**os.environ, "PYTHONIOENCODING": "ascii"}
    command = [sys.executable, "-m", "wikizim", "read"]
    finished = subprocess.run([*command, "Languages"], env=environment, capture_output=True)
    assert "αμετρία, το μετρία, 大東京都" in finished.stdout.decode("utf-8")
    finished = subprocess.run([*command, "大東"], env=environment, capture_output=True)
    assert "大東" in finished.stderr.decode("utf-8")


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(
    ("arguments", "path", "section_id"),
    [
        # A shell rejects these parentheses unless they are quoted.
        (["--section", "lead", "--include-links", "Granite_(band)"], "Granite_(band)", "0"),
        # These names look like options.
        (["--section=-ite", "--", "-ite"], "-ite", "1"),
    ],
)
def test_printed_continuation_runs_in_a_shell(
    capsys: pytest.CaptureFixture[str],
    shell: str,
    arguments: list[str],
    path: str,
    section_id: str,
) -> None:
    assert main(["read", "--max-chars", "12", *arguments]) == 0
    match = re.search(r"Continue: (wiki .*)\]$", capsys.readouterr().out)
    assert match
    result = run_wiki(shell, match.group(1))
    assert result["article"]["path"] == path
    assert result["section_ids"] == [section_id]
    assert 0 < result["offset"] <= 12


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("query", ["the granite's", "-granite"])
def test_printed_search_continuation_runs_in_a_shell(
    capsys: pytest.CaptureFixture[str], shell: str, query: str
) -> None:
    arguments = ["search", "--mode=fulltext", "--no-snippets", "--limit=1"]
    assert main([*arguments, "--limit=2", "--json", "--", query]) == 0
    expected = json.loads(capsys.readouterr().out)["hits"]
    assert len(expected) == 2

    assert main([*arguments, "--", query]) == 0
    match = re.search(r"More: (wiki .*)\]$", capsys.readouterr().out)
    assert match
    assert run_wiki(shell, match.group(1))["hits"] == expected[1:]


@pytest.mark.parametrize("shell", SHELLS)
def test_command_keeps_its_arguments_in_every_shell(shell: str, tmp_path: Path) -> None:
    arguments = ["Schrödinger's cat", "Granite_(band)", "AT&T", "100% x", "@rock", "a,b;c|d", "~"]
    arguments += [
        "it\u2019s",
        "#1",
        "*",
        "--section=-4.1",
        "--section=-4 x",
        "10",
        "1e3",
        "C:\\a b\\c",
    ]
    arguments += ["--", "-a.b", "-ite"]
    assert read_back(shell, arguments, tmp_path) == arguments


@pytest.mark.parametrize("shell", SHELLS)
def test_command_escapes_for_the_shell_that_runs_wiki(shell: str, tmp_path: Path) -> None:
    if shell != "sh" and sys.platform != "win32":
        pytest.skip("Commands are for sh here.")
    arguments = [
        "Ca$h",
        "Wow!x",
        "That's Entertainment!",
        "Wow! & echo HIT",
        "`tick`",
        "\\\\server\\x",
        "a \u201cb\u201d",
        "it's $5 \u2019",
        "a b\\",
        '"Granite and Basalt"',
        '"Granite" (band)',
        'a "b" & echo HIT',
        'a\\"b|c>d<e^f',
        "100% %PATH% x",
    ]
    command = render_in_shell(shell, arguments, tmp_path)
    assert read_back(shell, arguments, tmp_path, command) == arguments


@pytest.mark.skipif(not shutil.which("sh"), reason="needs sh")
def test_command_is_safe_from_history_expansion(tmp_path: Path) -> None:
    # On Windows, the first bash on PATH can be the one that starts WSL.
    bash = shutil.which("bash", path=Path(shutil.which("sh") or "").parent)
    if not bash:
        pytest.skip("needs bash")
    arguments = ["!Kung people", "!!! (band)", "That's Entertainment!", "it's !x"]
    command = render_in_shell("sh", arguments, tmp_path)
    program = shlex.join(
        [sys.executable, "-c", "import json, sys; print(json.dumps(sys.argv[1:]))"]
    )
    # An interactive bash has these options on.
    script = f"set -o history -o histexpand\n: previous\n{program} {command}\n"
    finished = subprocess.run([bash, "-s"], input=script, capture_output=True, encoding="utf-8")
    assert finished.stdout, finished.stderr
    assert json.loads(finished.stdout) == ["wiki", *arguments]


def render_in_shell(shell: str, arguments: list[str], tmp_path: Path) -> str:
    """Return the command that wiki prints when this shell runs it."""
    program = tmp_path / "render.py"
    program.write_text(
        "import json, sys\nfrom pathlib import Path\n"
        "from wikizim.render import render_command\n"
        "arguments = json.loads(Path(sys.argv[1]).read_text())\n"
        "print(json.dumps(render_command(arguments)))\n"
    )
    names = tmp_path / "names.json"
    names.write_text(json.dumps(arguments))
    command: str = run_in_shell(shell, [str(program), str(names)], "")
    return command


@pytest.mark.parametrize(
    ("ancestors", "shell"),
    [
        (["python.exe", "python.exe", "wiki.exe", "bash.exe", "pwsh.exe"], "sh"),
        (["python3.15.exe", "uv.exe", "cmd.exe", "pwsh.exe"], "cmd"),
        (["Python.exe", "PowerShell.exe"], "powershell"),
        (["python.exe", "wiki.exe", "timeout.exe", "timeout.exe"], "sh"),
        # Another program will show the command, so the shell is unknown.
        (["python.exe", "wiki.exe", "code.exe", "cmd.exe"], "pwsh"),
        (["python.exe"], "pwsh"),
        ([], "pwsh"),
    ],
)
def test_shell_is_the_nearest_program_that_is_no_launcher(ancestors: list[str], shell: str) -> None:
    assert shell_among(ancestors) == shell


def read_back(
    shell: str, arguments: list[str], tmp_path: Path, command: str | None = None
) -> object:
    program = tmp_path / "show.py"
    program.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    return run_in_shell(shell, [str(program)], command or render_command(arguments))


def run_wiki(shell: str, command: str) -> dict[str, Any]:
    """Run a printed wiki command as a shell reads it, and return its JSON."""
    result: dict[str, Any] = run_in_shell(shell, ["-m", "wikizim", "--json"], command)
    return result


def run_in_shell(shell: str, python_arguments: list[str], command: str) -> Any:
    """Run a printed command, with Python in the place of wiki, and return its JSON."""
    program = [sys.executable, *python_arguments]
    text = command.removeprefix("wiki ")
    invocation: str | list[str]
    script = None
    if shell == "sh":
        # Windows and Git's sh disagree about backslashes in a command line.
        invocation, script = ["sh", "-s"], f"{shlex.join(program)} {text}\n"
    elif shell == "cmd":
        invocation = f'cmd /d /s /c "{subprocess.list2cmdline(program)} {text}"'
    else:
        quoted = " ".join("'" + part.replace("'", "''") + "'" for part in program)
        invocation = [shell, "-NoProfile", "-Command", f"& {quoted} {text}"]
    finished = subprocess.run(
        invocation, input=script, capture_output=True, encoding="utf-8", check=True
    )
    return json.loads(finished.stdout)
