"""Find a server on the local network.

This sends a UDP broadcast that only this project knows. mDNS would need multicast,
which does not reach a container on Docker's own network.

Anybody on the network can answer, so use this once and keep the result.

Docker passes a broadcast on to a container, but not the container's answer. So
the request contains the address of the client, and the server also sends its
answer there.
"""

import json
import secrets
import socket
import sys
import time
from ipaddress import IPv4Address
from selectors import EVENT_READ, DefaultSelector
from threading import Thread
from typing import Any

# The usual port for HTTP, and the only one for broadcasts. A client has to know
# where to ask, but the answer contains the HTTP port, so only that one can change.
# It spells "WIKI" on a telephone keypad, and IANA has not assigned it.
PORT = 9454
SEARCH_SECONDS = 1.0
# A datagram can get lost, so ask again.
REPEAT_SECONDS = 0.4
# A server ignores a shorter request. As its answer is shorter than this, it
# is of no use to somebody who wants to flood another machine.
REQUEST_BYTES = 256
MAX_DATAGRAM_BYTES = 9000


def find_servers(broadcast_port: int = PORT) -> list[str]:
    """Return the URL of each server that answers."""
    nonce = secrets.token_hex(16)
    urls: dict[str, str] = {}
    with DefaultSelector() as selector:
        sockets = _open_sockets()
        try:
            for client in sockets:
                selector.register(client, EVENT_READ)
            end = time.monotonic() + SEARCH_SECONDS
            next_request = 0.0
            while sockets and (now := time.monotonic()) < end:
                if now >= next_request:
                    asked = [_ask(client, nonce, broadcast_port) for client in sockets]
                    if not any(asked):
                        break
                    next_request = now + REPEAT_SECONDS
                for key, _ in selector.select(min(next_request, end) - now):
                    content, host = _receive(key.fileobj)
                    fields = _fields(content)
                    if fields.get("wikizim") != "here" or fields.get("nonce") != nonce:
                        continue
                    http_port = fields.get("port")
                    if not isinstance(http_port, int) or not 0 < http_port <= 65535:
                        continue
                    # One server can answer at several addresses. The loopback address
                    # is the one that never changes.
                    server_id = str(fields.get("id"))
                    if server_id not in urls or host.startswith("127."):
                        urls[server_id] = f"http://{host}:{http_port}"
        finally:
            for client in sockets:
                client.close()
    return sorted(urls.values())


def answer_searches(host: str, http_port: int, server_id: str, broadcast_port: int = PORT) -> None:
    """Answer broadcasts in the background, for as long as the process runs."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        server.bind((host, broadcast_port))
    except OSError as error:
        server.close()
        print(f"wiki: warning: cannot answer broadcasts of clients: {error}", file=sys.stderr)
        return
    Thread(target=_answer_all, args=(server, http_port, server_id), daemon=True).start()


def _answer_all(server: socket.socket, http_port: int, server_id: str) -> None:
    while True:
        try:
            content, sender = server.recvfrom(MAX_DATAGRAM_BYTES)
        except ConnectionResetError:
            # Windows reports here that an earlier answer did not arrive.
            continue
        except OSError:
            return
        request = _fields(content)
        if len(content) < REQUEST_BYTES or request.get("wikizim") != "discover":
            continue
        nonce = str(request.get("nonce"))[:32]
        fields = {"wikizim": "here", "nonce": nonce, "id": server_id, "port": http_port}
        answer = json.dumps(fields).encode()
        for address in {sender, _reply_address(request) or sender}:
            try:
                server.sendto(answer, address)
            except OSError:
                continue


def _reply_address(request: dict[str, Any]) -> tuple[str, int] | None:
    """Return the address that a client gives as its own, if it can be a client's."""
    try:
        host, port = request["reply_to"]
        address = IPv4Address(host)
    except (KeyError, TypeError, ValueError):
        return None
    is_local = address.is_private and not address.is_loopback and not address.is_unspecified
    if not is_local or not isinstance(port, int) or not 1024 <= port <= 65535:
        return None
    return str(address), port


def _open_sockets() -> list[socket.socket]:
    """Open a socket for each network, because a broadcast goes to only one."""
    sockets = []
    for address in _own_addresses():
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            client.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            client.bind((address, 0))
        except OSError:
            client.close()
        else:
            sockets.append(client)
    return sockets


def _own_addresses() -> set[str]:
    addresses = {"127.0.0.1"}
    try:
        found = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        addresses |= {str(entry[4][0]) for entry in found}
    except OSError:
        pass
    # On Linux, the name of the machine often leads only to a loopback address.
    addresses.add(network_address() or "127.0.0.1")
    return {address for address in addresses if address == "127.0.0.1" or address[:4] != "127."}


def network_address() -> str | None:
    """Return the address of this machine on the network that leads to others."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # This sends nothing. It only chooses the address to send from.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        address: str = probe.getsockname()[0]
    return address


def _ask(client: socket.socket, nonce: str, port: int) -> bool:
    """Send a request. Return whether it went out."""
    own_address = client.getsockname()
    fields = {"wikizim": "discover", "nonce": nonce, "reply_to": own_address}
    request = json.dumps(fields).encode().ljust(REQUEST_BYTES)
    target = "127.0.0.1" if own_address[0] == "127.0.0.1" else "255.255.255.255"
    try:
        client.sendto(request, (target, port))
    except OSError:
        return False
    return True


def _receive(client: Any) -> tuple[bytes, str]:
    try:
        content, (host, _) = client.recvfrom(MAX_DATAGRAM_BYTES)
    except OSError:
        return b"", ""
    return content, host


def _fields(content: bytes) -> dict[str, Any]:
    try:
        fields = json.loads(content)
    except ValueError:
        return {}
    return fields if isinstance(fields, dict) else {}
