#!/usr/bin/env python3
"""Thin wrappers over the panel and the power schedule.

Everything that touches real hardware lives behind these two small interfaces,
each with a fake alongside it. That is what lets the command layer be tested on
a laptop: the Pi-only imports (``inky``, ``RPi.GPIO``) happen inside methods, so
importing this module on a development machine is harmless.
"""

import os
import subprocess
import time


class PanelError(Exception):
    pass


class Panel:
    """The Inky Impression e-paper display."""

    def __init__(self, home, saturation=0.5):
        self.home = home
        self.saturation = saturation
        self._inky = None

    def _device(self):
        if self._inky is None:
            from inky.inky_uc8159 import Inky
            self._inky = Inky()
        return self._inky

    def show(self, path):
        from PIL import Image
        inky = self._device()
        # Close the file before returning: photos get moved and deleted, and
        # this process is long-lived, so a leaked handle per photo accumulates.
        with Image.open(path) as picture:
            picture.load()
            inky.set_image(picture, saturation=self.saturation)
            inky.show()

    def show_asset(self, name):
        self.show(os.path.join(self.home, "img", name))

    def set_saturation(self, value):
        value = float(value)
        if not 0.0 <= value <= 1.0:
            raise PanelError("saturation must be between 0 and 1")
        self.saturation = value
        return self.saturation

    def clean(self):
        """Run the de-ghosting cycle: red, black, white, twice."""
        from PIL import Image
        inky = self._device()
        for border, asset, pause in (
                (4, "redC.jpg", 3), (0, "blackC.jpg", 3), (1, "whiteC.jpg", 2)):
            for _ in range(2):
                inky.set_border(border)
                with Image.open(os.path.join(self.home, "img", asset)) as img:
                    img.load()
                    inky.set_image(img)
                    inky.show()
                time.sleep(pause)


class FakePanel:
    """Records what would have been displayed. Used by the tests."""

    def __init__(self, home="/fake", saturation=0.5):
        self.home = home
        self.saturation = saturation
        self.shown = []
        self.cleans = 0

    def show(self, path):
        self.shown.append(path)

    def show_asset(self, name):
        self.shown.append("asset:" + name)

    def set_saturation(self, value):
        value = float(value)
        if not 0.0 <= value <= 1.0:
            raise PanelError("saturation must be between 0 and 1")
        self.saturation = value
        return self.saturation

    def clean(self):
        self.cleans += 1


class Power:
    """Reboot, shutdown, and the Witty Pi wake/sleep schedule.

    The frame normally sleeps within a couple of minutes of waking. While a
    phone is connected that is useless, so :meth:`stay_awake` books a later
    shutdown using the same scripts the buttons already use.
    """

    # Existing scripts, and roughly how long each keeps the frame up.
    SHORT_WINDOW = "add_startup_shutdown_3min_15min.sh"
    EXTENDED_WINDOW = "add_startup_shutdown_4min_14min.sh"
    NIGHT = "add_startup_shutdown_night.sh"

    def __init__(self, home, runner=subprocess.call):
        self.home = home
        self.schedules = os.path.join(home, "schedules")
        self.runner = runner
        self.awake_until = 0.0

    def _script(self, name):
        return self.runner([os.path.join(self.schedules, name)])

    def stay_awake(self, minutes=10, clock=time.time):
        """Push the shutdown back so a transfer has time to finish.

        The Witty Pi scripts book fixed windows rather than arbitrary ones, so
        this re-arms the longest available window and records until when the
        frame is expected to be up. Called on every connection.
        """
        self._script(self.EXTENDED_WINDOW)
        self.awake_until = clock() + minutes * 60
        return {"awake_until": int(self.awake_until), "minutes": minutes}

    def reboot(self):
        return self.runner(["sudo", "reboot"])

    def shutdown(self):
        return self.runner(["sudo", "shutdown", "-h", "now"])

    def sleep_now(self):
        """Return to the normal short cycle and power off promptly."""
        self._script(self.SHORT_WINDOW)
        return self.runner(["sudo", "shutdown", "-h", "now"])

    def restart_service(self):
        return self.runner(["sudo", "systemctl", "restart", "inky-service"])

    def next_wake(self):
        """Best-effort read of the Witty Pi startup time, for the app to show."""
        try:
            out = subprocess.check_output(
                [os.path.join(self.schedules, "view_shutdown_startup.sh")],
                stderr=subprocess.DEVNULL, timeout=10).decode("utf-8", "replace")
            lines = [l.strip() for l in out.splitlines() if l.strip()]
            return {"shutdown": lines[0] if lines else None,
                    "startup": lines[1] if len(lines) > 1 else None}
        except Exception:
            return {"shutdown": None, "startup": None}


class FakePower:
    """Records power actions instead of performing them."""

    def __init__(self, home="/fake"):
        self.home = home
        self.calls = []
        self.awake_until = 0.0

    def stay_awake(self, minutes=10, clock=time.time):
        self.calls.append(("stay_awake", minutes))
        self.awake_until = clock() + minutes * 60
        return {"awake_until": int(self.awake_until), "minutes": minutes}

    def reboot(self):
        self.calls.append(("reboot",))

    def shutdown(self):
        self.calls.append(("shutdown",))

    def sleep_now(self):
        self.calls.append(("sleep_now",))

    def restart_service(self):
        self.calls.append(("restart_service",))

    def next_wake(self):
        return {"shutdown": "24 12:30:00", "startup": "24 12:45:00"}


def host_status():
    """Uptime, hostname and Wi-Fi signal, for the app's status screen."""
    info = {"hostname": None, "uptime_seconds": None, "wifi_signal_dbm": None}
    try:
        import socket
        info["hostname"] = socket.gethostname()
    except Exception:
        pass
    try:
        with open("/proc/uptime") as handle:
            info["uptime_seconds"] = int(float(handle.read().split()[0]))
    except Exception:
        pass
    try:
        with open("/proc/net/wireless") as handle:
            for line in handle.readlines()[2:]:
                parts = line.split()
                if len(parts) > 3:
                    info["wifi_signal_dbm"] = int(float(parts[3].rstrip(".")))
                    break
    except Exception:
        pass
    return info
