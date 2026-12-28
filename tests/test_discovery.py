"""Tests for finding a server on the local network."""

import json
import socket
import time
from pathlib import Path
from typing import Any

import pytest

from wikizim import discovery
from wikizim.cli import ARCHIVE_VARIABLE, SERVER_VARIABLE, main
from wikizim.models import WikiError
from wikizim.remote import Reply, UnreachableError

# The fixture in conftest.py replaces the function, so keep the real one.
find_servers = discovery.find_servers
URL = "http://192.168.1.5:9454"


@pytest.fixture
def udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


@pytest.fixture
def server_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.delenv(ARCHIVE_VARIABLE, raising=False)
    return tmp_path / "wikizim" / "server"


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the servers. Return the addresses that commands go to."""
    asked: list[str] = []

    def run(server: str, arguments: list[str], *, windows: bool) -> Reply:
        asked.append(server)
        return Reply(3, "", "{}\n") if "missing" in arguments else Reply(0, "answer\n", "")

    monkeypatch.setattr("wikizim.remote.run", run)
    return asked


def found(monkeypatch: pytest.MonkeyPatch, *urls: str) -> None:
    monkeypatch.setattr(discovery, "find_servers", lambda: list(urls))


def test_server_on_this_machine_is_found_once(udp_port: int) -> None:
    discovery.answer_searches("127.0.0.1", 9000, "id", udp_port)
    assert find_servers(udp_port) == ["http://127.0.0.1:9000"]


@pytest.mark.parametrize("port", [None, "9000", 0, 65536])
def test_answer_without_a_usable_port_is_ignored(udp_port: int, port: Any) -> None:
    discovery.answer_searches("127.0.0.1", port, "id", udp_port)
    assert find_servers(udp_port) == []


def test_search_ends_when_nothing_answers(udp_port: int) -> None:
    started = time.monotonic()
    assert find_servers(udp_port) == []
    assert time.monotonic() - started < discovery.SEARCH_SECONDS + 1


def test_search_without_a_network_ends_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "_ask", lambda *_: False)
    started = time.monotonic()
    assert find_servers() == []
    assert time.monotonic() - started < discovery.SEARCH_SECONDS / 2


def test_server_ignores_other_datagrams(udp_port: int) -> None:
    discovery.answer_searches("127.0.0.1", 65535, "0123456789abcdef", udp_port)
    request = json.dumps({"wikizim": "discover", "nonce": "1"}).encode()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(5)
        for ignored in (request, b"\xff" * 300, b"[]".ljust(300), b"{}".ljust(300)):
            client.sendto(ignored, ("127.0.0.1", udp_port))
        valid = request.replace(b'"1"', b'"2"').ljust(discovery.REQUEST_BYTES)
        client.sendto(valid, ("127.0.0.1", udp_port))
        # Only the last request has an answer, and it is no longer than that.
        answer = client.recv(1024)
    assert json.loads(answer)["nonce"] == "2"
    assert len(answer) < discovery.REQUEST_BYTES


@pytest.mark.parametrize(
    ("reply_to", "expected"),
    [
        (["192.168.1.7", 50000], ("192.168.1.7", 50000)),
        # A server must not send anything to the internet, or to itself.
        (["8.8.8.8", 50000], None),
        (["127.0.0.1", 50000], None),
        (["0.0.0.0", 50000], None),
        (["192.168.1.7", 53], None),
        (["192.168.1.7", "50000"], None),
        (["example.org", 50000], None),
        ("nonsense", None),
        (None, None),
    ],
)
def test_server_replies_only_to_local_clients(
    reply_to: object, expected: tuple[str, int] | None
) -> None:
    assert discovery._reply_address({"reply_to": reply_to}) == expected


def test_port_in_use_is_a_warning(capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            other.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        other.bind(("127.0.0.1", 0))
        discovery.answer_searches("127.0.0.1", 9000, "id", other.getsockname()[1])
    assert "cannot answer broadcasts" in capsys.readouterr().err


@pytest.mark.parametrize("option", [None, "--no-discovery"])
def test_server_can_be_hidden(
    archive_path: Path, monkeypatch: pytest.MonkeyPatch, option: str | None
) -> None:
    answering: list[tuple[str, int]] = []

    def answer_searches(host: str, http_port: int, _: str) -> None:
        answering.append((host, http_port))

    monkeypatch.setattr(discovery, "answer_searches", answer_searches)
    monkeypatch.setattr("mcp.server.MCPServer.run", lambda *_, **__: None)
    arguments = ["serve", "--port", "9000", "--zim", str(archive_path)]
    assert main([*arguments, option] if option else arguments) == 0
    assert answering == ([] if option else [("127.0.0.1", 9000)])


def test_discover_saves_the_server_for_later_commands(
    server_file: Path,
    answers: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    found(monkeypatch, URL)
    assert main(["discover", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"server": URL, "saved_in": str(server_file)}

    found(monkeypatch)
    assert main(["info"]) == 0
    assert answers == [URL]
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("answer\n", "")

    monkeypatch.setenv(SERVER_VARIABLE, "http://other:9454")
    assert main(["info"]) == 0
    assert answers[1:] == ["http://other:9454"]


def test_command_without_an_archive_finds_a_server(
    server_file: Path,
    answers: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    found(monkeypatch, URL)
    assert main(["info"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "answer\n"
    assert URL in captured.err
    assert server_file.read_text(encoding="utf-8").strip() == URL


def test_failure_after_a_search_is_still_json(
    server_file: Path,
    answers: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    found(monkeypatch, URL)
    assert main(["read", "missing", "--json"]) == 3
    assert json.loads(capsys.readouterr().err) == {}


@pytest.mark.parametrize("variable", [ARCHIVE_VARIABLE, SERVER_VARIABLE])
def test_no_search_with_an_archive_or_when_switched_off(
    server_file: Path,
    archive_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
) -> None:
    def fail() -> list[str]:
        raise AssertionError("searched")

    monkeypatch.setattr(discovery, "find_servers", fail)
    monkeypatch.setenv(variable, str(archive_path) if variable == ARCHIVE_VARIABLE else "off")
    assert main(["info"]) == (0 if variable == ARCHIVE_VARIABLE else 2)


@pytest.mark.parametrize("urls", [[], [URL, "http://192.168.1.6:9454"]])
def test_no_server_or_several_is_an_error(
    server_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    urls: list[str],
) -> None:
    found(monkeypatch, *urls)
    assert main(["discover"]) == 1
    error = capsys.readouterr().err
    assert all(url in error for url in urls)
    assert main(["info"]) == 2
    error = capsys.readouterr().err
    assert "No archive" in error
    assert all(url in error for url in urls)
    assert not server_file.exists()


def test_saved_server_is_not_replaced_by_a_stranger(
    server_file: Path,
    archive_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def unreachable(*_: object, **__: object) -> Reply:
        raise UnreachableError("Cannot reach the server.")

    server_file.parent.mkdir()
    server_file.write_text(URL, encoding="utf-8")
    found(monkeypatch, "http://10.0.0.66:9454")
    monkeypatch.setattr("wikizim.remote.run", unreachable)
    assert main(["info"]) == 2
    assert "run 'wiki discover'" in capsys.readouterr().err
    monkeypatch.setenv(ARCHIVE_VARIABLE, str(archive_path))
    assert main(["info"]) == 0
    assert "run 'wiki discover'" in capsys.readouterr().err
    assert server_file.read_text(encoding="utf-8") == URL


def test_server_that_cannot_be_saved_is_an_error(
    server_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    server_file.parent.write_text("a file in the place of the directory", encoding="utf-8")
    found(monkeypatch, URL)
    assert main(["discover"]) == WikiError.exit_code
    assert URL in capsys.readouterr().err
