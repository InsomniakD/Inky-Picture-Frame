#!/usr/bin/env python3
"""Tests for the button handling, against a fake GPIO."""

import io as _io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image

from inky_net import buttons, commands
from inky_net.hardware import FakePanel, FakePower


def jpeg(colour=(1, 2, 3)):
    buf = _io.BytesIO()
    Image.new("RGB", (600, 448), colour).save(buf, "JPEG")
    return buf.getvalue()


class FakeGPIO:
    BCM = "BCM"
    IN = "IN"
    PUD_UP = "PUD_UP"
    FALLING = "FALLING"

    def __init__(self):
        self.held = set()
        self.events = {}

    def setmode(self, mode):
        pass

    def setup(self, pins, mode, pull_up_down=None):
        pass

    def add_event_detect(self, pin, edge, callback, bouncetime=None):
        self.events[pin] = callback

    def input(self, pin):
        # Active low: 0 means pressed.
        return 0 if pin in self.held else 1


class ButtonTestCase(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, "img"), exist_ok=True)
        for asset in ("no_image.jpg", "sure_delete.jpg", "redC.jpg",
                      "blackC.jpg", "whiteC.jpg"):
            with open(os.path.join(self.home, "img", asset), "wb") as handle:
                handle.write(jpeg())
        self.panel = FakePanel(self.home)
        self.power = FakePower(self.home)
        self.ctx = commands.Context(self.home, panel=self.panel, power=self.power)
        self.gpio = FakeGPIO()
        self.awakenings = []
        self.paired = []
        self.buttons = buttons.ButtonPanel(
            self.ctx, self.gpio, commands.dispatch,
            on_activity=lambda: self.awakenings.append(1),
            on_pair_request=lambda: self.paired.append(1))
        self.names = []
        for i in range(3):
            ok, result, _ = commands.dispatch(
                self.ctx, "photo.add", {"name": "p%d.jpg" % i}, jpeg((i * 50, 0, 0)))
            self.names.append(result["name"])

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def press(self, pin):
        thread = self.buttons.on_press(pin)
        if thread is not None:
            thread.join(timeout=30)
        return thread


class TestNavigation(ButtonTestCase):

    def test_next_advances_and_redraws(self):
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[0]})
        self.press(buttons.BUTTON_NEXT)
        self.assertEqual(self.ctx.library.current, self.names[1])
        self.assertTrue(self.panel.shown[-1].endswith(self.names[1]))

    def test_previous_goes_back(self):
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[1]})
        self.press(buttons.BUTTON_PREVIOUS)
        self.assertEqual(self.ctx.library.current, self.names[0])

    def test_clean_runs_the_cycle(self):
        self.press(buttons.BUTTON_CLEAN)
        self.assertEqual(self.panel.cleans, 1)

    def test_a_press_keeps_the_frame_awake(self):
        self.press(buttons.BUTTON_NEXT)
        self.assertEqual(len(self.awakenings), 1)


class TestDelete(ButtonTestCase):

    def test_confirmed_delete_removes_the_photo(self):
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[1]})
        self.gpio.held.add(buttons.BUTTON_DELETE)      # answer "yes"
        self.press(buttons.BUTTON_DELETE)
        self.assertNotIn(self.names[1], self.ctx.library.names())
        self.assertEqual(len(self.ctx.library), 2)

    def test_cancelled_delete_keeps_the_photo(self):
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[1]})
        self.gpio.held.add(buttons.BUTTON_NEXT)        # answer "no"
        self.press(buttons.BUTTON_DELETE)
        self.assertIn(self.names[1], self.ctx.library.names())
        self.assertEqual(len(self.ctx.library), 3)

    def test_timeout_keeps_the_photo(self):
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[1]})
        ticks = iter([0, 0, 1, 2, 999])
        self.buttons.clock = lambda: next(ticks)
        self.press(buttons.BUTTON_DELETE)
        self.assertIn(self.names[1], self.ctx.library.names())

    def test_delete_on_an_empty_library_is_safe(self):
        commands.dispatch(self.ctx, "photo.delete", {"names": self.names})
        self.gpio.held.add(buttons.BUTTON_DELETE)
        self.press(buttons.BUTTON_DELETE)
        self.assertEqual(len(self.ctx.library), 0)
        self.assertEqual(self.panel.shown[-1], "asset:no_image.jpg")

    def test_the_confirmation_screen_is_shown(self):
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[0]})
        self.gpio.held.add(buttons.BUTTON_NEXT)
        self.press(buttons.BUTTON_DELETE)
        self.assertIn("asset:sure_delete.jpg", self.panel.shown)


class TestReentrancy(ButtonTestCase):

    def test_a_second_press_while_busy_is_ignored(self):
        blocked = []

        def slow_dispatch(ctx, cmd, args=None, payload=b""):
            blocked.append(cmd)
            import time
            time.sleep(0.3)
            return True, {}, b""

        self.buttons.dispatch = slow_dispatch
        first = self.buttons.on_press(buttons.BUTTON_NEXT)
        second = self.buttons.on_press(buttons.BUTTON_NEXT)
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        first.join(timeout=10)
        self.assertEqual(len(blocked), 1)

    def test_busy_clears_after_a_failing_command(self):
        def boom(ctx, cmd, args=None, payload=b""):
            raise RuntimeError("panel exploded")

        self.buttons.dispatch = boom
        self.press(buttons.BUTTON_NEXT)
        self.assertFalse(self.buttons.busy)
        self.buttons.dispatch = commands.dispatch
        self.assertIsNotNone(self.buttons.on_press(buttons.BUTTON_NEXT))


class TestPairingShortcut(ButtonTestCase):

    def test_holding_b_and_c_requests_pairing(self):
        self.gpio.held.add(buttons.BUTTON_PREVIOUS)
        self.press(buttons.BUTTON_CLEAN)
        self.assertEqual(len(self.paired), 1)
        self.assertEqual(self.panel.cleans, 0)       # the clean did not also run

    def test_the_combination_works_the_other_way_round(self):
        self.gpio.held.add(buttons.BUTTON_CLEAN)
        self.press(buttons.BUTTON_PREVIOUS)
        self.assertEqual(len(self.paired), 1)

    def test_c_alone_just_cleans(self):
        self.press(buttons.BUTTON_CLEAN)
        self.assertEqual(self.paired, [])
        self.assertEqual(self.panel.cleans, 1)

    def test_cancelling_a_delete_with_a_does_not_trigger_pairing(self):
        """A held during the delete prompt means 'no', never 'pair'."""
        commands.dispatch(self.ctx, "photo.show", {"name": self.names[1]})
        self.gpio.held.add(buttons.BUTTON_NEXT)
        self.press(buttons.BUTTON_DELETE)
        self.assertEqual(self.paired, [])
        self.assertIn("asset:sure_delete.jpg", self.panel.shown)
        self.assertIn(self.names[1], self.ctx.library.names())


if __name__ == "__main__":
    unittest.main(verbosity=2)
