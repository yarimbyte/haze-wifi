"""The terminal app: ``setup`` asks for the network once, ``show`` draws its code, ``tv`` puts it on a TV, ``forget``
deletes the network."""

from __future__ import annotations

import argparse
import getpass
import io
import locale
import os
import shutil
import signal
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from importlib.metadata import version

from . import InvalidNetwork, Network, store
from .tv import TV, TVError, at, find, showing

_ENGLISH = {
    "intro": "Set up the Wi-Fi your guests will join.\nThe password stays in this computer's own password store.\n",
    "name": "Network name: ",
    "password": "Password (hidden while you type, empty for an open network): ",
    "hidden": "Is the network name hidden? [y/N] ",
    "bad_name": "A network name has 1 to 32 characters. Try again.",
    "bad_password": "A Wi-Fi password has 8 to 63 letters, digits or symbols, without accented letters. Try again.",
    "saved": "Saved.",
    "see": "Press Enter to see the code, or type q to quit: ",
    "scan": "Scan with your phone's camera to join: {name}",
    "close": "Press Enter to clear the code.",
    "none": "No network is saved yet. Run {setup} first.",
    "small": "The window is too small: the code needs {columns} columns and {lines} lines. Enlarge it and try again.",
    "no_terminal": "The code contains the Wi-Fi password, so it is only shown in a terminal window.",
    "no_store": "This computer's password store could not be used, so nothing was saved or read.",
    "no_app": 'The terminal app is not installed. Install the package as "haze-wifi[app]".',
    "tv_terminal": "Run this in a terminal window: it waits for Enter to take the code down.",
    "tv_search": "Looking for your TV...",
    "tv_none": "No TV with Google TV, Android TV or Chromecast was found. Turn the TV on and press Enter to look\n"
    "again, type its IP address, or type q to quit: ",
    "tv_which": "Which TV? Type its number: ",
    "tv_open": "{app} is open on {tv}. The code will close it. Press Enter to go on, or type q to quit: ",
    "tv_sending": "Sending the code to {tv}. This can take half a minute.",
    "tv_shown": "The code for {name} is on {tv}. It goes away by itself after 10 minutes.",
    "tv_close": "Press Enter to take it down now.",
    "tv_closed": "The code is off the TV.",
    "tv_unsure": "{tv} did not confirm that the code is gone. Look at the TV and close it there with the remote.",
    "tv_unreachable": "{tv} did not answer. Check that it is on and on the same network as this computer.",
    "tv_refused": "{tv} did not show the code. Close the app that is open on it and try again.",
    "forgotten": "The saved network is deleted.",
    "nothing": "There was no saved network.",
    "leave": "Press Enter to close this window.",
}
_TURKISH = {
    "intro": "Misafirlerin bağlanacağı Wi-Fi ağını ayarlayın.\nŞifre bu bilgisayarın kendi şifre kasasında kalır.\n",
    "name": "Ağ adı: ",
    "password": "Şifre (yazarken görünmez, şifresiz ağda boş bırakın): ",
    "hidden": "Ağ adı gizli mi? [e/H] ",
    "bad_name": "Ağ adı 1 ile 32 karakter arasında olur. Tekrar deneyin.",
    "bad_password": "Wi-Fi şifresi 8 ile 63 karakter arasındadır, Türkçe harf içermez. Tekrar deneyin.",
    "saved": "Kaydedildi.",
    "see": "Kodu görmek için Enter'a basın, çıkmak için q yazın: ",
    "scan": "Bağlanmak için telefonun kamerasıyla okutun: {name}",
    "close": "Kodu silmek için Enter'a basın.",
    "none": "Kayıtlı ağ yok. Önce {setup} çalıştırın.",
    "small": "Pencere kod için küçük: {columns} sütun ve {lines} satır gerekiyor. Büyütüp tekrar deneyin.",
    "no_terminal": "Kodun içinde Wi-Fi şifresi var, bu yüzden yalnızca terminal penceresinde gösterilir.",
    "no_store": "Bu bilgisayarın şifre kasası kullanılamadı, hiçbir şey kaydedilmedi ya da okunmadı.",
    "no_app": 'Terminal uygulaması kurulu değil. Paketi "haze-wifi[app]" olarak kurun.',
    "tv_terminal": "Bunu terminal penceresinde çalıştırın: kodu kaldırmak için Enter'ı bekler.",
    "tv_search": "Televizyonunuz aranıyor...",
    "tv_none": "Google TV, Android TV ya da Chromecast'li televizyon bulunamadı. Televizyonu açıp yeniden aramak için\n"
    "Enter'a basın, IP adresini yazın ya da çıkmak için q yazın: ",
    "tv_which": "Hangi televizyon? Numarasını yazın: ",
    "tv_open": "{tv} ekranında {app} açık. Kod gelince kapanır. Devam için Enter'a basın, çıkmak için q yazın: ",
    "tv_sending": "Kod gönderiliyor: {tv}. Yarım dakika sürebilir.",
    "tv_shown": "{name} ağının kodu ekranda: {tv}. 10 dakika sonra kendiliğinden kalkar.",
    "tv_close": "Hemen kaldırmak için Enter'a basın.",
    "tv_closed": "Kod televizyondan kalktı.",
    "tv_unsure": "Kodun kalktığı doğrulanamadı: {tv}. Televizyona bakın, kod duruyorsa kumandayla kapatın.",
    "tv_unreachable": "{tv} cevap vermedi. Açık olduğuna ve bu bilgisayarla aynı ağda olduğuna bakın.",
    "tv_refused": "{tv} kodu göstermedi. Üzerinde açık olan uygulamayı kapatıp tekrar deneyin.",
    "forgotten": "Kayıtlı ağ silindi.",
    "nothing": "Kayıtlı ağ yoktu.",
    "leave": "Pencereyi kapatmak için Enter'a basın.",
}


def _texts() -> dict[str, str]:
    language = os.environ.get("HAZE_WIFI_LANG") or os.environ.get("LANG") or ""
    if not language:
        try:
            locale.setlocale(locale.LC_CTYPE, "")
            language = locale.getlocale()[0] or ""
        except (locale.Error, ValueError):
            language = ""
    return _TURKISH if language.lower().startswith(("tr", "turkish")) else _ENGLISH


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _setup_name() -> str:
    return "HazeWifiSetup.exe" if _frozen() and sys.platform == "win32" else "haze-wifi setup"


def draw(network: Network) -> str:
    """The code for a terminal: two rows of modules a line, in fixed colours, so it scans in light and dark themes."""
    rows = network.rows()
    if len(rows) % 2:
        rows.append([False] * len(rows[0]))
    colour = {True: 16, False: 231}  # black and white of the fixed palette; a theme can change the first 16
    lines = []
    for upper, lower in zip(rows[::2], rows[1::2], strict=True):
        cells = (f"\x1b[38;5;{colour[a]};48;5;{colour[b]}m▀" for a, b in zip(upper, lower, strict=True))
        lines.append("".join(cells) + "\x1b[0m")
    return "\n".join(lines)


def _prepare_console() -> None:
    """Lets an older Windows console understand the colours; every other terminal already does."""
    if sys.platform != "win32":
        return
    import ctypes

    kernel = ctypes.windll.kernel32
    handle = kernel.GetStdHandle(-11)
    mode = ctypes.c_uint32()
    if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel.SetConsoleMode(handle, mode.value | 0x0004)


def _own_window() -> bool:
    """Whether the program was started by a double click: then its window closes with it."""
    if sys.platform != "win32" or not _frozen():
        return False
    import ctypes

    # A one-file program is two processes, its starter and itself; a shell would be a third.
    processes: int = ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint32 * 4)(), 4)
    return 0 < processes <= 2


def show(texts: dict[str, str]) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(texts["no_terminal"], file=sys.stderr)
        return 1
    network = store.load()
    if network is None:
        print(texts["none"].format(setup=_setup_name()))
        return 1
    code = draw(network)
    columns, lines = len(network.rows()[0]), code.count("\n") + 4
    window = shutil.get_terminal_size()
    if window.columns < columns or window.lines < lines:
        print(texts["small"].format(columns=columns, lines=lines))
        return 1
    _prepare_console()
    # The second screen of the terminal: closing it leaves neither the code nor a copy in the scroll history.
    sys.stdout.write("\x1b[?1049h\x1b[2J\x1b[H")
    try:
        print(code)
        print(texts["scan"].format(name=network.name))
        input(texts["close"])
    finally:
        sys.stdout.write("\x1b[2J\x1b[?1049l")
        sys.stdout.flush()
    return 0


def _choose_tv(texts: dict[str, str]) -> TV | None:
    print(texts["tv_search"])
    found = find()
    while not found:
        answer = input(texts["tv_none"]).strip()
        if answer.lower() == "q":
            return None
        if answer:
            tv = at(answer)
            found = [tv] if tv else []
        else:
            print(texts["tv_search"])
            found = find()
    if len(found) == 1:
        return found[0]
    for number, tv in enumerate(found, 1):
        print(f"{number}. {tv.name} ({tv.address})")
    while True:
        answer = input(texts["tv_which"]).strip()
        if answer.isdecimal() and 0 < int(answer) <= len(found):
            return found[int(answer) - 1]


@contextmanager
def _when_closed(take_down: Callable[[], None]) -> Iterator[None]:
    """Calls ``take_down`` when the user closes the window: the program ends then without another word."""
    if sys.platform != "win32":

        def leave(*_: object) -> None:
            raise KeyboardInterrupt

        before = {name: signal.signal(name, leave) for name in (signal.SIGHUP, signal.SIGTERM)}
        try:
            yield
        finally:
            for name, handler in before.items():
                signal.signal(name, handler)
        return
    import ctypes

    def closing(event: int) -> int:
        if event < 2:  # Ctrl+C and Ctrl+Break are Python's
            return 0
        take_down()
        return 1

    handler = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32)(closing)
    kernel = ctypes.windll.kernel32
    kernel.SetConsoleCtrlHandler(handler, True)
    try:
        yield
    finally:
        kernel.SetConsoleCtrlHandler(handler, False)


def _put_on(texts: dict[str, str], network: Network, tv: TV, interrupt: bool) -> None:
    print(texts["tv_sending"].format(tv=tv.name))
    shown = showing(network, tv, seconds=600, interrupt=interrupt)
    try:
        # Outermost, so that closing the window also works while the code is on its way or being taken down.
        with _when_closed(shown.close), shown:
            print(texts["tv_shown"].format(name=network.name, tv=tv.name))
            input(texts["tv_close"])
    finally:
        if shown.removed is False:
            print(texts["tv_unsure"].format(tv=tv.name))
    if shown.removed:
        print(texts["tv_closed"])


def show_on_tv(texts: dict[str, str]) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(texts["tv_terminal"], file=sys.stderr)
        return 1
    network = store.load()
    if network is None:
        print(texts["none"].format(setup=_setup_name()))
        return 1
    tv = _choose_tv(texts)
    if tv is None:
        return 0
    try:
        try:
            _put_on(texts, network, tv, interrupt=False)
        except TVError as error:
            if error.reason != "busy":
                raise
            if input(texts["tv_open"].format(app=error.app, tv=tv.name)).strip().lower() == "q":
                return 0
            _put_on(texts, network, tv, interrupt=True)
    except TVError as error:
        print(texts["tv_refused" if error.reason == "refused" else "tv_unreachable"].format(tv=tv.name))
        return 1
    return 0


def _ask(texts: dict[str, str]) -> Network:
    while True:
        name = input(texts["name"])
        try:
            Network(name, security="open")
        except InvalidNetwork:
            print(texts["bad_name"])
            continue
        break
    while True:
        password = getpass.getpass(texts["password"])
        try:
            network = Network(name, password, "WPA" if password else "open")
        except InvalidNetwork:
            print(texts["bad_password"])
            continue
        break
    hidden = input(texts["hidden"]).strip().lower() in ("y", "yes", "e", "evet")
    return Network(network.name, network.password, network.security, hidden)


def setup(texts: dict[str, str]) -> int:
    # Without a terminal the password would be read from, or echoed to, wherever the input comes from.
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(texts["no_terminal"], file=sys.stderr)
        return 1
    store.check()
    print(texts["intro"])
    store.save(_ask(texts))
    print(texts["saved"])
    if input(texts["see"]).strip().lower() == "q":
        return 0
    return show(texts)


def forget(texts: dict[str, str]) -> int:
    print(texts["forgotten"] if store.forget() else texts["nothing"])
    return 0


_COMMANDS = {"show": show, "tv": show_on_tv, "setup": setup, "forget": forget}


def _run(command: str, texts: dict[str, str]) -> int:
    try:
        return _COMMANDS[command](texts)
    except store.StoreMissing:
        print(texts["no_app"], file=sys.stderr)
    except store.StoreUnavailable:
        print(texts["no_store"], file=sys.stderr)
    return 1


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="haze-wifi", description="Shows a QR code on your computer or TV that lets a guest join your Wi-Fi."
    )
    parser.add_argument("command", nargs="?", choices=tuple(_COMMANDS), default="show", help="default: show")
    parser.add_argument("--version", action="version", version=version("haze-wifi"))
    command = parser.parse_args(arguments).command
    for stream in (sys.stdout, sys.stderr):
        # Output that goes to another program can have an encoding without the Turkish letters.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    texts = _texts()
    try:
        code = _run(command, texts)
        if _own_window() and (code or command not in ("show", "tv")):
            input(texts["leave"])
    except (KeyboardInterrupt, EOFError):
        print()
        return 130
    return code


def setup_main() -> int:
    return main(["setup"])


def tv_main() -> int:
    return main(["tv"])
