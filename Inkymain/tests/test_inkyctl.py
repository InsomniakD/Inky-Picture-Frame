#!/usr/bin/env python3
"""Drive the real inkyctl CLI against a real running service.

This is the closest thing to a hardware test that runs on a laptop: the CLI
opens genuine TCP connections to a genuine WifiServer, signs genuine requests,
and the assertions are on what the user actually sees on stdout.
"""

import contextlib
import io as _io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INKYMAIN = os.path.dirname(HERE)
TOOLS = os.path.join(os.path.dirname(INKYMAIN), "tools")
sys.path.insert(0, INKYMAIN)
sys.path.insert(0, TOOLS)

from PIL import Image

from inky_net import commands, server
from inky_net.hardware import FakePanel, FakePower

import inkyctl


def jpeg(colour=(10, 20, 30), size=(600, 448)):
    buf = _io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


class CliTestCase(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.config = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, "img"), exist_ok=True)
        for asset in ("no_image.jpg", "redC.jpg", "blackC.jpg", "whiteC.jpg",
                      "sure_delete.jpg"):
            with open(os.path.join(self.home, "img", asset), "wb") as handle:
                handle.write(jpeg())
        with open(os.path.join(self.home, "VERSION"), "w") as handle:
            handle.write("1.2.0\n")

        self.panel = FakePanel(self.home)
        self.power = FakePower(self.home)
        self.ctx = commands.Context(self.home, panel=self.panel, power=self.power)

        self.server = server.WifiServer(self.ctx, SECRET, port=0, host="127.0.0.1")
        self.server.sock = self.server._listen()
        self.port = self.server.sock.getsockname()[1]
        self.server.start()

        # Point the CLI's config at a scratch directory, then pair it.
        self._orig_config = inkyctl.CONFIG_PATH
        self._orig_dir = inkyctl.CONFIG_DIR
        inkyctl.CONFIG_DIR = self.config
        inkyctl.CONFIG_PATH = os.path.join(self.config, "frames.json")
        self.run_cli(["pair",
                      "inky://pair?n=testframe&h=127.0.0.1&p=%d&s=%s" % (self.port, SECRET)])

        self.photos = tempfile.mkdtemp()
        for name, colour in (("alpha.jpg", (200, 30, 30)),
                             ("beta.jpg", (30, 200, 30)),
                             ("gamma.jpg", (30, 30, 200))):
            with open(os.path.join(self.photos, name), "wb") as handle:
                handle.write(jpeg(colour))

    def tearDown(self):
        self.server.stop()
        inkyctl.CONFIG_PATH = self._orig_config
        inkyctl.CONFIG_DIR = self._orig_dir
        for path in (self.home, self.config, self.photos):
            shutil.rmtree(path, ignore_errors=True)

    def run_cli(self, argv):
        """Run the CLI, returning (exit_code, stdout)."""
        out = _io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = inkyctl.main(argv)
        return code, out.getvalue()

    def photo(self, name):
        return os.path.join(self.photos, name)


class TestPairing(CliTestCase):

    def test_pair_stores_the_frame_readable_only_by_the_owner(self):
        with open(inkyctl.CONFIG_PATH, encoding="utf-8") as handle:
            frames = json.load(handle)
        self.assertIn("testframe", frames)
        self.assertEqual(frames["testframe"]["secret"], SECRET)
        if os.name != "nt":
            mode = os.stat(inkyctl.CONFIG_PATH).st_mode & 0o777
            self.assertEqual(mode, 0o600)

    def test_frames_lists_it(self):
        code, out = self.run_cli(["frames"])
        self.assertEqual(code, 0)
        self.assertIn("testframe", out)

    def test_a_bad_pairing_link_is_rejected(self):
        code, out = self.run_cli(["pair", "https://example.com/not-a-frame"])
        self.assertEqual(code, 1)
        self.assertIn("not an inky", out)

    def test_a_link_without_a_key_is_rejected(self):
        code, out = self.run_cli(["pair", "inky://pair?n=x&h=1.2.3.4"])
        self.assertEqual(code, 1)
        self.assertIn("no key", out)

    def test_forget_removes_it(self):
        self.run_cli(["forget", "testframe"])
        code, out = self.run_cli(["frames"])
        self.assertIn("no frames paired", out)


class TestPhotoWorkflow(CliTestCase):

    def test_send_then_list(self):
        code, out = self.run_cli(["send", self.photo("alpha.jpg"), self.photo("beta.jpg")])
        self.assertEqual(code, 0, out)
        self.assertIn("2 photo(s)", out)

        code, out = self.run_cli(["ls"])
        self.assertEqual(code, 0)
        self.assertIn("alpha.jpg", out)
        self.assertIn("beta.jpg", out)
        self.assertIn("600x448", out)

    def test_send_resizes_before_uploading(self):
        big = os.path.join(self.photos, "huge.jpg")
        with open(big, "wb") as handle:
            handle.write(jpeg(size=(3000, 2000)))
        code, out = self.run_cli(["send", big])
        self.assertEqual(code, 0, out)
        stored = os.path.join(self.home, "savepic", "huge.jpg")
        with Image.open(stored) as img:
            self.assertEqual(img.size, (600, 448))

    def test_send_with_show_displays_the_last_one(self):
        code, out = self.run_cli(["send", self.photo("alpha.jpg"),
                                  self.photo("beta.jpg"), "--show"])
        self.assertEqual(code, 0, out)
        self.assertTrue(self.panel.shown[-1].endswith("beta.jpg"))

    def test_send_skips_files_that_are_not_images(self):
        junk = os.path.join(self.photos, "notes.txt")
        with open(junk, "w") as handle:
            handle.write("not a photo")
        code, out = self.run_cli(["send", junk, self.photo("alpha.jpg")])
        self.assertIn("fail notes.txt", out)
        self.assertIn("1 photo(s)", out)
        self.assertEqual(code, 0)

    def test_send_reports_missing_files_without_crashing(self):
        code, out = self.run_cli(["send", "/nowhere/absent.jpg"])
        self.assertIn("skip", out)
        self.assertEqual(code, 1)

    def test_show_and_ls_mark_the_current_photo(self):
        self.run_cli(["send", self.photo("alpha.jpg"), self.photo("beta.jpg")])
        self.run_cli(["show", "beta.jpg"])
        code, out = self.run_cli(["ls"])
        marked = [line for line in out.splitlines() if "*" in line and "beta.jpg" in line]
        self.assertEqual(len(marked), 1, out)

    def test_mv_reorders(self):
        self.run_cli(["send", self.photo("alpha.jpg"), self.photo("beta.jpg"),
                      self.photo("gamma.jpg")])
        code, out = self.run_cli(["mv", "gamma.jpg", "0"])
        self.assertEqual(code, 0, out)
        lines = [l for l in out.splitlines() if l.strip().startswith("0")]
        self.assertIn("gamma.jpg", lines[0])

    def test_rm_deletes(self):
        self.run_cli(["send", self.photo("alpha.jpg"), self.photo("beta.jpg")])
        code, out = self.run_cli(["rm", "alpha.jpg"])
        self.assertEqual(code, 0)
        self.assertIn("removed: alpha.jpg", out)
        self.assertIn("1 photo(s) left", out)

    def test_get_downloads_a_photo(self):
        self.run_cli(["send", self.photo("alpha.jpg")])
        target = os.path.join(self.photos, "downloaded.jpg")
        code, out = self.run_cli(["get", "alpha.jpg", "-o", target])
        self.assertEqual(code, 0, out)
        with Image.open(target) as img:
            self.assertEqual(img.size, (600, 448))

    def test_backup_pulls_everything_and_the_order(self):
        self.run_cli(["send", self.photo("alpha.jpg"), self.photo("beta.jpg"),
                      self.photo("gamma.jpg")])
        self.run_cli(["mv", "gamma.jpg", "0"])
        target = tempfile.mkdtemp()
        try:
            code, out = self.run_cli(["backup", target])
            self.assertEqual(code, 0, out)
            for name in ("alpha.jpg", "beta.jpg", "gamma.jpg"):
                self.assertTrue(os.path.exists(os.path.join(target, name)), name)
            with open(os.path.join(target, "order.json"), encoding="utf-8") as handle:
                manifest = json.load(handle)
            self.assertEqual(manifest["order"][0], "gamma.jpg")
        finally:
            shutil.rmtree(target, ignore_errors=True)

    def test_backup_skips_files_already_downloaded(self):
        self.run_cli(["send", self.photo("alpha.jpg")])
        target = tempfile.mkdtemp()
        try:
            self.run_cli(["backup", target])
            code, out = self.run_cli(["backup", target])
            self.assertIn("skip alpha.jpg", out)
        finally:
            shutil.rmtree(target, ignore_errors=True)


class TestDisplayAndPower(CliTestCase):

    def test_next_and_prev(self):
        self.run_cli(["send", self.photo("alpha.jpg"), self.photo("beta.jpg")])
        self.run_cli(["show", "alpha.jpg"])
        code, out = self.run_cli(["next"])
        self.assertEqual(code, 0)
        self.assertIn("beta.jpg", out)
        code, out = self.run_cli(["prev"])
        self.assertIn("alpha.jpg", out)

    def test_mode(self):
        code, out = self.run_cli(["mode", "random"])
        self.assertEqual(code, 0)
        self.assertIn("random", out)

    def test_saturation(self):
        code, out = self.run_cli(["saturation", "0.75"])
        self.assertEqual(code, 0, out)
        self.assertIn("0.75", out)

    def test_saturation_out_of_range_is_refused(self):
        code, out = self.run_cli(["saturation", "9"])
        self.assertEqual(code, 1)

    def test_clean(self):
        self.run_cli(["send", self.photo("alpha.jpg")])
        code, out = self.run_cli(["clean"])
        self.assertEqual(code, 0)
        self.assertEqual(self.panel.cleans, 1)

    def test_awake(self):
        code, out = self.run_cli(["awake", "20"])
        self.assertEqual(code, 0, out)
        self.assertIn(("stay_awake", 20), self.power.calls)

    def test_reboot_and_sleep(self):
        self.run_cli(["reboot"])
        self.run_cli(["sleep"])
        self.assertIn(("reboot",), self.power.calls)
        self.assertIn(("sleep_now",), self.power.calls)


class TestStatus(CliTestCase):

    def test_status_reports_the_essentials(self):
        self.run_cli(["send", self.photo("alpha.jpg")])
        code, out = self.run_cli(["status"])
        self.assertEqual(code, 0, out)
        for expected in ("version", "photos", "storage", "next wake", "clock skew"):
            self.assertIn(expected, out)
        self.assertIn("1.2.0", out)

    def test_status_flags_a_drifting_clock(self):
        """A flat RTC battery breaks signing; the CLI should say so plainly."""
        original = self.ctx.clock
        self.ctx.clock = lambda: original() - 3600
        try:
            code, out = self.run_cli(["status"])
            self.assertIn("clock drift will break signing", out)
        finally:
            self.ctx.clock = original


class TestErrorHandling(CliTestCase):

    def test_unreachable_frame_gives_a_readable_error(self):
        self.server.stop()
        code, out = self.run_cli(["status"])
        self.assertEqual(code, 1)
        self.assertIn("could not reach the frame", out)
        self.assertNotIn("Traceback", out)

    def test_wrong_key_is_reported_not_traced(self):
        frames = inkyctl.load_frames()
        frames["testframe"]["secret"] = "WRONGWRONGWRONGWRONG"
        inkyctl.save_frames(frames)
        code, out = self.run_cli(["status"])
        self.assertEqual(code, 1)
        self.assertIn("authentication failed", out)
        self.assertNotIn("Traceback", out)

    def test_unknown_photo_is_reported(self):
        code, out = self.run_cli(["show", "ghost.jpg"])
        self.assertEqual(code, 1)
        self.assertIn("no such photo", out)

    def test_no_frames_paired_explains_what_to_do(self):
        self.run_cli(["forget", "testframe"])
        code, out = self.run_cli(["status"])
        self.assertEqual(code, 1)
        self.assertIn("no frames paired", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
