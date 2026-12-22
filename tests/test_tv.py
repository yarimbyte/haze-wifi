import base64
import contextlib
import http.client
import http.server
import json
import socket
import threading
import time
import unittest
from unittest import mock

from haze_wifi import Network, tv

NETWORK = Network("Guest", "example-pass")
HOME = tv.TV("Living room", "127.0.0.1")
YOUTUBE = {"appId": "233637DE", "displayName": "YouTube", "sessionId": "y", "transportId": "y"}
IDLE = {"appId": "E8C28D3C", "displayName": "Backdrop", "sessionId": "b", "transportId": "b", "isIdleScreen": True}


class Plain:
    """Stands in for the encryption: the messages are the same without it."""

    def wrap_socket(self, sock):
        return sock


class FakeTV:
    """A TV that speaks the Cast protocol on this computer, with the answers measured on a real one."""

    def __init__(self, app=None, launch=True, load="PAUSED", closing=0, deaf=0):
        self.app, self.launch, self.load = app, launch, load
        self.closing, self.deaf = closing, deaf  # how many launches fail and how many pictures get no answer
        self.seen, self.sockets = [], []
        self.pong = threading.Event()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def types(self):
        return [message["type"] for message in self.seen]

    def _accept(self):
        with contextlib.suppress(OSError):
            while True:
                sock, _ = self.server.accept()
                self.sockets.append(sock)
                threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def close(self):
        for sock in (self.server, *self.sockets):
            sock.close()

    def tell(self, space, payload, source="receiver-0"):
        raw = tv._pack(source, "sender-0", space, json.dumps(payload))
        for part in (raw[:3], raw[3:9], raw[9:]):  # a message seldom arrives in one piece
            self.sockets[-1].sendall(part)

    def status(self, request=0):
        apps = [self.app] if self.app else []
        self.tell(
            tv._RECEIVER_SPACE, {"type": "RECEIVER_STATUS", "requestId": request, "status": {"applications": apps}}
        )

    def _serve(self, sock):
        data = b""
        with contextlib.suppress(OSError):
            while more := sock.recv(65536):
                data += more
                while len(data) >= 4 and len(data) >= 4 + int.from_bytes(data[:4], "big"):
                    size = 4 + int.from_bytes(data[:4], "big")
                    self._answer(tv._unpack(data[4:size]))
                    data = data[size:]

    def _answer(self, message):
        self.seen.append(message)
        kind, request = message["type"], message.get("requestId")
        if kind == "GET_STATUS":
            self.tell(tv._HEARTBEAT, {"type": "PING"})
            self.status(request)
        elif kind == "PONG":
            self.pong.set()
        elif kind == "LAUNCH":
            self.tell(
                tv._RECEIVER_SPACE, {"type": "LAUNCH_STATUS", "launchRequestId": request, "status": "USER_ALLOWED"}
            )
            self.status()  # the app that is still there
            if self.closing:
                self.closing -= 1
                self.tell(tv._RECEIVER_SPACE, {"type": "LAUNCH_ERROR", "requestId": request, "reason": "SYSTEM_ERROR"})
            elif self.launch:
                self.app = {"appId": message["appId"], "displayName": "Receiver", "sessionId": "s", "transportId": "t"}
                self.status(request)
            else:
                self.tell(tv._RECEIVER_SPACE, {"type": "LAUNCH_ERROR", "requestId": request, "reason": "NOT_FOUND"})
        elif kind == "LOAD":
            if self.deaf:
                self.deaf -= 1
            elif self.load:
                self.tell(tv._MEDIA, {"type": "MEDIA_STATUS", "status": [{"playerState": "IDLE"}]}, "t")
                self.tell(tv._MEDIA, {"type": "MEDIA_STATUS", "status": [{"playerState": self.load}]}, "t")
            else:
                self.tell(tv._MEDIA, {"type": "LOAD_FAILED", "requestId": request}, "t")
        elif kind == "STOP" and self.app and self.app["sessionId"] == message["sessionId"]:
            self.app = None
            self.status(request)


class ShowingTest(unittest.TestCase):
    def fake(self, **options):
        fake = FakeTV(**options)
        self.addCleanup(fake.close)
        for name, value in (("_CAST_PORT", fake.port), ("_tls", Plain)):
            patch = mock.patch.object(tv, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        return fake

    def refused(self, reason, **options):
        with self.assertRaises(tv.TVError) as caught, tv.showing(NETWORK, HOME, **options):
            self.fail("the code counts as shown")
        self.assertEqual(caught.exception.reason, reason)
        self.assertNotIn("example-pass", str(caught.exception))
        return caught.exception

    def test_the_code_is_shown_and_taken_down(self):
        fake = self.fake(app=IDLE)
        with tv.showing(NETWORK, HOME) as shown:
            self.assertEqual(fake.app["sessionId"], "s")
            self.assertFalse(shown.ended.is_set())
            self.assertTrue(fake.pong.wait(5))
        self.assertIsNone(fake.app)
        self.assertTrue(shown.ended.is_set())
        media = next(message for message in fake.seen if message["type"] == "LOAD")["media"]
        start, picture = media["contentId"].split(",")
        self.assertEqual(start, "data:image/png;base64")
        self.assertEqual(base64.b64decode(picture), NETWORK.png(scale=tv._SCREEN_PIXELS // len(NETWORK.rows())))

    def test_an_error_in_the_block_takes_the_code_down(self):
        fake = self.fake()
        with self.assertRaises(KeyboardInterrupt), tv.showing(NETWORK, HOME):
            raise KeyboardInterrupt
        self.assertIsNone(fake.app)

    def test_the_code_goes_away_by_itself(self):
        fake = self.fake()
        with tv.showing(NETWORK, HOME, seconds=0.3) as shown:
            self.assertTrue(shown.ended.wait(5))
            self.assertIsNone(fake.app)

    def test_an_open_app_is_closed_only_on_request(self):
        fake = self.fake(app=YOUTUBE)
        self.assertEqual(self.refused("busy").app, "YouTube")
        self.assertEqual(fake.app, YOUTUBE)
        self.assertNotIn("LAUNCH", fake.types())
        with tv.showing(NETWORK, HOME, interrupt=True):
            self.assertEqual(fake.app["sessionId"], "s")

    def test_an_app_opened_in_the_meantime_is_left_alone(self):
        fake = self.fake()
        with tv.showing(NETWORK, HOME) as shown:
            fake.app = YOUTUBE
            fake.status()
            self.assertTrue(shown.ended.wait(5))
        self.assertEqual(fake.app, YOUTUBE)
        self.assertNotIn("STOP", fake.types())

    def test_a_tv_that_is_still_closing_an_app_is_asked_again(self):
        fake = self.fake(closing=1)
        with tv.showing(NETWORK, HOME):
            self.assertEqual(fake.types().count("LAUNCH"), 2)

    def test_an_app_that_missed_the_picture_gets_it_again(self):
        fake = self.fake(deaf=1)
        with mock.patch.object(tv, "_AGAIN_SECONDS", 0.2), tv.showing(NETWORK, HOME):
            self.assertEqual(fake.types().count("LOAD"), 2)

    def test_a_tv_that_refuses(self):
        fake = self.fake(launch=False)
        self.refused("refused")
        fake.launch, fake.load = True, None
        self.refused("refused")
        time.sleep(0.2)
        self.assertIsNone(fake.app)

    def test_a_tv_that_is_silent_or_gone(self):
        fake = self.fake()
        with mock.patch.object(tv, "_ANSWER_SECONDS", 0.2), mock.patch.object(fake, "_answer"):
            self.refused("unreachable")
        fake.close()
        self.refused("unreachable")

    def test_a_tv_switched_off_while_the_code_is_up(self):
        fake = self.fake()
        with tv.showing(NETWORK, HOME) as shown:
            fake.sockets[-1].shutdown(socket.SHUT_RDWR)
            self.assertTrue(shown.ended.wait(5))

    def test_a_broken_message_is_an_error(self):
        whole = tv._pack("a", "b", "c", '{"type": "X"}')[4:]
        self.assertEqual(tv._unpack(whole), {"type": "X", "from": "a"})
        for body in (whole[:-1], b"\xff" * 12, b"\x0d1234", tv._pack("a", "b", "c", "[]")[4:]):
            with self.subTest(body), self.assertRaises(ValueError):
                tv._unpack(body)

    def test_a_long_message_survives(self):
        text = json.dumps({"type": "X", "data": "x" * 70000})
        self.assertEqual(len(tv._unpack(tv._pack("a", "b", "c", text)[4:])["data"]), 70000)


class FindTest(unittest.TestCase):
    def info(self, answer):
        class Info(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *_):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Info)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        fake = FakeTV()
        self.addCleanup(fake.close)
        return (
            mock.patch.object(tv, "_CAST_PORT", fake.port),
            mock.patch.object(tv, "_INFO_PORT", server.server_port),
            mock.patch.object(
                http.client, "HTTPSConnection", lambda *a, context, **k: http.client.HTTPConnection(*a, **k)
            ),
        )

    def look(self, answer):
        with contextlib.ExitStack() as stack:
            for patch in self.info(answer):
                stack.enter_context(patch)
            stack.enter_context(mock.patch.object(tv, "_answering", return_value={"127.0.0.1"}))
            stack.enter_context(mock.patch.object(tv, "_neighbours", return_value={"127.0.0.1"}))
            return tv.find()

    def test_a_tv_is_found_once_by_its_name(self):
        self.assertEqual(self.look(b'{"name": "Living room"}'), [HOME])

    def test_a_speaker_is_left_out(self):
        self.assertEqual(self.look(b'{"name": "S", "device_info": {"capabilities": {"display_supported": false}}}'), [])

    def test_a_name_cannot_steer_the_terminal(self):
        self.assertEqual(self.look(b'{"name": "\\u001b[2JTV\\n"}')[0].name, "[2JTV")

    def test_a_tv_without_a_readable_name_is_kept(self):
        for answer in (b"<html>", b"[]", b"{}"):
            with self.subTest(answer):
                self.assertEqual(self.look(answer), [tv.TV("127.0.0.1", "127.0.0.1")])

    def test_what_is_not_a_tv(self):
        for address in ("127.0.0.1", "not an address", "8.8.8.8", ""):
            with self.subTest(address), mock.patch.object(tv, "_CAST_PORT", 1):
                self.assertIsNone(tv.at(address))

    def test_the_neighbour_table(self):
        table = (
            b"Interface: 192.168.50.2 --- 0x9\r\n  192.168.50.7   02-00-00-00-00-07   dynamic\r\n"
            b"  192.168.50.255 ff-ff-ff-ff-ff-ff static\r\n  224.0.0.251 01-00-5e-00-00-fb static\r\n"
            b"? (192.168.50.8) at 2:0:0:0:0:8 on en0 ifscope [ethernet]\n  8.8.8.8 x\r\n"
        )
        with (
            mock.patch.object(tv, "Path", return_value=mock.Mock(exists=lambda: False)),
            mock.patch("subprocess.run", return_value=mock.Mock(stdout=table)),
        ):
            self.assertEqual(tv._neighbours(), {"192.168.50.2", "192.168.50.7", "192.168.50.8"})

    def test_looking_works_on_this_computer(self):
        self.assertIsInstance(tv._answering(0.2) | tv._neighbours(), set)


if __name__ == "__main__":
    unittest.main()
