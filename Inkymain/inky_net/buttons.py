#!/usr/bin/env python3
"""The four panel buttons, wired to the same commands the app uses.

On this branch the buttons and the phone drive one shared library through one
dispatcher, so they can no longer disagree about what is on screen — which the
old design could, because the slideshow tracked its own position in order.txt
while nothing else knew about it.

GPIO is injected rather than imported, so the behaviour is testable off-device.
"""

import logging
import threading
import time

log = logging.getLogger("inky.buttons")

BUTTON_NEXT = 5        # A
BUTTON_PREVIOUS = 6    # B
BUTTON_CLEAN = 16      # C
BUTTON_DELETE = 24     # D
BUTTONS = [BUTTON_NEXT, BUTTON_PREVIOUS, BUTTON_CLEAN, BUTTON_DELETE]

BOUNCE_MS = 200
CONFIRM_TIMEOUT = 20

# Holding B and C together re-shows the pairing screen, for when you have a new
# phone and no longer have the QR.
#
# Deliberately not A+D: A is how you answer "no" to the delete confirmation, so
# an A+D gesture is indistinguishable from pressing D and then cancelling. B and
# C take part in no confirmation flow, so the combination is unambiguous.
PAIR_COMBO = (BUTTON_PREVIOUS, BUTTON_CLEAN)


class ButtonPanel:
    """Translates button presses into command dispatches."""

    def __init__(self, ctx, gpio, dispatch, on_activity=None,
                 on_pair_request=None, clock=time.time):
        self.ctx = ctx
        self.gpio = gpio
        self.dispatch = dispatch
        self.on_activity = on_activity
        self.on_pair_request = on_pair_request
        self.clock = clock
        self.busy = False
        self._lock = threading.Lock()

    def setup(self):
        self.gpio.setmode(self.gpio.BCM)
        self.gpio.setup(BUTTONS, self.gpio.IN, pull_up_down=self.gpio.PUD_UP)
        for pin in BUTTONS:
            self.gpio.add_event_detect(pin, self.gpio.FALLING, self.on_press,
                                       bouncetime=BOUNCE_MS)

    def on_press(self, pin):
        """GPIO callback. Returns the thread it started, or None if ignored."""
        with self._lock:
            if self.busy:
                return None
            self.busy = True

        if self.on_activity is not None:
            try:
                self.on_activity()
            except Exception:
                log.exception("keep-awake failed")

        thread = threading.Thread(target=self._run, args=(pin,), daemon=True)
        thread.start()
        return thread

    def _run(self, pin):
        try:
            self._act(pin)
        except Exception:
            log.exception("button %s failed", pin)
        finally:
            with self._lock:
                self.busy = False

    def _act(self, pin):
        if pin == BUTTON_NEXT:
            self.dispatch(self.ctx, "display.next")
        elif pin == BUTTON_PREVIOUS:
            if self._also_held(BUTTON_CLEAN):
                return self._request_pairing()
            self.dispatch(self.ctx, "display.previous")
        elif pin == BUTTON_CLEAN:
            if self._also_held(BUTTON_PREVIOUS):
                return self._request_pairing()
            self.dispatch(self.ctx, "display.clean")
        elif pin == BUTTON_DELETE:
            self._delete_with_confirmation()

    def _also_held(self, pin):
        """True when ``pin`` is also down. Buttons are active low."""
        try:
            return not self.gpio.input(pin)
        except Exception:
            return False

    def _request_pairing(self):
        if self.on_pair_request is not None:
            log.info("pairing screen requested from the buttons")
            self.on_pair_request()

    def _delete_with_confirmation(self):
        current = self.ctx.library.current
        if not current:
            self.ctx.panel.show_asset("no_image.jpg")
            return

        self.ctx.panel.show_asset("sure_delete.jpg")
        answer = self._wait_for_answer()
        if answer != BUTTON_DELETE:
            self.dispatch(self.ctx, "display.refresh")
            return
        self.dispatch(self.ctx, "photo.delete", {"names": [current]})

    def _wait_for_answer(self):
        """Wait for D to confirm or A to cancel. None on timeout."""
        start = self.clock()
        while self.clock() - start < CONFIRM_TIMEOUT:
            if not self.gpio.input(BUTTON_NEXT):
                return BUTTON_NEXT
            if not self.gpio.input(BUTTON_DELETE):
                return BUTTON_DELETE
            time.sleep(0.005)
        return None
