#!/usr/bin/env python3
"""End-to-end tests over a real TCP socket.

Exercises the same path a phone takes: connect, sign, send, read the reply.
"""

import io as _io
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image

from inky_net import commands, protocol, server
from inky_net.hardware import FakePanel, FakePower


def jpeg(colour=(10, 20, 30), size=(600, 448)):
    buf = _io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


SECRET = "TESTSECRETTESTSECRETTESTSECRET"


class Client:
    """Minimal client, standing in for the Android app."""

    def __init__(self, port, secret=SECRET):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.stream = self.sock.makefile("rwb", buffering=0)
        self.secret = secret

    def call(self, cmd, args=None, payload=b"", sign=True):
        header, body = protocol.build_request(
            cmd, args, payload, secret=self.secret if sign else None)
        self.stream.write(protocol.encode(header, body))
        self.stream.flush()
        return protocol.decode(self.stream)

    def send_raw(self, raw):
        self.stream.write(raw)
        self.stream.flush()
        return protocol.decode(self.stream)

    def close(self):
        try:
            self.stream.close()
            self.sock.close()
        except OSError:
            pass


class ServerTestCase(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, "img"), exist_ok=True)
        for asset in ("no_image.jpg", "redC.jpg", "blackC.jpg", "whiteC.jpg"):
            with open(os.path.join(self.home, "img", asset), "wb") as handle:
                handle.write(jpeg())
        self.panel = FakePanel(self.home)
        self.power = FakePower(self.home)
        self.ctx = commands.Context(self.home, panel=self.panel, power=self.power)

        self.awakenings = []
        self.server = server.WifiServer(
            self.ctx, SECRET, port=0, host="127.0.0.1",
            on_activity=lambda: self.awakenings.append(1))
        # Bind first so we can learn the ephemeral port, then let the accept
        # loop adopt the socket that is already listening.
        self.server.sock = self.server._listen()
        self.port = self.server.sock.getsockname()[1]
        self.server.start()

    def tearDown(self):
        self.server.stop()
        shutil.rmtree(self.home, ignore_errors=True)


class TestHappyPath(ServerTestCase):

    def test_ping_needs_no_signature(self):
        c = Client(self.port)
        header, _ = c.call("ping", sign=False)
        self.assertTrue(header["ok"])
        c.close()

    def test_status_over_the_socket(self):
        c = Client(self.port)
        header, _ = c.call("status.get")
        self.assertTrue(header["ok"], header)
        self.assertIn("photos", header["result"])
        c.close()

    def test_upload_then_list_then_fetch_thumbnail(self):
        c = Client(self.port)
        header, _ = c.call("photo.add", {"name": "beach.jpg"}, jpeg((200, 180, 90)))
        self.assertTrue(header["ok"], header)
        stored = header["result"]["name"]

        header, _ = c.call("photo.list")
        self.assertEqual(header["result"]["count"], 1)

        header, payload = c.call("photo.thumb", {"name": stored})
        self.assertTrue(header["ok"])
        with Image.open(_io.BytesIO(payload)) as img:
            self.assertLessEqual(img.width, 240)
        c.close()

    def test_many_commands_on_one_connection(self):
        c = Client(self.port)
        for i in range(5):
            header, _ = c.call("photo.add", {"name": "p%d.jpg" % i}, jpeg((i * 40, 0, 0)))
            self.assertTrue(header["ok"], header)
        header, _ = c.call("photo.list")
        self.assertEqual(header["result"]["count"], 5)
        c.close()

    def test_reorder_and_show_round_trip(self):
        c = Client(self.port)
        names = []
        for i in range(3):
            header, _ = c.call("photo.add", {"name": "p%d.jpg" % i}, jpeg((i * 60, 0, 0)))
            names.append(header["result"]["name"])
        wanted = [names[2], names[0], names[1]]
        header, _ = c.call("photo.reorder", {"names": wanted})
        self.assertEqual(header["result"]["order"], wanted)

        header, _ = c.call("photo.show", {"name": names[1]})
        self.assertEqual(header["result"]["current"], names[1])
        self.assertTrue(self.panel.shown[-1].endswith(names[1]))
        c.close()

    def test_activity_pushes_back_the_shutdown(self):
        """Every authenticated call must keep the frame from sleeping mid-use."""
        c = Client(self.port)
        c.call("status.get")
        c.call("photo.list")
        self.assertGreaterEqual(len(self.awakenings), 2)
        c.close()

    def test_ping_does_not_count_as_activity(self):
        c = Client(self.port)
        c.call("ping", sign=False)
        self.assertEqual(len(self.awakenings), 0)
        c.close()


class TestSecurity(ServerTestCase):

    def test_unsigned_command_is_refused(self):
        c = Client(self.port)
        header, _ = c.call("power.reboot", sign=False)
        self.assertFalse(header["ok"])
        self.assertIn("authentication", header["error"]["message"])
        self.assertEqual(self.power.calls, [])
        c.close()

    def test_wrong_secret_is_refused(self):
        c = Client(self.port, secret="WRONGWRONGWRONGWRONG")
        header, _ = c.call("power.reboot")
        self.assertFalse(header["ok"])
        self.assertEqual(self.power.calls, [])
        c.close()

    def test_replayed_request_is_refused(self):
        """Capture a valid reboot and send it twice; the second must fail."""
        header, body = protocol.build_request("power.reboot", secret=SECRET)
        raw = protocol.encode(header, body)

        c1 = Client(self.port)
        first, _ = c1.send_raw(raw)
        self.assertTrue(first["ok"])
        c1.close()

        c2 = Client(self.port)
        second, _ = c2.send_raw(raw)
        self.assertFalse(second["ok"])
        c2.close()
        self.assertEqual(self.power.calls.count(("reboot",)), 1)

    def test_tampered_command_is_refused(self):
        c = Client(self.port)
        header, body = protocol.build_request("photo.list", secret=SECRET)
        header["cmd"] = "power.shutdown"
        c.stream.write(protocol.encode(header, body))
        c.stream.flush()
        got, _ = protocol.decode(c.stream)
        self.assertFalse(got["ok"])
        self.assertEqual(self.power.calls, [])
        c.close()

    def test_garbage_does_not_kill_the_server(self):
        bad = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        bad.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        bad.close()
        c = Client(self.port)
        header, _ = c.call("status.get")
        self.assertTrue(header["ok"])
        c.close()

    def test_abrupt_disconnect_does_not_kill_the_server(self):
        rude = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        rude.sendall(b'{"v":1,"cmd":"status.get","bytes":500}\n')
        rude.close()
        c = Client(self.port)
        header, _ = c.call("status.get")
        self.assertTrue(header["ok"])
        c.close()

    def test_path_traversal_over_the_wire(self):
        c = Client(self.port)
        header, _ = c.call("photo.get", {"name": "../../../etc/passwd"})
        self.assertFalse(header["ok"])
        c.close()


class TestConcurrency(ServerTestCase):

    def test_two_clients_do_not_corrupt_the_library(self):
        """Simultaneous uploads must all land, with no lost or duplicated names."""
        errors = []

        def upload(tag):
            try:
                c = Client(self.port)
                for i in range(4):
                    header, _ = c.call("photo.add", {"name": "%s%d.jpg" % (tag, i)},
                                       jpeg((i * 50, 0, 0)))
                    if not header["ok"]:
                        errors.append(header)
                c.close()
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=upload, args=(t,)) for t in ("a", "b")]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        self.assertEqual(errors, [])
        c = Client(self.port)
        header, _ = c.call("photo.list")
        c.close()
        names = [p["name"] for p in header["result"]["photos"]]
        self.assertEqual(header["result"]["count"], 8)
        self.assertEqual(len(set(names)), 8)
        for name in names:
            self.assertTrue(os.path.exists(os.path.join(self.home, "savepic", name)))


class TestBluetoothAvailability(unittest.TestCase):

    def test_reports_whether_this_platform_can_do_rfcomm(self):
        """Informational: Linux yes, Windows/macOS no. Must not raise."""
        self.assertIsInstance(server.BluetoothServer.available(), bool)


if __name__ == "__main__":
    unittest.main(verbosity=2)
