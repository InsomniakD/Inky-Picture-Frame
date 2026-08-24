#!/usr/bin/env python3
"""Slideshow state and button behaviour, shared by the two panel programs.

``diapo_eink.py`` runs at boot and shows the first picture; ``fonction_button.py``
takes over afterwards so the buttons keep working once the slideshow process has
done its job. Both drive the panel identically, so the behaviour lives here.

Three folders hold the pictures:

``savepic``
    Every picture the frame owns. Never emptied by the slideshow.
``diapo``
    Pictures not shown yet in the current cycle. Picked from at random.
``recent``
    Pictures already shown this cycle. When ``diapo`` runs dry the two folders
    swap, which starts a fresh cycle without repeating anything.

``order.txt`` records what was displayed, oldest first, so the B button can walk
back through the history.
"""

import os
import random
import shutil
import time

INKY_HOME = "/home/pi/Inky"

# Button pin -> action. A/B/C/D on the Inky Impression HAT.
BUTTON_NEXT = 5
BUTTON_PREVIOUS = 6
BUTTON_CLEAN = 16
BUTTON_DELETE = 24
BUTTONS = [BUTTON_NEXT, BUTTON_PREVIOUS, BUTTON_CLEAN, BUTTON_DELETE]

# How long the "are you sure?" prompt waits for an answer before giving up.
CONFIRM_TIMEOUT_SECONDS = 20

# Tries to avoid showing the same picture twice in a row before giving up.
REPEAT_RETRIES = 10


class Slideshow:
    """Drives the panel and owns the slideshow's position in its history."""

    def __init__(self, inky, gpio, home=INKY_HOME, saturation=0.5):
        self.inky = inky
        self.gpio = gpio
        self.home = home
        self.saturation = saturation

        self.save = f"{home}/savepic"
        self.diapo = f"{home}/diapo"
        self.recent = f"{home}/recent"
        self.order_file = f"{home}/order.txt"

        self.current_pic = ""
        self.busy = False          # set while a button action is running
        self.order_lines = []
        self.line_count = 0
        self.cursor = 0            # index into order_lines; == line_count means "live"
        self.reload_order()

    # --- history ----------------------------------------------------------

    def reload_order(self):
        """Re-read order.txt and point the cursor back at the newest entry."""
        with open(self.order_file, "r") as handle:
            self.order_lines = [line.rstrip("\n") for line in handle]
        self.line_count = len(self.order_lines)
        self.cursor = self.line_count

    def append_order(self, name):
        with open(self.order_file, "a") as handle:
            handle.write(name + "\n")

    def rewrite_order(self, dropped):
        """Drop every occurrence of ``dropped`` from order.txt.

        Returns how many removed entries sat before the cursor, so the caller can
        keep pointing at the same picture.
        """
        with open(self.order_file, "r") as handle:
            lines = handle.readlines()
        removed_before_cursor = 0
        with open(self.order_file, "w") as handle:
            for index, line in enumerate(lines):
                if line.strip("\n") == dropped:
                    if index < self.cursor:
                        removed_before_cursor += 1
                else:
                    handle.write(line)
        return removed_before_cursor

    # --- panel ------------------------------------------------------------

    def display(self, path):
        from PIL import Image
        # Close the file before returning: the picture is moved between folders
        # right after being shown, and this process never exits, so a leaked
        # handle per picture would pile up.
        with Image.open(path) as picture:
            picture.load()
            self.inky.set_image(picture, saturation=self.saturation)
            self.inky.show()

    def show_asset(self, name):
        """Display one of the built-in status screens from img/."""
        self.display(f"{self.home}/img/{name}")

    # --- picture selection ------------------------------------------------

    def _start_new_cycle_if_needed(self):
        """Swap recent back into diapo once every picture has been shown."""
        if len(os.listdir(self.diapo)) == 0:
            os.rmdir(self.diapo)
            shutil.move(self.recent, self.diapo)
            os.mkdir(self.recent)

    def _pick_unseen(self):
        """Pick a random picture from diapo, avoiding an immediate repeat."""
        def choose():
            return random.choice([f for f in os.listdir(self.diapo)
                                  if os.path.isfile(os.path.join(self.diapo, f))])

        picked = choose()
        if len(self.order_lines) > 1:
            for _ in range(REPEAT_RETRIES):
                if picked != self.order_lines[self.line_count - 1]:
                    break
                picked = choose()
        return picked

    def show_new_picture(self):
        """Advance the slideshow: pick an unseen picture, show it, record it."""
        self._start_new_cycle_if_needed()
        self.current_pic = self._pick_unseen()
        self.display(f"{self.diapo}/{self.current_pic}")
        self.append_order(self.current_pic)
        shutil.move(f"{self.diapo}/{self.current_pic}",
                    f"{self.recent}/{self.current_pic}")
        self.reload_order()

    # --- button actions ---------------------------------------------------

    def next_pic(self):
        """A button: forward through history, or a new picture when at the end."""
        at_end = self.cursor in (self.line_count, self.line_count - 1)
        if at_end:
            self.show_new_picture()
        else:
            self.cursor += 1
            self.current_pic = self.order_lines[self.cursor]
            self.display(f"{self.save}/{self.current_pic}")
        self.busy = False

    def previous_pic(self):
        """B button: walk back through the display history."""
        self.cursor -= 1
        if self.cursor >= 0:
            pic = self.order_lines[self.cursor]
            if pic == self.current_pic:
                self.cursor -= 1
                if self.cursor < 0:
                    # Walked past the oldest entry: report the end of history
                    # rather than wrapping round to the newest picture.
                    self.cursor = -1
                    self.current_pic = ""
                    self.show_asset("histo_fin.jpg")
                    self.busy = False
                    return
                pic = self.order_lines[self.cursor]
            self.current_pic = pic
            self.display(f"{self.save}/{pic}")
        elif self.cursor == -1:
            self.current_pic = ""
            self.show_asset("histo_fin.jpg")
        else:
            self.cursor = -1
        self.busy = False

    def clean_screen(self):
        """C button: run the ghost-clearing cycle."""
        exec(open(f"{self.home}/clean.py").read())
        self.current_pic = ""
        self.busy = False

    def _wait_for_confirmation(self):
        """Block until D confirms, A cancels, or the prompt times out.

        Returns the pin that was pressed, or None on timeout. Buttons are active
        low, so a reading of 0 means pressed.
        """
        start = time.time()
        while time.time() - start < CONFIRM_TIMEOUT_SECONDS:
            if not self.gpio.input(BUTTON_NEXT):
                return BUTTON_NEXT
            if not self.gpio.input(BUTTON_DELETE):
                return BUTTON_DELETE
            time.sleep(0.001)
        return None

    def delete_pic(self):
        """D button: delete the picture on screen, after a confirmation."""
        if not self.current_pic:
            self.show_asset("no_image.jpg")
            self.current_pic = ""
            self.busy = False
            return

        was_live = self.cursor == self.line_count
        self.show_asset("sure_delete.jpg")

        if self._wait_for_confirmation() != BUTTON_DELETE:
            # Cancelled or timed out: put the picture back on screen.
            self.display(f"{self.save}/{self.current_pic}")
            self.busy = False
            return

        doomed = self.current_pic
        if os.path.exists(f"{self.save}/{doomed}"):
            os.remove(f"{self.save}/{doomed}")
        if os.path.exists(f"{self.diapo}/{doomed}"):
            os.remove(f"{self.diapo}/{doomed}")
        elif os.path.exists(f"{self.recent}/{doomed}"):
            os.remove(f"{self.recent}/{doomed}")

        removed_before = self.rewrite_order(doomed)
        cursor = self.cursor
        self.reload_order()
        if not was_live:
            # Keep pointing at the same place in the shortened history.
            self.cursor = max(0, cursor - removed_before)

        self.current_pic = ""
        self.show_asset("image_suprimee.jpg")
        self.busy = False

    # --- dispatch ---------------------------------------------------------

    def handle_button(self, pin):
        """GPIO callback. Ignores presses while another action is still running."""
        if self.busy:
            return
        self.busy = True
        return {
            BUTTON_NEXT: self.next_pic,
            BUTTON_PREVIOUS: self.previous_pic,
            BUTTON_CLEAN: self.clean_screen,
            BUTTON_DELETE: self.delete_pic,
        }[pin]
