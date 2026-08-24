#!/usr/bin/env python3
"""The frame's one long-running process.

Replaces the three programs the e-mail workflow needed (Check_mail.py, then
diapo_eink.py, then fonction_button.py). This owns the panel, the buttons and
both network transports, so there is a single source of truth about what is on
screen and no more killing one process from another to hand over the display.

Run it::

    python3 inky_service.py                 # normal operation
    python3 inky_service.py --pair          # re-show the pairing QR
    python3 inky_service.py --no-bluetooth  # Wi-Fi only
    python3 inky_service.py --no-wifi       # Bluetooth only

Bear in mind the frame is only awake for a couple of minutes at a time unless
something keeps it up; every authenticated request and every button press pushes
the scheduled shutdown back so a transfer is not cut off half way.
"""

import argparse
import logging
import os
import signal
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from inky_net import diagnostics, pairing, server, updater  # noqa: E402
from inky_net.commands import Context, dispatch        # noqa: E402
from inky_net.hardware import Panel, Power             # noqa: E402
from inky_net.library import Library                   # noqa: E402

log = logging.getLogger("inky")

DEFAULT_HOME = "/home/pi/Inky"
KEEP_AWAKE_MINUTES = 10


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Inky Picture Frame service")
    parser.add_argument("--home", default=os.environ.get("INKY_HOME", DEFAULT_HOME),
                        help="installation directory (default: %(default)s)")
    parser.add_argument("--port", type=int, default=server.DEFAULT_TCP_PORT,
                        help="TCP port for Wi-Fi clients")
    parser.add_argument("--channel", type=int, default=server.DEFAULT_RFCOMM_CHANNEL,
                        help="RFCOMM channel for Bluetooth clients")
    parser.add_argument("--pair", action="store_true",
                        help="show the pairing QR at start-up")
    parser.add_argument("--reset-pairing", action="store_true",
                        help="generate a new secret, unpairing every phone")
    parser.add_argument("--no-wifi", action="store_true", help="disable the TCP transport")
    parser.add_argument("--no-bluetooth", action="store_true",
                        help="disable the Bluetooth transport")
    parser.add_argument("--no-buttons", action="store_true",
                        help="do not touch the GPIO buttons")
    parser.add_argument("--repo", default=updater.DEFAULT_REPO,
                        help="GitHub repo to check for updates")
    parser.add_argument("--diagnostics", action="store_true",
                        help="show the status screen at start-up and exit")
    parser.add_argument("--verbose", action="store_true")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)

    home = os.path.abspath(args.home)
    if not os.path.isdir(home):
        logging.basicConfig(level=logging.INFO)
        log.error("no such directory: %s", home)
        return 2

    # Log to a file as well as the journal: the Witty Pi cuts power rather than
    # shutting down, so journald can lose the last seconds before a power-off.
    diagnostics.setup_logging(home, verbose=args.verbose)

    panel = Panel(home)
    power = Power(home)
    library = Library(home)
    ctx = Context(home, library=library, panel=panel, power=power, repo=args.repo)

    if args.reset_pairing:
        pairing.reset(home)
        log.warning("pairing reset - every previously paired phone is now refused")
    creds = pairing.load(home)
    first_run = creds is None
    if first_run:
        creds = pairing.load_or_create(home)
        log.info("this frame has not been paired yet")

    def keep_awake():
        power.stay_awake(KEEP_AWAKE_MINUTES, clock=time.time)

    def show_pairing():
        try:
            uri = pairing.show_pairing_screen(panel, home, creds, port=args.port)
            log.info("pairing screen displayed: %s", uri.split("&s=")[0] + "&s=...")
        except Exception:
            log.exception("could not show the pairing screen")

    version = updater.current_version(home)
    log.info("Inky Picture Frame %s in %s", version, home)

    transports = []
    if not args.no_wifi:
        transports.append(server.WifiServer(ctx, creds["secret"], port=args.port,
                                            on_activity=keep_awake))
    if not args.no_bluetooth:
        if server.BluetoothServer.available():
            transports.append(server.BluetoothServer(ctx, creds["secret"],
                                                     channel=args.channel,
                                                     on_activity=keep_awake))
        else:
            log.warning("Bluetooth is unavailable on this system; skipping it")

    if not transports:
        log.error("both transports are disabled - nothing to do")
        return 2

    for transport in transports:
        transport.start()

    beacon = None
    if not args.no_wifi:
        beacon = server.Beacon(creds.get("name", "inky"), tcp_port=args.port,
                               version=version).start()

    button_panel = None
    if not args.no_buttons:
        button_panel = _wire_buttons(ctx, keep_awake, show_pairing)

    # Draw something immediately: an unpaired frame shows how to pair it, an
    # empty one says so, otherwise put the current photo back up after a reboot.
    transport_names = [t.name.replace("Server", "").lower() for t in transports]

    def show_status():
        """Put the address, version and any problems on the panel."""
        try:
            problems = diagnostics.show(panel, home, library, power,
                                        paired=not first_run,
                                        transports=transport_names, version=version)
            for problem in problems:
                log.warning("diagnostics: %s", problem)
            return problems
        except Exception:
            log.exception("could not draw the status screen")
            return []

    if args.diagnostics:
        show_status()
        for transport in transports:
            transport.stop()
        if beacon is not None:
            beacon.stop()
        return 0

    if first_run or args.pair:
        show_pairing()
    elif len(library) == 0:
        # An empty frame showing "no image" tells you nothing useful. The status
        # screen tells you its address, so you can go and send it something.
        log.info("no photos yet - showing the status screen")
        show_status()
    else:
        try:
            ctx.redraw()
        except Exception:
            log.exception("could not draw the current photo; showing status instead")
            show_status()

    stopping = threading.Event()

    def handle_signal(signum, frame):
        log.info("signal %s received, shutting down", signum)
        stopping.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    try:
        while not stopping.is_set():
            stopping.wait(1.0)
    finally:
        for transport in transports:
            transport.stop()
        if beacon is not None:
            beacon.stop()
        if button_panel is not None:
            _cleanup_gpio()
    log.info("stopped")
    return 0


def _wire_buttons(ctx, keep_awake, show_pairing):
    """Set up the GPIO buttons, or carry on without them if that fails."""
    try:
        import RPi.GPIO as GPIO
        from inky_net.buttons import ButtonPanel
    except ImportError as exc:
        log.warning("buttons unavailable (%s); continuing without them", exc)
        return None
    try:
        panel = ButtonPanel(ctx, GPIO, dispatch, on_activity=keep_awake,
                            on_pair_request=show_pairing)
        panel.setup()
        log.info("buttons ready")
        return panel
    except Exception:
        log.exception("could not set up the buttons; continuing without them")
        return None


def _cleanup_gpio():
    try:
        import RPi.GPIO as GPIO
        GPIO.cleanup()
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
