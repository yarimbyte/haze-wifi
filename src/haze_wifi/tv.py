"""Shows the code on a TV with Google TV, Android TV or Chromecast. Nothing is installed on the TV.

The picture travels inside the encrypted message to the TV, so this computer opens no port and no other device can fetch
it. Everything here is the standard library: the few messages it takes are written out below.
"""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import Network

__all__ = ["TV", "Showing", "TVError", "at", "find", "showing"]

_CAST_PORT = 8009
_INFO_PORT = 8443
_RECEIVER = "receiver-0"
_CONNECTION = "urn:x-cast:com.google.cast.tp.connection"
_HEARTBEAT = "urn:x-cast:com.google.cast.tp.heartbeat"
_RECEIVER_SPACE = "urn:x-cast:com.google.cast.receiver"
_MEDIA = "urn:x-cast:com.google.cast.media"
_PICTURE_APP = "CC1AD845"  # Google's own media receiver, on every Cast device
_HEARTBEAT_SECONDS = 5.0
_ANSWER_SECONDS = 8.0
_LAUNCH_SECONDS = 25.0  # a TV that is just waking up takes its time
_AGAIN_SECONDS = 3.0
_MAX_MESSAGE = 1 << 20
_SCREEN_PIXELS = 1080


class TVError(Exception):
    """The code is not on the TV. ``reason`` is ``unreachable``, ``refused`` or ``busy``; busy names the ``app``."""

    def __init__(self, reason: str, app: str = "") -> None:
        super().__init__(f"TV {reason}")
        self.reason = reason
        self.app = app


@dataclass(frozen=True)
class TV:
    name: str
    address: str


# ---- Finding -------------------------------------------------------------------------------------------------------


def find(seconds: float = 3.0) -> list[TV]:
    """The TVs on the home network, by name. Speakers are left out.

    Two ways, because neither finds every TV: a TV that is awake answers a call to the whole network, and one that
    sleeps is among the devices this computer already knows.
    """
    addresses = sorted(_answering(seconds) | _neighbours())
    if not addresses:
        return []
    with ThreadPoolExecutor(min(32, len(addresses))) as pool:
        found = [tv for tv in pool.map(at, addresses) if tv is not None]
    return sorted(found, key=lambda tv: (tv.name.casefold(), tv.address))


def at(address: str) -> TV | None:
    """The TV at ``address``, an IPv4 address of the home network, or ``None`` when there is none."""
    if not _private(address):
        return None
    try:
        socket.create_connection((address, _CAST_PORT), 1.5).close()
    except OSError:
        return None
    connection = http.client.HTTPSConnection(address, _INFO_PORT, timeout=4, context=_tls())
    try:
        connection.request("GET", "/setup/eureka_info?params=device_info,name")
        info = json.loads(connection.getresponse().read(_MAX_MESSAGE))
        capabilities = info.get("device_info", {}).get("capabilities", {})
        if not capabilities.get("display_supported", True):
            return None
        name = str(info.get("name", ""))
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        name = ""  # it takes Cast connections, so it can still be tried
    finally:
        connection.close()
    return TV(_printable(name) or address, address)


def _printable(text: str) -> str:
    """A name comes from another device: nothing in it may steer the terminal."""
    return "".join(char for char in text if char.isprintable()).strip()[:60]


def _answering(seconds: float) -> set[str]:
    """Who answers the multicast DNS question for Cast devices.

    Asked from an ordinary port with the wish for a direct answer: listening on the multicast DNS port itself would make
    the Windows firewall ask the user.
    """
    labels = b"".join(bytes([len(part)]) + part for part in (b"_googlecast", b"_tcp", b"local"))
    question = b"\0\0\0\0\0\1\0\0\0\0\0\0" + labels + b"\0" + b"\0\x0c" + b"\x80\x01"
    sockets = []
    for own in _own_addresses():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((own, 0))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own))
            sock.settimeout(0.05)
        except OSError:
            sock.close()
            continue
        sockets.append(sock)
    found: set[str] = set()
    end = time.monotonic() + seconds
    ask_at = 0.0
    try:
        while sockets and time.monotonic() < end:
            if time.monotonic() >= ask_at:
                for sock in sockets:
                    with suppress(OSError):
                        sock.sendto(question, ("224.0.0.251", 5353))
                ask_at = time.monotonic() + 1
            for sock in sockets:
                try:
                    answer, (sender, _) = sock.recvfrom(9000)
                except OSError:
                    continue
                if b"_googlecast" in answer and _private(sender):
                    found.add(sender)
    finally:
        for sock in sockets:
            sock.close()
    return found


def _own_addresses() -> set[str]:
    found: set[str] = set()
    with suppress(OSError):
        found.update(str(entry[4][0]) for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, suppress(OSError):
        sock.connect(("192.0.2.1", 9))  # sends nothing: it only asks which address leads outside
        found.add(sock.getsockname()[0])
    return {address for address in found if _private(address) and not address.startswith("127.")}


def _neighbours() -> set[str]:
    """The devices this computer has talked to lately, from the system's own table."""
    table = Path("/proc/net/arp")
    try:
        if table.exists():
            text = table.read_text()
        else:
            hidden = 0
            if sys.platform == "win32":  # a program without a console would flash one
                hidden = subprocess.CREATE_NO_WINDOW
            command = ["arp", "-an" if sys.platform == "darwin" else "-a"]
            run = subprocess.run(command, capture_output=True, timeout=10, creationflags=hidden)
            text = run.stdout.decode("ascii", "replace")
    except (OSError, subprocess.SubprocessError):
        return set()
    return {address for address in re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])", text) if _private(address)}


def _private(address: str) -> bool:
    try:
        parsed = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return parsed.is_private and not parsed.is_multicast and not address.endswith(".255")


# ---- Showing -------------------------------------------------------------------------------------------------------


class Showing:
    """A code that is on the TV. ``ended`` is set once it is not there any more, whoever took it down."""

    def __init__(self) -> None:
        self.ended = threading.Event()
        self._stop = threading.Event()

    def close(self) -> None:
        """Takes the code down and waits until that is done. Can be called more than once, and from any thread."""
        self._stop.set()
        self.ended.wait(_ANSWER_SECONDS * 2)


@contextmanager
def showing(network: Network, tv: TV, *, seconds: float = 600, interrupt: bool = False) -> Iterator[Showing]:
    """The network's code on ``tv`` for as long as the block runs, ``seconds`` at most: it contains the password.

    An app that is open on the TV is not closed unless ``interrupt`` is true: :class:`TVError` ``busy`` names it.
    """
    link = _Link(tv.address)
    try:
        link.connect(_RECEIVER)
        app = _open_app(link.ask(_RECEIVER_SPACE, {"type": "GET_STATUS"}))
        if app and not interrupt:
            raise TVError("busy", app)
        session, transport = _launch(link)
        try:
            link.connect(transport)
            _load(link, transport, _picture(network))
        except BaseException:
            with suppress(OSError):
                link.send(_RECEIVER_SPACE, {"type": "STOP", "sessionId": session, "requestId": link.next_id()})
            raise
    except (OSError, ValueError):
        link.close()
        raise TVError("unreachable") from None
    except BaseException:
        link.close()
        raise
    shown = Showing()
    until = time.monotonic() + seconds
    threading.Thread(target=_keep, args=(link, session, transport, shown, until), daemon=True).start()
    try:
        yield shown
    finally:
        shown.close()


def _picture(network: Network) -> str:
    scale = max(1, _SCREEN_PIXELS // len(network.rows()))
    return "data:image/png;base64," + base64.b64encode(network.png(scale=scale)).decode("ascii")


def _applications(message: dict[str, Any]) -> list[dict[str, Any]]:
    """The apps a RECEIVER_STATUS names. Other messages have a ``status`` too, of another kind."""
    status = message.get("status") if message.get("type") == "RECEIVER_STATUS" else None
    applications = status.get("applications") if isinstance(status, dict) else None
    return [entry for entry in applications or () if isinstance(entry, dict)]


def _open_app(status: dict[str, Any]) -> str:
    for entry in _applications(status):
        if not entry.get("isIdleScreen"):
            return _printable(str(entry.get("displayName", ""))) or "?"
    return ""


def _launch(link: _Link) -> tuple[str, str]:
    launch = {"type": "LAUNCH", "appId": _PICTURE_APP}
    link.send(_RECEIVER_SPACE, {**launch, "requestId": link.next_id()})
    end = time.monotonic() + _LAUNCH_SECONDS
    while (message := link.receive(end)) is not None:
        if message.get("type") == "LAUNCH_ERROR":
            # What a TV says while it is still closing the app before: a second later it opens this one.
            if message.get("reason") != "SYSTEM_ERROR" or time.monotonic() + 1 > end:
                break
            time.sleep(1)
            link.send(_RECEIVER_SPACE, {**launch, "requestId": link.next_id()})
        for entry in _applications(message):
            if entry.get("appId") == _PICTURE_APP and entry.get("transportId"):
                return str(entry["sessionId"]), str(entry["transportId"])
    raise TVError("refused")


def _load(link: _Link, transport: str, picture: str) -> None:
    media = {"contentId": picture, "contentType": "image/png", "streamType": "NONE"}
    load = {"type": "LOAD", "media": media, "autoplay": True}
    end = time.monotonic() + _ANSWER_SECONDS
    heard = False
    while not heard and time.monotonic() < end:
        # An app that has only just opened can miss the first one.
        link.send(_MEDIA, {**load, "requestId": link.next_id()}, transport)
        again = min(end, time.monotonic() + _AGAIN_SECONDS)
        while (message := link.receive(end if heard else again)) is not None:
            if message.get("type") in ("LOAD_FAILED", "LOAD_CANCELLED", "INVALID_REQUEST"):
                raise TVError("refused")
            states = _player_states(message)
            # A picture is "paused" once it stands on the screen.
            if "PAUSED" in states or "PLAYING" in states:
                return
            heard = heard or bool(states)
    raise TVError("refused")


def _player_states(message: dict[str, Any]) -> list[str]:
    status = message.get("status") if message.get("type") == "MEDIA_STATUS" else None
    return [str(entry.get("playerState")) for entry in status or () if isinstance(entry, dict)]


def _keep(link: _Link, session: str, transport: str, shown: Showing, end: float) -> None:
    """Answers the TV while the code is up, then takes it down. Another app that replaced it by then is left alone."""
    beat = time.monotonic() + _HEARTBEAT_SECONDS
    try:
        while not shown._stop.is_set() and time.monotonic() < end:
            message = link.receive(time.monotonic() + 0.2)
            if message is not None and message.get("type") == "RECEIVER_STATUS" and not _has(message, session):
                return
            if message is not None and message.get("type") == "CLOSE" and message["from"] == transport:
                return
            if time.monotonic() >= beat:
                link.send(_HEARTBEAT, {"type": "PING"})
                beat = time.monotonic() + _HEARTBEAT_SECONDS
        link.send(_RECEIVER_SPACE, {"type": "STOP", "sessionId": session, "requestId": link.next_id()})
        end = time.monotonic() + _ANSWER_SECONDS
        while (message := link.receive(end)) is not None:
            if message.get("type") in ("RECEIVER_STATUS", "INVALID_REQUEST") and not _has(message, session):
                return
    except (OSError, ValueError):
        pass  # the TV is gone, and the code with it
    finally:
        link.close()
        shown.ended.set()


def _has(status: dict[str, Any], session: str) -> bool:
    return any(entry.get("sessionId") == session for entry in _applications(status))


# ---- The connection ------------------------------------------------------------------------------------------------


def _tls() -> ssl.SSLContext:
    """Encrypted, but the TV cannot be proven to be itself: every Cast device signs its own certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


class _Link:
    """One connection to a TV. Used by one thread at a time."""

    def __init__(self, address: str) -> None:
        self._buffer = b""
        self._id = 0
        try:
            plain = socket.create_connection((address, _CAST_PORT), 5)
        except OSError:
            raise TVError("unreachable") from None
        try:
            self._socket = _tls().wrap_socket(plain)
        except OSError:
            plain.close()
            raise TVError("unreachable") from None

    def close(self) -> None:
        self._socket.close()

    def next_id(self) -> int:
        self._id += 1
        return self._id

    def connect(self, destination: str) -> None:
        self.send(_CONNECTION, {"type": "CONNECT", "origin": {}}, destination)

    def send(self, space: str, payload: dict[str, Any], destination: str = _RECEIVER) -> None:
        self._socket.settimeout(5)
        self._socket.sendall(_pack("sender-0", destination, space, json.dumps(payload)))

    def ask(self, space: str, payload: dict[str, Any]) -> dict[str, Any]:
        wanted = self.next_id()
        self.send(space, {**payload, "requestId": wanted})
        end = time.monotonic() + _ANSWER_SECONDS
        while (message := self.receive(end)) is not None:
            if message.get("requestId") == wanted:
                return message
        raise TVError("unreachable")

    def receive(self, end: float) -> dict[str, Any] | None:
        """The next message, or ``None`` when none came by ``end``. The TV's own heartbeat is answered on the way."""
        while True:
            message = self._take()
            if message is None:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self._socket.settimeout(left)
                try:
                    more = self._socket.recv(65536)
                except TimeoutError:
                    return None
                if not more:
                    raise ConnectionError("closed by the TV")
                self._buffer += more
            elif message.get("type") == "PING":
                self.send(_HEARTBEAT, {"type": "PONG"}, message["from"])
            elif message.get("type") != "PONG":
                return message

    def _take(self) -> dict[str, Any] | None:
        if len(self._buffer) < 4:
            return None
        size = int.from_bytes(self._buffer[:4], "big")
        if size > _MAX_MESSAGE:
            raise ValueError("message too large")
        if len(self._buffer) < 4 + size:
            return None
        body, self._buffer = self._buffer[4 : 4 + size], self._buffer[4 + size :]
        return _unpack(body)


# A Cast message is a protocol buffer: version 1, source 2, destination 3, namespace 4, payload type 5, text 6.


def _pack(source: str, destination: str, space: str, text: str) -> bytes:
    body = b"\x08\x00"
    for number, value in ((2, source), (3, destination), (4, space)):
        body += _text(number, value)
    body += b"\x28\x00" + _text(6, text)
    return len(body).to_bytes(4, "big") + body


def _text(number: int, value: str) -> bytes:
    raw = value.encode()
    return bytes([number << 3 | 2]) + _varint(len(raw)) + raw


def _varint(value: int) -> bytes:
    out = b""
    while value > 127:
        out += bytes([value & 127 | 128])
        value >>= 7
    return out + bytes([value])


def _unpack(body: bytes) -> dict[str, Any]:
    """The JSON a message carries, with its sender as ``from``. ``ValueError`` for anything that is not a message."""
    fields: dict[int, bytes] = {}
    index = 0

    def number() -> int:
        nonlocal index
        value = shift = 0
        while True:
            if index >= len(body) or shift > 63:
                raise ValueError("broken message")
            byte = body[index]
            index += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value

    while index < len(body):
        key = number()
        if key & 7 == 0:
            number()
        elif key & 7 == 2:
            size = number()
            if index + size > len(body):
                raise ValueError("broken message")
            fields[key >> 3] = body[index : index + size]
            index += size
        else:
            raise ValueError("broken message")
    message = json.loads(fields.get(6, b"{}"))
    if not isinstance(message, dict):
        raise ValueError("broken message")
    return {**message, "from": fields.get(2, b"").decode()}
