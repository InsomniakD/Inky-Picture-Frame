#!/usr/bin/env python3
"""The command set, and the dispatcher that runs it.

This is the whole API surface the app talks to. It knows nothing about sockets:
a request is a command name, an args dict and optional payload bytes, whichever
transport carried it. That is what makes the Wi-Fi and Bluetooth paths provably
identical — they share this code rather than reimplementing it.

Commands are named ``area.verb``. Anything that changes what is on the panel
redraws it before returning, so the app never has to ask twice.
"""

import threading
import time

from . import imaging, updater
from .hardware import PanelError, host_status
from .library import Library, LibraryError

PROTOCOL_COMMANDS = (
    "status.get",
    "photo.list", "photo.thumb", "photo.get", "photo.add", "photo.delete",
    "photo.reorder", "photo.show",
    "display.next", "display.previous", "display.mode", "display.clean",
    "display.saturation", "display.refresh",
    "power.reboot", "power.shutdown", "power.sleep", "power.stay_awake",
    "power.restart_service",
    "update.check", "update.apply",
)


class CommandError(Exception):
    """A command failed in a way the app should show the user."""


class Context:
    """Everything the commands act on, injected so tests can supply fakes."""

    def __init__(self, home, library=None, panel=None, power=None,
                 repo=updater.DEFAULT_REPO, clock=time.time):
        self.home = home
        self.library = library if library is not None else Library(home)
        self.panel = panel
        self.power = power
        self.repo = repo
        self.clock = clock
        self.lock = threading.RLock()

    def redraw(self):
        """Put the library's current photo on the panel."""
        name = self.library.current
        if name is None:
            self.panel.show_asset("no_image.jpg")
            return None
        self.panel.show(self.library.path_of(name))
        return name


def _require(args, key):
    if key not in args:
        raise CommandError("missing argument: %s" % key)
    return args[key]


def _names_arg(args):
    names = _require(args, "names")
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise CommandError("'names' must be a list of strings")
    return names


# --- handlers -------------------------------------------------------------
# Each returns (result_dict, payload_bytes).

def cmd_status_get(ctx, args, payload):
    lib = ctx.library
    status = {
        "version": updater.current_version(ctx.home),
        "photos": len(lib),
        "current": lib.current,
        "mode": lib.mode,
        "saturation": getattr(ctx.panel, "saturation", None),
        "storage": lib.free_space(),
        "power": ctx.power.next_wake(),
        "awake_until": int(getattr(ctx.power, "awake_until", 0)),
        "time": int(ctx.clock()),
    }
    status.update(host_status())
    return status, b""


def cmd_photo_list(ctx, args, payload):
    return ctx.library.describe_all(), b""


def cmd_photo_thumb(ctx, args, payload):
    name = _require(args, "name")
    try:
        return {"name": name, "type": "image/jpeg"}, ctx.library.thumbnail(name)
    except LibraryError as exc:
        raise CommandError(str(exc))


def cmd_photo_get(ctx, args, payload):
    name = _require(args, "name")
    try:
        path = ctx.library.path_of(name)
        with open(path, "rb") as handle:
            return {"name": name, "type": "image/jpeg"}, handle.read()
    except (LibraryError, OSError) as exc:
        raise CommandError(str(exc))


def cmd_photo_add(ctx, args, payload):
    if not payload:
        raise CommandError("no image data was sent")
    name = args.get("name") or "photo.jpg"
    if not name.lower().endswith((".jpg", ".jpeg")):
        name = name.rsplit(".", 1)[0] + ".jpg"
    try:
        prepared = imaging.prepare(payload)
    except imaging.ImageError as exc:
        raise CommandError(str(exc))
    try:
        stored = ctx.library.add(name, prepared, position=args.get("position"))
    except LibraryError as exc:
        raise CommandError(str(exc))

    result = {"name": stored, "count": len(ctx.library)}
    if args.get("show"):
        ctx.library.set_current(stored)
        ctx.redraw()
        result["current"] = stored
    return result, b""


def cmd_photo_delete(ctx, args, payload):
    names = _names_arg(args)
    was_showing = ctx.library.current
    try:
        removed = ctx.library.remove(names)
    except LibraryError as exc:
        raise CommandError(str(exc))
    result = {"removed": removed, "count": len(ctx.library)}
    if was_showing in removed:
        result["current"] = ctx.redraw()
    return result, b""


def cmd_photo_reorder(ctx, args, payload):
    names = _names_arg(args)
    try:
        return {"order": ctx.library.reorder(names)}, b""
    except LibraryError as exc:
        raise CommandError(str(exc))


def cmd_photo_show(ctx, args, payload):
    name = _require(args, "name")
    try:
        ctx.library.set_current(name)
    except LibraryError as exc:
        raise CommandError(str(exc))
    return {"current": ctx.redraw()}, b""


def cmd_display_next(ctx, args, payload):
    ctx.library.next()
    return {"current": ctx.redraw()}, b""


def cmd_display_previous(ctx, args, payload):
    ctx.library.previous()
    return {"current": ctx.redraw()}, b""


def cmd_display_mode(ctx, args, payload):
    try:
        return {"mode": ctx.library.set_mode(_require(args, "mode"))}, b""
    except LibraryError as exc:
        raise CommandError(str(exc))


def cmd_display_clean(ctx, args, payload):
    ctx.panel.clean()
    return {"current": ctx.redraw()}, b""


def cmd_display_saturation(ctx, args, payload):
    try:
        value = ctx.panel.set_saturation(_require(args, "value"))
    except (PanelError, TypeError, ValueError) as exc:
        raise CommandError(str(exc))
    if args.get("refresh", True):
        ctx.redraw()
    return {"saturation": value}, b""


def cmd_display_refresh(ctx, args, payload):
    return {"current": ctx.redraw()}, b""


def cmd_power_stay_awake(ctx, args, payload):
    minutes = args.get("minutes", 10)
    if not isinstance(minutes, (int, float)) or not 1 <= minutes <= 120:
        raise CommandError("minutes must be between 1 and 120")
    return ctx.power.stay_awake(minutes, clock=ctx.clock), b""


def cmd_power_reboot(ctx, args, payload):
    ctx.power.reboot()
    return {"rebooting": True}, b""


def cmd_power_shutdown(ctx, args, payload):
    ctx.power.shutdown()
    return {"shutting_down": True}, b""


def cmd_power_sleep(ctx, args, payload):
    ctx.power.sleep_now()
    return {"sleeping": True}, b""


def cmd_power_restart_service(ctx, args, payload):
    ctx.power.restart_service()
    return {"restarting": True}, b""


def cmd_update_check(ctx, args, payload):
    try:
        return updater.check(ctx.home, repo=ctx.repo), b""
    except updater.UpdateError as exc:
        raise CommandError(str(exc))


def cmd_update_apply(ctx, args, payload):
    try:
        return updater.apply(ctx.home, repo=ctx.repo,
                             version=args.get("version")), b""
    except updater.UpdateError as exc:
        raise CommandError(str(exc))


HANDLERS = {
    "status.get": cmd_status_get,
    "photo.list": cmd_photo_list,
    "photo.thumb": cmd_photo_thumb,
    "photo.get": cmd_photo_get,
    "photo.add": cmd_photo_add,
    "photo.delete": cmd_photo_delete,
    "photo.reorder": cmd_photo_reorder,
    "photo.show": cmd_photo_show,
    "display.next": cmd_display_next,
    "display.previous": cmd_display_previous,
    "display.mode": cmd_display_mode,
    "display.clean": cmd_display_clean,
    "display.saturation": cmd_display_saturation,
    "display.refresh": cmd_display_refresh,
    "power.reboot": cmd_power_reboot,
    "power.shutdown": cmd_power_shutdown,
    "power.sleep": cmd_power_sleep,
    "power.stay_awake": cmd_power_stay_awake,
    "power.restart_service": cmd_power_restart_service,
    "update.check": cmd_update_check,
    "update.apply": cmd_update_apply,
}


def dispatch(ctx, cmd, args=None, payload=b""):
    """Run one command. Returns ``(ok, result_or_error, payload)``.

    Never raises for an ordinary failure: a bad request from the app should
    produce an error the app can display, not drop the connection.
    """
    handler = HANDLERS.get(cmd)
    if handler is None:
        return False, {"message": "unknown command: %s" % cmd}, b""

    try:
        # One command at a time. The panel takes seconds to refresh and the
        # manifest is rewritten on nearly every call, so two phones (or a phone
        # and a button press) must not interleave.
        with ctx.lock:
            result, out = handler(ctx, args or {}, payload or b"")
        return True, result, out
    except CommandError as exc:
        return False, {"message": str(exc)}, b""
    except Exception as exc:                     # noqa: BLE001
        return False, {"message": "%s: %s" % (type(exc).__name__, exc)}, b""
