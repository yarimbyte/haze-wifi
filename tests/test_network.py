import unittest

from haze_wifi import InvalidNetwork, Network

NAME, PASSWORD = "Guest", "example-pass"


class NetworkTest(unittest.TestCase):
    def test_text(self):
        cases = [
            (Network(NAME, PASSWORD), "WIFI:T:WPA;S:Guest;P:example-pass;;"),
            (Network('a;b,c:d"e\\f', 'p;w,d:"\\x'), 'WIFI:T:WPA;S:a\\;b\\,c\\:d\\"e\\\\f;P:p\\;w\\,d\\:\\"\\\\x;;'),
            (Network("Açık Ağ", security="open"), "WIFI:T:nopass;S:Açık Ağ;;"),
            (Network("Old", "abcde", "WEP"), "WIFI:T:WEP;S:Old;P:abcde;;"),
            (Network(NAME, PASSWORD, hidden=True), "WIFI:T:WPA;S:Guest;P:example-pass;H:true;;"),
        ]
        for network, text in cases:
            with self.subTest(text):
                self.assertEqual(network.text(), text)

    def test_what_is_accepted(self):
        for security in ("WPA", "wpa2", " WPA3 ", "WPA2/WPA3"):
            self.assertEqual(Network(NAME, PASSWORD, security).security, "WPA")
        self.assertEqual(Network("Guest\r\n", "example-pass\n"), Network(NAME, PASSWORD))
        self.assertEqual(Network(" Guest ", " example "), Network(" Guest ", " example "))
        Network("ğ" * 16, "a" * 64)
        Network(NAME, "0123456789", "wep")

    def test_what_is_refused(self):
        cases = [
            (("", PASSWORD), "name"),
            (("x" * 33, PASSWORD), "name"),
            (("ğ" * 17, PASSWORD), "name"),
            (("a\tb", PASSWORD), "name"),
            ((NAME, "short"), "password"),
            ((NAME, "g" * 64), "password"),
            ((NAME, "şifreşifre"), "password"),
            ((NAME, ""), "password"),
            ((NAME, PASSWORD, "open"), "password"),
            ((NAME, "abcdef", "WEP"), "password"),
            ((NAME, PASSWORD, "WPA4"), "security"),
        ]
        for fields, reason in cases:
            with self.subTest(reason=reason, fields=fields), self.assertRaises(InvalidNetwork) as caught:
                Network(*fields)
            self.assertEqual(caught.exception.reason, reason)

    def test_name_and_password_stay_out_of_repr_and_errors(self):
        shown = repr(Network("Secretname", PASSWORD))
        self.assertNotIn("Secretname", shown)
        self.assertNotIn(PASSWORD, shown)
        with self.assertRaises(InvalidNetwork) as caught:
            Network("Secretname", "tiny")
        self.assertNotIn("tiny", repr(caught.exception))
        self.assertNotIn("Secretname", repr(caught.exception))

    def test_png_and_rows_have_the_border(self):
        network = Network(NAME, PASSWORD)
        self.assertTrue(network.png().startswith(b"\x89PNG"))
        rows = network.rows(border=4)
        self.assertEqual(len(rows), len(rows[0]))
        self.assertFalse(any(any(row) for row in rows[:4]))
        self.assertTrue(all(rows[4][4:11]))  # the top edge of the first corner square


if __name__ == "__main__":
    unittest.main()
