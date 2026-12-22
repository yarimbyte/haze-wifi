import contextlib
import io
import sys
import unittest
from unittest import mock

from haze_wifi import Network, app, store

NETWORK = Network("Guest", "example-pass")


class Terminal(io.StringIO):
    def isatty(self):
        return True


class Vault:
    """The system's password store, in memory."""

    def __init__(self):
        self.saved = {}

    def set_password(self, service, user, value):
        self.saved[service, user] = value

    def get_password(self, service, user):
        return self.saved.get((service, user))

    def delete_password(self, service, user):
        del self.saved[service, user]


class AppTest(unittest.TestCase):
    def setUp(self):
        self.vault = Vault()
        for patch in (
            mock.patch.object(store, "_store", lambda: self.vault),
            mock.patch.dict("os.environ", {"HAZE_WIFI_LANG": "en"}),
            mock.patch("shutil.get_terminal_size", return_value=mock.Mock(columns=120, lines=60)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_app(self, *arguments, answers=(), password="", keyboard=True, screen=True):
        out, err = (Terminal() if screen else io.StringIO()), io.StringIO()
        passwords = iter([password] if isinstance(password, str) else password)
        with (
            mock.patch("sys.stdin", Terminal() if keyboard else io.StringIO()),
            mock.patch("builtins.input", side_effect=list(answers)),
            mock.patch("getpass.getpass", side_effect=lambda prompt: next(passwords)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = app.main(list(arguments))
        return code, out.getvalue() + err.getvalue()

    def test_setup_saves_the_network_and_never_prints_the_password(self):
        code, output = self.run_app("setup", answers=["Guest", "n", "q"], password="example-pass")
        self.assertEqual(code, 0)
        self.assertEqual(store.load(), NETWORK)
        self.assertNotIn("example-pass", output)

    def test_setup_asks_again_after_a_wrong_name_or_password(self):
        code, output = self.run_app("setup", answers=["", "Guest", "y", "q"], password=["short", "example-pass"])
        self.assertEqual(code, 0)
        self.assertEqual(store.load(), Network("Guest", "example-pass", hidden=True))
        self.assertNotIn("short", output)

    def test_an_empty_password_is_an_open_network(self):
        self.run_app("setup", answers=["Cafe", "", "q"])
        self.assertEqual(store.load(), Network("Cafe", security="open"))

    def test_show_draws_the_code_and_clears_it(self):
        store.save(NETWORK)
        code, output = self.run_app(answers=[""])
        self.assertEqual(code, 0)
        self.assertIn(app.draw(NETWORK), output)
        self.assertTrue(output.startswith("\x1b[?1049h"))
        self.assertTrue(output.endswith("\x1b[?1049l"))
        self.assertNotIn("example-pass", output)

    def test_nothing_is_shown_or_asked_outside_a_terminal(self):
        store.save(NETWORK)
        for command in ("show", "setup"):
            for ends in ({"keyboard": False}, {"screen": False}):
                with self.subTest(command, **ends):
                    code, output = self.run_app(command, **ends)
                    self.assertEqual(code, 1)
                    self.assertIn("only shown in a terminal", output)
                    self.assertNotIn("▀", output)

    def test_show_without_a_network_names_the_setup(self):
        code, output = self.run_app()
        self.assertEqual(code, 1)
        self.assertIn("haze-wifi setup", output)

    def test_a_small_window_is_told_what_it_needs(self):
        store.save(NETWORK)
        with mock.patch("shutil.get_terminal_size", return_value=mock.Mock(columns=30, lines=60)):
            code, output = self.run_app()
        self.assertEqual(code, 1)
        self.assertNotIn("▀", output)

    def test_a_damaged_record_counts_as_none(self):
        for saved in ("{", "[]", '"x"', '{"name": 1}', '{"name": "Guest", "password": "short"}', '{"other": 1}'):
            self.vault.saved["haze-wifi", "network"] = saved
            with self.subTest(saved):
                self.assertIsNone(store.load())

    def test_forget(self):
        store.save(NETWORK)
        self.assertEqual(self.run_app("forget")[0], 0)
        self.assertIsNone(store.load())
        self.assertIn("no saved network", self.run_app("forget")[1])

    def test_a_refusing_store_is_an_error_without_details(self):
        self.vault.set_password = mock.Mock(side_effect=OSError("example-pass"))
        code, output = self.run_app("setup", answers=["Guest", "n"], password="example-pass")
        self.assertEqual(code, 1)
        self.assertNotIn("example-pass", output)

    def test_turkish_text_does_not_break_an_output_without_its_letters(self):
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="ascii")
        with mock.patch.dict("os.environ", {"HAZE_WIFI_LANG": "tr"}), contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["forget"]), 0)
            out.flush()
        self.assertIn(b"yoktu", raw.getvalue())

    def test_setup_asks_nothing_when_nothing_could_be_saved(self):
        for error, text in ((store.StoreUnavailable, "could not be used"), (store.StoreMissing, "haze-wifi[app]")):
            with self.subTest(text), mock.patch.object(store, "_store", side_effect=error):
                code, output = self.run_app("setup")
                self.assertEqual(code, 1)
                self.assertIn(text, output)

    def test_leaving_with_ctrl_c_is_quiet_in_a_window_of_its_own(self):
        with mock.patch.object(app, "_own_window", return_value=True):
            self.assertEqual(self.run_app(answers=[KeyboardInterrupt])[0], 130)

    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(app._ENGLISH.keys(), app._TURKISH.keys())
        with mock.patch.dict("os.environ", {"HAZE_WIFI_LANG": "tr_TR"}):
            self.assertIs(app._texts(), app._TURKISH)


@unittest.skipUnless(sys.platform in ("win32", "darwin"), "a Linux test machine has no password store")
class SystemStoreTest(unittest.TestCase):
    """The computer's real password store, under a name of its own: the user's saved network is not touched."""

    def setUp(self):
        patch = mock.patch.object(store, "_SERVICE", "haze-wifi-test")
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(store.forget)

    def test_a_network_is_saved_replaced_and_forgotten(self):
        store.save(Network("Guest", "older-example"))
        store.save(NETWORK)
        self.assertEqual(store.load(), NETWORK)
        self.assertIsNone(store._store().get_password("network@haze-wifi-test", "network"))
        self.assertTrue(store.forget())
        self.assertIsNone(store.load())

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_the_record_stays_on_this_computer(self):
        from win32ctypes.pywin32 import win32cred

        store.save(NETWORK)
        record = win32cred.CredRead("haze-wifi-test", win32cred.CRED_TYPE_GENERIC)
        self.assertEqual(record["Persist"], win32cred.CRED_PERSIST_LOCAL_MACHINE)


if __name__ == "__main__":
    unittest.main()
