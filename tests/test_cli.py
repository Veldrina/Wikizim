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
from wikizim.cli import ARCHIVE_VARIABLE, main, parse_arguments
from wikizim.render import render_command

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
@pytest.mark.parametrize("query", ["the granite's", "-granite", '"granite"!'])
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
    arguments = ["Schrödinger's cat", "Granite_(band)", "AT&T", "@rock", "a,b;c|d", "~"]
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
    assert read_back(shell, render_command(arguments), tmp_path) == arguments


@pytest.mark.parametrize("shell", SHELLS)
def test_command_encodes_what_shells_would_change(shell: str, tmp_path: Path) -> None:
    names = [
        "Ca$h",
        "!Kung people",
        "!!! (band)",
        "That's Entertainment!",
        "`tick`",
        "\\\\server\\x",
        "a b\\",
        "a \u201cb\u201d",
        '"Granite and Basalt"',
        'a "b" & echo HIT',
        "100%25",
        "100% x",
        # cmd replaces this with the value of the variable.
        "%PATH%",
    ]
    if sys.platform == "win32":
        names.append("/pol/")
    for name in names:
        command = render_command(["read", name, "--section", f"100% {name}"])
        options = parse_arguments(read_back(shell, command, tmp_path))
        assert (options.article, options.section) == (name, [f"100% {name}"])


def test_command_for_windows_can_be_made_elsewhere() -> None:
    assert render_command(["read", "/pol/"], windows=True) == 'wiki read --encoded "%2Fpol/"'
    assert render_command(["read", "/pol/"], windows=False) == 'wiki read "/pol/"'


def test_continuation_of_an_encoded_command_is_encoded_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["search", "--encoded", "--limit=1", "granite%21"]) == 0
    assert 'wiki search --encoded "granite%21" --limit 1 --offset 1]' in capsys.readouterr().out


def read_back(shell: str, command: str, tmp_path: Path) -> list[str]:
    """Return the arguments that a program gets when a shell runs a printed command."""
    program = tmp_path / "show.py"
    program.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    arguments: list[str] = run_in_shell(shell, [str(program)], command)
    return arguments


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
        # An interactive bash has these options on, and expands "!".
        history = '[ -z "$BASH" ] || set -o history -o histexpand'
        invocation, script = ["sh", "-s"], f"{history}\n{shlex.join(program)} {text}\n"
    elif shell == "cmd":
        invocation = f'cmd /d /s /c "{subprocess.list2cmdline(program)} {text}"'
    else:
        quoted = " ".join("'" + part.replace("'", "''") + "'" for part in program)
        invocation = [shell, "-NoProfile", "-Command", f"& {quoted} {text}"]
    finished = subprocess.run(
        invocation, input=script, capture_output=True, encoding="utf-8", check=True
    )
    return json.loads(finished.stdout)
