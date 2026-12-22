"""Shows the code on a TV with Google TV, Android TV or Chromecast. Nothing is installed on the TV.

The picture travels inside the encrypted message to the TV, so this computer opens no port and no other device can fetch
it. Everything here is the standard library: the few messages it takes are written out below.
"""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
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
_LATE_SECONDS = 10.0  # an app that has not opened by then is not coming; measured: 2 to 6
_TAKE_DOWN_SECONDS = 20.0
_RETRY_SECONDS = 1.0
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
    except (OSError, http.client.HTTPException, ValueError, AttributeError, RecursionError):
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
            # By its full path: a bare name would first be looked for next to this program, in the downloads.
            command = ["/usr/sbin/arp", "-an"]
            if sys.platform == "win32":
                command = [str(Path(os.environ.get("SYSTEMROOT", "C:/Windows"), "System32", "arp.exe")), "-a"]
                hidden = subprocess.CREATE_NO_WINDOW  # a program without a console would flash one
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
    """A code on a TV, for as long as the ``with`` block runs. Made by :func:`showing`.

    ``ended`` is set once the code is not there any more, whoever took it down. ``removed`` then says whether the TV
    confirmed that: ``False`` means it could not be asked, and the code may still be on it. It is ``None`` while the
    code is up, and when nothing was ever sent.
    """

    def __init__(self, network: Network, tv: TV, seconds: float, interrupt: bool) -> None:
        self.ended = threading.Event()
        self.removed: bool | None = None
        self._picture = _picture(network)
        self._address = tv.address
        self._seconds = seconds
        self._interrupt = interrupt
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._stopped_at = 0.0
        self._until = 0.0
        self._error: TVError | None = None
        self._launched_at: float | None = None
        self._session: str | None = None
        self._before: set[str] = set()
        # One thread does all of it, from the first message to taking the code down: whatever interrupts the program's
        # own thread, at any moment, cannot leave a step out.
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> Showing:
        self._thread.start()
        try:
            while not self._ready.wait(0.2):  # in short waits, or Windows would hold Ctrl+C back
                pass
        except BaseException:
            self.close()
            raise
        if self._error is not None:
            raise self._error
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Takes the code down and waits until that is done. Can be called more than once, and from any thread."""
        if not self._stop.is_set():
            self._stopped_at = time.monotonic()
            self._stop.set()
        if self._thread.ident is None:
            return
        interrupted: BaseException | None = None
        end = time.monotonic() + _TAKE_DOWN_SECONDS + 10
        while True:
            try:
                while not self.ended.is_set() and time.monotonic() < end:
                    self.ended.wait(0.2)
                break
            except KeyboardInterrupt as error:  # a second Ctrl+C must not leave the code behind
                interrupted = error
        if interrupted is not None:
            raise interrupted

    def _run(self) -> None:
        try:
            link = _Link(self._address)
            try:
                self._put_up(link)
                self._until = time.monotonic() + self._seconds
                self._ready.set()
                self._stay(link)
            finally:
                link.close()
        except TVError as error:
            self._error = error
        except Exception:  # whatever a TV answers, the code has to come down
            self._error = TVError("unreachable")
        if self._launched_at is not None:
            self.removed = self._take_down()
        self._ready.set()
        self.ended.set()

    def _put_up(self, link: _Link) -> None:
        link.connect(_RECEIVER)
        apps = _applications(link.ask_status())
        open_app = next((app for app in apps if not app.get("isIdleScreen")), None)
        if open_app is not None and not self._interrupt:
            raise TVError("busy", _printable(str(open_app.get("displayName", ""))) or "?")
        if self._stop.is_set():  # left before anything was sent: what is open on the TV stays
            raise TVError("refused")
        self._before = {str(app.get("sessionId")) for app in apps}
        for app in apps:
            if app.get("appId") == _PICTURE_APP:  # someone else's picture: ours gets a session of its own
                link.send(
                    _RECEIVER_SPACE, {"type": "STOP", "sessionId": app.get("sessionId"), "requestId": link.next_id()}
                )
        transport = self._launch(link)
        link.connect(transport)
        self._load(link, transport)

    def _ours(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        """Our app, by its session once that is known: others show pictures and videos with the same Google app."""
        apps = [app for app in _applications(message) if app.get("appId") == _PICTURE_APP]
        if self._session is None:
            apps = [app for app in apps if str(app.get("sessionId")) not in self._before][:1]
            if apps:
                self._session = str(apps[0].get("sessionId"))
        return [app for app in apps if str(app.get("sessionId")) == self._session]

    def _next(self, link: _Link, end: float) -> dict[str, Any] | None:
        """The next message, or ``None`` when none came by ``end`` or the code is not wanted any more."""
        while not self._stop.is_set() and (now := time.monotonic()) < end:
            message = link.receive(min(end, now + 0.2))
            if message is not None:
                return message
        return None

    def _launch(self, link: _Link) -> str:
        launch = {"type": "LAUNCH", "appId": _PICTURE_APP}
        self._launched_at = time.monotonic()
        link.send(_RECEIVER_SPACE, {**launch, "requestId": link.next_id()})
        end = time.monotonic() + _LAUNCH_SECONDS
        while (message := self._next(link, end)) is not None:
            if message.get("type") == "LAUNCH_ERROR":
                # What a TV says while it is still closing the app before: a second later it opens this one.
                if message.get("reason") != "SYSTEM_ERROR":
                    break
                if self._stop.wait(1):
                    break
                self._launched_at = time.monotonic()
                link.send(_RECEIVER_SPACE, {**launch, "requestId": link.next_id()})
            for app in self._ours(message):
                if app.get("transportId"):
                    return str(app["transportId"])
        raise TVError("refused")

    def _load(self, link: _Link, transport: str) -> None:
        media = {"contentId": self._picture, "contentType": "image/png", "streamType": "NONE"}
        end = time.monotonic() + _ANSWER_SECONDS
        heard = False
        while not heard and not self._stop.is_set() and time.monotonic() < end:
            # An app that has only just opened can miss the first one.
            request = link.next_id()
            link.send(_MEDIA, {"type": "LOAD", "media": media, "autoplay": True, "requestId": request}, transport)
            again = min(end, time.monotonic() + _AGAIN_SECONDS)
            while (message := self._next(link, end if heard else again)) is not None:
                failed = message.get("type") in ("LOAD_FAILED", "LOAD_CANCELLED", "INVALID_REQUEST")
                if failed and message.get("requestId") in (request, 0, None):  # not an older one that this one replaced
                    raise TVError("refused")
                states = _player_states(message)
                # A picture is "paused" once it stands on the screen.
                if "PAUSED" in states or "PLAYING" in states:
                    return
                heard = heard or bool(states)
        raise TVError("refused")

    def _stay(self, link: _Link) -> None:
        """Keeps the connection alive until the code is not wanted any more, its time is over or it was replaced."""
        beat = time.monotonic() + _HEARTBEAT_SECONDS
        while not self._stop.is_set() and time.monotonic() < self._until:
            message = self._next(link, min(beat, self._until))
            if message is not None and message.get("type") == "RECEIVER_STATUS" and not self._ours(message):
                return
            if time.monotonic() >= beat:
                link.send(_HEARTBEAT, {"type": "PING"})
                beat = time.monotonic() + _HEARTBEAT_SECONDS

    def _take_down(self) -> bool:
        """Whether the TV confirmed that the code is gone. Always over a new connection: the first one may be broken.

        A TV that cannot be reached is tried again, until the code's own time is over or, once it is not wanted any
        more, for :data:`_TAKE_DOWN_SECONDS`.
        """
        end = max(self._until, time.monotonic() + _TAKE_DOWN_SECONDS)
        while True:
            try:
                return self._stop_ours()
            except Exception:  # as in _run: no answer may end this early
                if self._stop.is_set():
                    end = min(end, self._stopped_at + _TAKE_DOWN_SECONDS)
                if time.monotonic() >= end:
                    return False
                time.sleep(_RETRY_SECONDS)

    def _stop_ours(self) -> bool:
        link = _Link(self._address)
        try:
            link.connect(_RECEIVER)
            end = time.monotonic() + _ANSWER_SECONDS
            while time.monotonic() < end:
                ours = self._ours(link.ask_status())
                if not ours and (
                    self._session is not None or time.monotonic() >= (self._launched_at or 0) + _LATE_SECONDS
                ):
                    return True  # before that, the app may still be on its way
                for app in ours:
                    stop = {"type": "STOP", "sessionId": app.get("sessionId"), "requestId": link.next_id()}
                    link.send(_RECEIVER_SPACE, stop)
                link.receive(time.monotonic() + 0.5)
            raise TVError("unreachable")  # not yet, or it does not obey
        finally:
            link.close()


def showing(network: Network, tv: TV, *, seconds: float = 600, interrupt: bool = False) -> Showing:
    """The network's code on ``tv`` for as long as a ``with`` block runs, ``seconds`` at most: it contains the password.

    An app that is open on the TV is not closed unless ``interrupt`` is true: :class:`TVError` ``busy`` names it. The
    code only goes to an address of the home network; any other is a ``ValueError``.
    """
    if not _private(tv.address):
        raise ValueError("not an address of the home network")
    return Showing(network, tv, seconds, interrupt)


def _picture(network: Network) -> str:
    scale = max(1, _SCREEN_PIXELS // len(network.rows()))
    return "data:image/png;base64," + base64.b64encode(network.png(scale=scale)).decode("ascii")


def _applications(message: dict[str, Any]) -> list[dict[str, Any]]:
    """The apps a RECEIVER_STATUS names. Other messages have a ``status`` too, of another kind."""
    status = message.get("status") if message.get("type") == "RECEIVER_STATUS" else None
    if not isinstance(status, dict):
        if message.get("type") == "RECEIVER_STATUS":
            raise ValueError("broken message")
        return []
    applications = status.get("applications", [])
    if not isinstance(applications, list):
        raise ValueError("broken message")
    return [entry for entry in applications if isinstance(entry, dict)]


def _player_states(message: dict[str, Any]) -> list[str]:
    status = message.get("status") if message.get("type") == "MEDIA_STATUS" else None
    return (
        [str(entry.get("playerState")) for entry in status if isinstance(entry, dict)]
        if isinstance(status, list)
        else []
    )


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

    def ask_status(self) -> dict[str, Any]:
        wanted = self.next_id()
        self.send(_RECEIVER_SPACE, {"type": "GET_STATUS", "requestId": wanted})
        end = time.monotonic() + _ANSWER_SECONDS
        while time.monotonic() < end and (message := self.receive(end)) is not None:
            if message.get("requestId") == wanted:
                if (
                    message.get("type") != "RECEIVER_STATUS"
                ):  # an error is not an answer, least of all "nothing is open"
                    break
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
    try:
        message = json.loads(fields.get(6, b"{}"))
    except RecursionError:
        raise ValueError("broken message") from None
    if not isinstance(message, dict):
        raise ValueError("broken message")
    return {**message, "from": fields.get(2, b"").decode()}
