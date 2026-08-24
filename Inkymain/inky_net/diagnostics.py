#!/usr/bin/env python3
"""A status screen on the panel, and logging that survives losing power.

Bring-up is otherwise blind. The frame has no console, no status LED you can
read from across the room, and it powers off a couple of minutes after booting —
so when nothing appears, there is nothing to go on. Drawing the essentials on
the panel itself turns "it doesn't work" into "it has no IP address".

The logging half exists because the Witty Pi cuts power at the wall rather than
asking systemd nicely. journald buffers, so the last few seconds before a
power-off — exactly the ones you want — can be missing. This adds a file handler
that flushes every record, so what is on disk is what actually happened.
"""

import logging
import logging.handlers
import os
import socket
import time

LOG_NAME = "inky.log"
LOG_MAX_BYTES = 256 * 1024      # small: this lives on an SD card
LOG_BACKUPS = 2

PANEL_SIZE = (600, 448)
BACKGROUND = (255, 255, 255)
INK = (0, 0, 0)
MUTED = (110, 110, 110)
ALERT = (170, 30, 30)


class FlushingFileHandler(logging.handlers.RotatingFileHandler):
    """Rotating file handler that flushes after every record.

    Buffering would lose the tail of the log at exactly the moment it matters,
    because the board is not shut down so much as unplugged.
    """

    def emit(self, record):
        super().emit(record)
        try:
            self.flush()
            os.fsync(self.stream.fileno())
        except (OSError, ValueError, AttributeError):
            pass       # a log that cannot flush must never take the frame down


def setup_logging(home, verbose=False):
    """Log to the journal and to a small rotating file in ``home``."""
    level = logging.DEBUG if verbose else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)

    formatter = logging.Formatter(
        "%(asctime)s %(name)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)

    try:
        handler = FlushingFileHandler(
            os.path.join(home, LOG_NAME), maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUPS, encoding="utf-8")
        handler.setFormatter(formatter)
        root.addHandler(handler)
    except OSError as exc:
        root.warning("could not open the log file: %s", exc)
    return root


# --------------------------------------------------------------- the screen --

def collect(home, library, power, paired, transports, version):
    """Gather what someone standing in front of the frame needs to know."""
    from . import pairing

    lines = []
    problems = []

    address = pairing.local_ip()
    if address.startswith("127."):
        problems.append("No network address - check Wi-Fi")
    lines.append(("Address", "%s:8765" % address))

    mac = pairing.bluetooth_address()
    lines.append(("Bluetooth", mac or "unavailable"))
    if not mac and "bluetooth" in transports:
        problems.append("Bluetooth enabled but no adapter found")

    lines.append(("Version", version))
    lines.append(("Photos", str(len(library))))
    lines.append(("Paired", "yes" if paired else "no - hold B+C"))
    if not paired:
        problems.append("Not paired with any phone yet")
    if len(library) == 0:
        problems.append("No photos yet - send some from the app")

    schedule = power.next_wake()
    lines.append(("Next wake", schedule.get("startup") or "not scheduled"))
    lines.append(("Next sleep", schedule.get("shutdown") or "not scheduled"))
    if not schedule.get("startup"):
        problems.append("No wake time set - is Witty Pi installed?")

    lines.append(("Host", socket.gethostname()))
    lines.append(("Time", time.strftime("%Y-%m-%d %H:%M")))

    year = time.localtime().tm_year
    if year < 2020:
        problems.append("Clock is wrong - requests will fail to authenticate")

    return lines, problems


def render(lines, problems, size=PANEL_SIZE):
    """Draw the status screen."""
    from PIL import Image, ImageDraw

    canvas = Image.new("RGB", size, BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    title_font, font, small = _fonts()

    draw.text((24, 18), "Inky Picture Frame", font=title_font, fill=INK)
    draw.line((24, 52, size[0] - 24, 52), fill=MUTED, width=1)

    y = 66
    for label, value in lines:
        draw.text((24, y), label, font=small, fill=MUTED)
        draw.text((150, y), str(value), font=font, fill=INK)
        y += 26

    if problems:
        y = max(y + 8, size[1] - 20 - 22 * len(problems))
        draw.line((24, y - 10, size[0] - 24, y - 10), fill=MUTED, width=1)
        for problem in problems[:5]:
            draw.text((24, y), "! " + problem, font=small, fill=ALERT)
            y += 22

    return canvas


def _fonts():
    from PIL import ImageFont
    bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    plain = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    try:
        if os.path.exists(bold) and os.path.exists(plain):
            return (ImageFont.truetype(bold, 28),
                    ImageFont.truetype(plain, 18),
                    ImageFont.truetype(plain, 15))
    except OSError:
        pass
    default = ImageFont.load_default()
    return default, default, default


def show(panel, home, library, power, paired, transports, version):
    """Render the status screen and put it on the panel. Returns the problems."""
    lines, problems = collect(home, library, power, paired, transports, version)
    image = render(lines, problems)
    path = os.path.join(home, "img", "status.jpg")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, "JPEG", quality=92)
    panel.show(path)
    return problems
