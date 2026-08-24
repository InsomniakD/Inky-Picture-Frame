#!/usr/bin/env python3
"""Tests for the status screen and the crash-safe log."""

import io as _io
import logging
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image

from inky_net import diagnostics
from inky_net.hardware import FakePanel, FakePower
from inky_net.library import Library


def jpeg(colour=(1, 2, 3)):
    buf = _io.BytesIO()
    Image.new("RGB", (600, 448), colour).save(buf, "JPEG")
    return buf.getvalue()


class DiagnosticsTestCase(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, "img"), exist_ok=True)
        self.library = Library(self.home)
        self.panel = FakePanel(self.home)
        self.power = FakePower(self.home)

    def tearDown(self):
        # Close before discarding: leaving handlers open leaks the file and
        # stops Windows from removing the temporary directory.
        root = logging.getLogger()
        for handler in list(root.handlers):
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
        shutil.rmtree(self.home, ignore_errors=True)

    def quiet_logging(self, home=None):
        """setup_logging with the console handler dropped, so tests stay readable."""
        root = diagnostics.setup_logging(home or self.home)
        for handler in list(root.handlers):
            if isinstance(handler, logging.StreamHandler) and not hasattr(handler, "baseFilename"):
                root.removeHandler(handler)
        return root


class TestStatusScreen(DiagnosticsTestCase):

    def test_collect_reports_the_essentials(self):
        lines, problems = diagnostics.collect(
            self.home, self.library, self.power, paired=True,
            transports=["wifi"], version="1.2.3")
        labels = [label for label, _ in lines]
        for expected in ("Address", "Version", "Photos", "Paired",
                         "Next wake", "Next sleep"):
            self.assertIn(expected, labels)
        self.assertIn("1.2.3", [str(v) for _, v in lines])

    def test_an_unpaired_frame_is_flagged(self):
        _, problems = diagnostics.collect(
            self.home, self.library, self.power, paired=False,
            transports=["wifi"], version="1.0.0")
        self.assertTrue(any("paired" in p.lower() for p in problems), problems)

    def test_an_empty_library_is_flagged(self):
        _, problems = diagnostics.collect(
            self.home, self.library, self.power, paired=True,
            transports=["wifi"], version="1.0.0")
        self.assertTrue(any("No photos" in p for p in problems), problems)

    def test_a_populated_paired_frame_reports_no_problems(self):
        self.library.add("a.jpg", jpeg())
        _, problems = diagnostics.collect(
            self.home, self.library, self.power, paired=True,
            transports=["wifi"], version="1.0.0")
        self.assertEqual(problems, [], problems)

    def test_render_produces_a_panel_sized_image(self):
        lines, problems = diagnostics.collect(
            self.home, self.library, self.power, paired=False,
            transports=["wifi"], version="1.0.0")
        image = diagnostics.render(lines, problems)
        self.assertEqual(image.size, (600, 448))
        self.assertEqual(image.mode, "RGB")

    def test_render_copes_with_many_problems(self):
        lines = [("Address", "127.0.0.1:8765")]
        problems = ["problem %d" % i for i in range(10)]
        image = diagnostics.render(lines, problems)
        self.assertEqual(image.size, (600, 448))

    def test_show_puts_it_on_the_panel(self):
        problems = diagnostics.show(
            self.panel, self.home, self.library, self.power, paired=False,
            transports=["wifi"], version="1.0.0")
        self.assertTrue(self.panel.shown[-1].endswith("status.jpg"))
        self.assertTrue(os.path.exists(os.path.join(self.home, "img", "status.jpg")))
        self.assertTrue(problems)

    def test_the_written_image_is_a_valid_jpeg(self):
        diagnostics.show(self.panel, self.home, self.library, self.power,
                         paired=True, transports=["wifi"], version="1.0.0")
        with Image.open(os.path.join(self.home, "img", "status.jpg")) as img:
            self.assertEqual(img.size, (600, 448))


class TestLogging(DiagnosticsTestCase):

    def test_records_reach_the_file_immediately(self):
        """A buffered log would lose the tail when the Witty Pi cuts power."""
        self.quiet_logging()
        logging.getLogger("inky.test").error("something went wrong")
        path = os.path.join(self.home, diagnostics.LOG_NAME)
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as handle:
            self.assertIn("something went wrong", handle.read())

    def test_the_log_rotates_rather_than_filling_the_card(self):
        self.quiet_logging()
        logger = logging.getLogger("inky.test")
        for i in range(3000):
            logger.info("a fairly long line of log output, number %d, padding padding", i)
        path = os.path.join(self.home, diagnostics.LOG_NAME)
        self.assertLessEqual(os.path.getsize(path), diagnostics.LOG_MAX_BYTES * 2)
        total = sum(os.path.getsize(os.path.join(self.home, f))
                    for f in os.listdir(self.home) if f.startswith(diagnostics.LOG_NAME))
        cap = diagnostics.LOG_MAX_BYTES * (diagnostics.LOG_BACKUPS + 2)
        self.assertLess(total, cap, "log grew to %d bytes" % total)

    def test_an_unwritable_directory_does_not_crash_the_service(self):
        """Logging failing must never be the reason the frame does not start.

        Uses setup_logging directly rather than the quiet helper: the console
        handler is the one that has to survive, so stripping it would defeat
        the point of the test.
        """
        logging.getLogger().handlers = []
        root = diagnostics.setup_logging("/nonexistent/path/for/logs")
        logging.getLogger("inky.test").info("still works")
        self.assertTrue(root.handlers, "logging left with no handlers at all")
        self.assertFalse(
            any(hasattr(h, "baseFilename") for h in root.handlers),
            "a file handler was created in a directory that does not exist",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
