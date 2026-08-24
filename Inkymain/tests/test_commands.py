#!/usr/bin/env python3
"""Tests for the command layer and the updater."""

import io as _io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image

from inky_net import commands, updater
from inky_net.hardware import FakePanel, FakePower
from inky_net.library import Library, MODE_RANDOM


def jpeg(colour=(10, 20, 30), size=(600, 448)):
    buf = _io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


class CommandTestCase(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, "img"), exist_ok=True)
        for asset in ("no_image.jpg", "redC.jpg", "blackC.jpg", "whiteC.jpg"):
            with open(os.path.join(self.home, "img", asset), "wb") as handle:
                handle.write(jpeg())
        self.panel = FakePanel(self.home)
        self.power = FakePower(self.home)
        self.ctx = commands.Context(self.home, panel=self.panel, power=self.power)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def run_cmd(self, cmd, args=None, payload=b""):
        return commands.dispatch(self.ctx, cmd, args, payload)

    def add(self, name="p.jpg", colour=(1, 2, 3)):
        ok, result, _ = self.run_cmd("photo.add", {"name": name}, jpeg(colour))
        self.assertTrue(ok, result)
        return result["name"]


class TestPhotoCommands(CommandTestCase):

    def test_add_accepts_a_photo(self):
        ok, result, _ = self.run_cmd("photo.add", {"name": "a.jpg"}, jpeg())
        self.assertTrue(ok)
        self.assertEqual(result["count"], 1)

    def test_add_refits_an_oversized_photo(self):
        ok, result, _ = self.run_cmd("photo.add", {"name": "big.jpg"},
                                     jpeg(size=(4000, 3000)))
        self.assertTrue(ok, result)
        with Image.open(self.ctx.library.path_of(result["name"])) as img:
            self.assertEqual(img.size, (600, 448))

    def test_add_rejects_data_that_is_not_an_image(self):
        ok, result, _ = self.run_cmd("photo.add", {"name": "x.jpg"},
                                     b"this is definitely not a JPEG")
        self.assertFalse(ok)
        self.assertIn("readable image", result["message"])

    def test_add_with_no_payload_is_refused(self):
        ok, result, _ = self.run_cmd("photo.add", {"name": "x.jpg"}, b"")
        self.assertFalse(ok)

    def test_add_with_show_displays_it(self):
        ok, result, _ = self.run_cmd("photo.add", {"name": "a.jpg", "show": True},
                                     jpeg())
        self.assertTrue(ok)
        self.assertEqual(result["current"], "a.jpg")
        self.assertTrue(self.panel.shown[-1].endswith("a.jpg"))

    def test_list_reports_order_and_current(self):
        for i in range(3):
            self.add("p%d.jpg" % i)
        ok, result, _ = self.run_cmd("photo.list")
        self.assertTrue(ok)
        self.assertEqual(result["count"], 3)
        self.assertEqual([p["name"] for p in result["photos"]],
                         ["p0.jpg", "p1.jpg", "p2.jpg"])
        self.assertEqual([p["index"] for p in result["photos"]], [0, 1, 2])

    def test_thumb_returns_image_bytes(self):
        name = self.add()
        ok, result, payload = self.run_cmd("photo.thumb", {"name": name})
        self.assertTrue(ok)
        self.assertGreater(len(payload), 0)
        with Image.open(_io.BytesIO(payload)) as img:
            self.assertLessEqual(img.width, 240)

    def test_get_returns_the_full_photo(self):
        name = self.add()
        ok, _, payload = self.run_cmd("photo.get", {"name": name})
        self.assertTrue(ok)
        with Image.open(_io.BytesIO(payload)) as img:
            self.assertEqual(img.size, (600, 448))

    def test_delete_removes_photos(self):
        names = [self.add("p%d.jpg" % i) for i in range(3)]
        ok, result, _ = self.run_cmd("photo.delete", {"names": [names[0], names[2]]})
        self.assertTrue(ok)
        self.assertEqual(result["count"], 1)

    def test_deleting_the_displayed_photo_redraws(self):
        names = [self.add("p%d.jpg" % i) for i in range(2)]
        self.run_cmd("photo.show", {"name": names[0]})
        before = len(self.panel.shown)
        ok, result, _ = self.run_cmd("photo.delete", {"names": [names[0]]})
        self.assertTrue(ok)
        self.assertEqual(result["current"], names[1])
        self.assertGreater(len(self.panel.shown), before)

    def test_deleting_everything_shows_the_no_image_card(self):
        names = [self.add("p%d.jpg" % i) for i in range(2)]
        ok, result, _ = self.run_cmd("photo.delete", {"names": names})
        self.assertTrue(ok)
        self.assertIsNone(result["current"])
        self.assertEqual(self.panel.shown[-1], "asset:no_image.jpg")

    def test_reorder_changes_the_order(self):
        names = [self.add("p%d.jpg" % i) for i in range(3)]
        ok, result, _ = self.run_cmd("photo.reorder",
                                     {"names": [names[2], names[0], names[1]]})
        self.assertTrue(ok)
        self.assertEqual(result["order"], [names[2], names[0], names[1]])

    def test_show_puts_a_chosen_photo_on_the_panel(self):
        names = [self.add("p%d.jpg" % i) for i in range(3)]
        ok, result, _ = self.run_cmd("photo.show", {"name": names[2]})
        self.assertTrue(ok)
        self.assertEqual(result["current"], names[2])
        self.assertTrue(self.panel.shown[-1].endswith(names[2]))

    def test_show_of_unknown_photo_fails_cleanly(self):
        ok, result, _ = self.run_cmd("photo.show", {"name": "ghost.jpg"})
        self.assertFalse(ok)
        self.assertIn("no such photo", result["message"])

    def test_path_traversal_is_refused(self):
        for evil in ("../../etc/passwd", "/etc/shadow"):
            ok, result, _ = self.run_cmd("photo.show", {"name": evil})
            self.assertFalse(ok, evil)
            ok, result, _ = self.run_cmd("photo.get", {"name": evil})
            self.assertFalse(ok, evil)

    def test_missing_argument_is_reported(self):
        ok, result, _ = self.run_cmd("photo.show", {})
        self.assertFalse(ok)
        self.assertIn("missing argument", result["message"])


class TestDisplayCommands(CommandTestCase):

    def test_next_and_previous_move_and_redraw(self):
        names = [self.add("p%d.jpg" % i) for i in range(3)]
        self.run_cmd("photo.show", {"name": names[0]})
        ok, result, _ = self.run_cmd("display.next")
        self.assertTrue(ok)
        self.assertEqual(result["current"], names[1])
        ok, result, _ = self.run_cmd("display.previous")
        self.assertEqual(result["current"], names[0])

    def test_mode_can_be_switched(self):
        ok, result, _ = self.run_cmd("display.mode", {"mode": MODE_RANDOM})
        self.assertTrue(ok)
        self.assertEqual(result["mode"], MODE_RANDOM)

    def test_bad_mode_is_refused(self):
        ok, result, _ = self.run_cmd("display.mode", {"mode": "sideways"})
        self.assertFalse(ok)

    def test_clean_runs_the_cycle_and_redraws(self):
        self.add()
        ok, _, _ = self.run_cmd("display.clean")
        self.assertTrue(ok)
        self.assertEqual(self.panel.cleans, 1)

    def test_saturation_is_validated(self):
        ok, result, _ = self.run_cmd("display.saturation", {"value": 0.7})
        self.assertTrue(ok)
        self.assertAlmostEqual(result["saturation"], 0.7)
        ok, result, _ = self.run_cmd("display.saturation", {"value": 5})
        self.assertFalse(ok)


class TestPowerCommands(CommandTestCase):

    def test_stay_awake_books_a_later_shutdown(self):
        ok, result, _ = self.run_cmd("power.stay_awake", {"minutes": 15})
        self.assertTrue(ok)
        self.assertIn(("stay_awake", 15), self.power.calls)
        self.assertGreater(result["awake_until"], 0)

    def test_stay_awake_rejects_silly_values(self):
        for minutes in (0, -5, 9999, "ten"):
            ok, _, _ = self.run_cmd("power.stay_awake", {"minutes": minutes})
            self.assertFalse(ok, minutes)

    def test_reboot_shutdown_sleep(self):
        for cmd, call in (("power.reboot", "reboot"),
                          ("power.shutdown", "shutdown"),
                          ("power.sleep", "sleep_now")):
            ok, _, _ = self.run_cmd(cmd)
            self.assertTrue(ok)
            self.assertIn((call,), self.power.calls)


class TestStatus(CommandTestCase):

    def test_status_reports_the_essentials(self):
        self.add()
        ok, result, _ = self.run_cmd("status.get")
        self.assertTrue(ok)
        for key in ("version", "photos", "current", "mode", "storage", "power"):
            self.assertIn(key, result)
        self.assertEqual(result["photos"], 1)

    def test_unknown_command_is_reported_not_raised(self):
        ok, result, _ = self.run_cmd("do.something.silly")
        self.assertFalse(ok)
        self.assertIn("unknown command", result["message"])


class TestVersionComparison(unittest.TestCase):

    def test_numeric_not_lexical(self):
        self.assertTrue(updater.is_newer("1.10.0", "1.9.0"))
        self.assertFalse(updater.is_newer("1.9.0", "1.10.0"))

    def test_v_prefix_is_tolerated(self):
        self.assertTrue(updater.is_newer("v2.0.0", "1.9.9"))
        self.assertFalse(updater.is_newer("v1.0.0", "1.0.0"))

    def test_unparseable_versions_are_zero(self):
        self.assertEqual(updater.parse_version("nonsense"), (0, 0, 0))


class TestUpdaterSafety(unittest.TestCase):
    """The updater unpacks an archive from the network; it must not be escapable."""

    def setUp(self):
        self.workdir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.workdir, ignore_errors=True)

    def build_tar(self, entries):
        path = os.path.join(self.workdir, "release.tar.gz")
        with tarfile.open(path, "w:gz") as archive:
            for name, data in entries:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, _io.BytesIO(data))
        return path

    def safe_names(self, entries):
        path = self.build_tar(entries)
        destination = os.path.join(self.workdir, "out")
        os.makedirs(destination, exist_ok=True)
        with tarfile.open(path, "r:gz") as archive:
            return [m.name for m in updater._safe_members(archive, destination)]

    def test_normal_members_are_accepted(self):
        names = self.safe_names([("repo-abc123/Inkymain/clean.py", b"x"),
                                 ("repo-abc123/Inkymain/inky_net/library.py", b"y")])
        self.assertEqual(sorted(names),
                         ["Inkymain/clean.py", "Inkymain/inky_net/library.py"])

    def test_path_traversal_is_dropped(self):
        names = self.safe_names([
            ("repo-abc123/Inkymain/../../../../etc/cron.d/evil", b"pwn"),
            ("repo-abc123/Inkymain/ok.py", b"fine"),
        ])
        self.assertEqual(names, ["Inkymain/ok.py"])

    def test_files_outside_inkymain_are_dropped(self):
        names = self.safe_names([("repo-abc123/README.md", b"x"),
                                 ("repo-abc123/.github/workflows/ci.yml", b"y"),
                                 ("repo-abc123/Inkymain/keep.py", b"z")])
        self.assertEqual(names, ["Inkymain/keep.py"])

    def test_a_path_merely_starting_with_inkymain_is_dropped(self):
        """'Inkymain_evil/x' must not pass a naive startswith check."""
        names = self.safe_names([("repo-abc123/Inkymain_evil/x.py", b"x"),
                                 ("repo-abc123/Inkymain/good.py", b"y")])
        self.assertEqual(names, ["Inkymain/good.py"])

    def test_symlinks_are_dropped(self):
        path = os.path.join(self.workdir, "sym.tar.gz")
        with tarfile.open(path, "w:gz") as archive:
            info = tarfile.TarInfo("repo-abc/Inkymain/link")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            archive.addfile(info)
        destination = os.path.join(self.workdir, "out2")
        os.makedirs(destination, exist_ok=True)
        with tarfile.open(path, "r:gz") as archive:
            self.assertEqual(list(updater._safe_members(archive, destination)), [])


class TestUpdateCheck(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        with open(os.path.join(self.home, "VERSION"), "w") as handle:
            handle.write("1.2.0\n")

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def fake_fetch(self, tag):
        def fetch(url, timeout=None):
            return json.dumps({"tag_name": tag, "body": "notes",
                               "published_at": "2026-01-01T00:00:00Z",
                               "tarball_url": "https://example/t.tar.gz"}).encode()
        return fetch

    def test_reports_an_available_update(self):
        info = updater.check(self.home, fetch=self.fake_fetch("v1.3.0"))
        self.assertTrue(info["update_available"])
        self.assertEqual(info["installed"], "1.2.0")

    def test_reports_up_to_date(self):
        info = updater.check(self.home, fetch=self.fake_fetch("v1.2.0"))
        self.assertFalse(info["update_available"])

    def test_network_failure_is_an_update_error(self):
        def boom(url, timeout=None):
            raise OSError("no route to host")
        with self.assertRaises(updater.UpdateError):
            updater.check(self.home, fetch=boom)


if __name__ == "__main__":
    unittest.main(verbosity=2)
