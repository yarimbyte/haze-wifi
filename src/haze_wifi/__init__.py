"""A QR code that lets a guest join a Wi-Fi network.

:class:`Network` checks a network when it is made, so a code is never drawn for one no phone could join. Everything
happens in memory: this package writes no file and no log, and only :mod:`haze_wifi.tv` opens a network connection. The
code contains the password, so whoever can read the picture or the text can join; keep both out of logs and away from AI
models.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import segno

__all__ = ["InvalidNetwork", "Network"]

# What a user may write for the security, and the name phone cameras read (the ZXing "WIFI:" format): WPA covers the
# personal modes of WPA, WPA2 and WPA3.
_SECURITY = {
    **dict.fromkeys(("wpa", "wpa2", "wpa3", "wpa/wpa2", "wpa2/wpa3"), "WPA"),
    "wep": "WEP",
    **dict.fromkeys(("nopass", "open", "none"), "nopass"),
}
_MAX_NAME_BYTES = 32  # IEEE 802.11
_WPA_PASSPHRASE = re.compile(r"[\x20-\x7e]{8,63}")
_WPA_KEY = re.compile(r"[0-9A-Fa-f]{64}")
_WEP_KEY = re.compile(r"[\x20-\x7e]{5}|[\x20-\x7e]{13}|[0-9A-Fa-f]{10}|[0-9A-Fa-f]{26}")
_ESCAPED = frozenset('\\;,:"')


class InvalidNetwork(ValueError):
    """The network cannot exist. ``reason`` is ``name``, ``password`` or ``security``; the value is never included."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"invalid Wi-Fi {reason}")
        self.reason = reason


@dataclass(frozen=True)
class Network:
    """A Wi-Fi network. Its name and password are left out of ``repr``.

    ``security`` takes WPA, WPA2, WPA3, WEP or open in any case, and is kept as the QR code names it. A trailing line
    break is dropped from the name and the password; nothing else is, because a space can be part of either.
    """

    name: str = field(repr=False)
    password: str = field(default="", repr=False)
    security: str = "WPA"
    hidden: bool = False

    def __post_init__(self) -> None:
        name = self.name.rstrip("\r\n")
        password = self.password.rstrip("\r\n")
        security = _SECURITY.get(self.security.strip().lower())
        if security is None:
            raise InvalidNetwork("security")
        if not name or not name.isprintable() or len(name.encode("utf-8")) > _MAX_NAME_BYTES:
            raise InvalidNetwork("name")
        if not _password_fits(security, password):
            raise InvalidNetwork("password")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "password", password)
        object.__setattr__(self, "security", security)

    def text(self) -> str:
        """What the QR code says. It contains the password."""
        password = f"P:{_escape(self.password)};" if self.password else ""
        hidden = "H:true;" if self.hidden else ""
        return f"WIFI:T:{self.security};S:{_escape(self.name)};{password}{hidden};"

    def png(self, scale: int = 12, border: int = 4) -> bytes:
        """The QR code as a PNG: ``scale`` pixels a module, ``border`` empty modules around it."""
        out = io.BytesIO()
        self._code().save(out, kind="png", scale=scale, border=border)
        return out.getvalue()

    def rows(self, border: int = 4) -> list[list[bool]]:
        """The QR code's modules, row by row, ``True`` for dark: for drawing it on any other surface."""
        return [[bool(module) for module in row] for row in self._code().matrix_iter(border=border)]

    def _code(self) -> segno.QRCode:
        return segno.make_qr(self.text(), error="m")


def _password_fits(security: str, password: str) -> bool:
    if security == "nopass":
        return not password
    if security == "WEP":
        return _WEP_KEY.fullmatch(password) is not None
    return (_WPA_PASSPHRASE.fullmatch(password) or _WPA_KEY.fullmatch(password)) is not None


def _escape(value: str) -> str:
    return "".join(f"\\{char}" if char in _ESCAPED else char for char in value)
