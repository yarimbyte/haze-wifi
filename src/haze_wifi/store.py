"""Where the terminal app keeps the network: the system's own password store, never a file.

The store is chosen here and not by ``keyring``: its own choice can fall back to one that keeps passwords as plain text.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import InvalidNetwork, Network

_SERVICE = "haze-wifi"
_USER = "network"


class StoreUnavailable(Exception):
    """This computer has no password store the app can use, or it refused."""


class StoreMissing(StoreUnavailable):
    """The package is installed without the part that reaches the password store, ``haze-wifi[app]``."""


def _store() -> Any:
    store: Any
    try:
        import keyring  # noqa: F401
    except ImportError:
        raise StoreMissing from None
    try:
        if sys.platform == "win32":
            from keyring.backends import Windows

            backend: Any = Windows.WinVaultKeyring
            store = backend()
            store.persist = "local machine"  # the default follows the user to other computers of a domain
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring

            store = Keyring()
        else:
            from keyring.backends.SecretService import Keyring as SecretService

            store = SecretService()
        _ = store.priority  # raises where the store cannot work
    except Exception:
        raise StoreUnavailable from None
    return store


def check() -> None:
    """Raises :class:`StoreUnavailable` where nothing could be saved, before the user is asked for anything."""
    _store()


def save(network: Network) -> None:
    fields = {
        "name": network.name,
        "password": network.password,
        "security": network.security,
        "hidden": network.hidden,
    }
    store = _store()
    try:
        # Windows' store would keep the password it replaces as a second record.
        if store.get_password(_SERVICE, _USER) is not None:
            store.delete_password(_SERVICE, _USER)
        store.set_password(_SERVICE, _USER, json.dumps(fields))
    except Exception:
        raise StoreUnavailable from None


def load() -> Network | None:
    """The saved network, or ``None`` when there is none or it cannot be read as one."""
    store = _store()
    try:
        saved = store.get_password(_SERVICE, _USER)
    except Exception:
        raise StoreUnavailable from None
    if saved is None:
        return None
    try:
        return Network(**json.loads(saved))
    except (InvalidNetwork, TypeError, ValueError, AttributeError):
        return None


def forget() -> bool:
    """Deletes the saved network. ``False`` when there was none."""
    store = _store()
    try:
        if store.get_password(_SERVICE, _USER) is None:
            return False
        store.delete_password(_SERVICE, _USER)
    except Exception:
        raise StoreUnavailable from None
    return True
