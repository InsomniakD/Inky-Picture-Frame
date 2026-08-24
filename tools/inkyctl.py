#!/usr/bin/env python3
"""Command-line client for the frame — a laptop stand-in for the phone app.

Speaks the same protocol over the same transports, so it is the quickest way to
bring a frame up, and the quickest way to tell whether a problem is in the
service or in the app.

    inkyctl pair inky://pair?...        store a frame (paste the QR contents)
    inkyctl discover                    find frames on the network
    inkyctl status                      version, storage, schedule, signal
    inkyctl ls                          the library, in display order
    inkyctl send photo.jpg [more...]    resize and upload
    inkyctl show beach.jpg              put a photo on the panel
    inkyctl rm a.jpg b.jpg              delete photos
    inkyctl mv beach.jpg 0              move a photo in the order
    inkyctl next | prev | clean         drive the display
    inkyctl mode sequential|random
    inkyctl saturation 0.6
    inkyctl awake 15 | sleep | reboot | shutdown | restart
    inkyctl update [--apply]            check, then optionally install
    inkyctl get beach.jpg -o out.jpg    download a photo
    inkyctl watch                       poll until the frame wakes, then report

Frames are remembered in ~/.config/inky/frames.json (0600 — it holds secrets).
"""

import argparse
import json
import os
import socket
import stat
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
INKYMAIN = os.path.join(os.path.dirname(HERE), "Inkymain")
if INKYMAIN not in sys.path:
    sys.path.insert(0, INKYMAIN)

from inky_net import protocol  # noqa: E402

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "inky")
CONFIG_PATH = os.path.join(CONFIG_DIR, "frames.json")

DEFAULT_PORT = 8765
DEFAULT_CHANNEL = 3
DISCOVERY_PORT = 45454
DISCOVERY_PROBE = b"INKY-DISCOVER-1"


class Error(Exception):
    """Something the user should see, without a traceback."""


# ------------------------------------------------------------- stored frames --

def load_frames():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_frames(frames):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as handle:
        json.dump(frames, handle, indent=1)
    os.chmod(CONFIG_PATH, stat.S_IRUSR | stat.S_IWUSR)


def pick_frame(name=None):
    frames = load_frames()
    if not frames:
        raise Error("no frames paired yet - run 'inkyctl pair inky://pair?...' first")
    if name:
        if name not in frames:
            raise Error("no frame called %r (have: %s)" % (name, ", ".join(frames)))
        return name, frames[name]
    if len(frames) == 1:
        return next(iter(frames.items()))
    raise Error("several frames paired; pass --frame (have: %s)" % ", ".join(frames))


def parse_pair_uri(uri):
    from urllib.parse import parse_qs, urlparse
    parsed = urlparse(uri)
    if parsed.scheme != "inky" or parsed.netloc != "pair":
        raise Error("that is not an inky:// pairing link")
    q = parse_qs(parsed.query)
    secret = (q.get("s") or [None])[0]
    if not secret:
        raise Error("the pairing link carries no key")
    return {
        "name": (q.get("n") or ["inky"])[0],
        "secret": secret,
        "host": (q.get("h") or [None])[0],
        "port": int((q.get("p") or [DEFAULT_PORT])[0]),
        "bt_mac": (q.get("b") or [None])[0],
    }


# ---------------------------------------------------------------- transports --

def connect(frame, prefer=None):
    """Open a stream to the frame, preferring Wi-Fi and falling back to Bluetooth."""
    order = []
    if prefer == "bluetooth":
        order = ["bluetooth", "wifi"]
    elif prefer == "wifi":
        order = ["wifi"]
    else:
        order = ["wifi", "bluetooth"]

    errors = []
    for kind in order:
        try:
            if kind == "wifi" and frame.get("host"):
                sock = socket.create_connection(
                    (frame["host"], frame.get("port", DEFAULT_PORT)), timeout=8)
                sock.settimeout(120)
                return sock
            if kind == "bluetooth" and frame.get("bt_mac"):
                if not hasattr(socket, "AF_BLUETOOTH"):
                    raise Error("this machine's Python has no Bluetooth support")
                sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                                     socket.BTPROTO_RFCOMM)
                sock.settimeout(20)
                sock.connect((frame["bt_mac"], DEFAULT_CHANNEL))
                sock.settimeout(120)
                return sock
        except Exception as exc:
            errors.append("%s: %s" % (kind, exc))
    raise Error("could not reach the frame (%s)" % "; ".join(errors or ["no address known"]))


def call(frame, cmd, args=None, payload=b"", prefer=None, signed=True):
    """Send one command and return (result, payload)."""
    sock = connect(frame, prefer)
    try:
        with sock.makefile("rwb", buffering=0) as stream:
            header, body = protocol.build_request(
                cmd, args, payload, secret=frame["secret"] if signed else None)
            stream.write(protocol.encode(header, body))
            stream.flush()
            message = protocol.decode(stream)
            if message is None:
                raise Error("the frame closed the connection without replying")
            reply, out = message
            if not reply.get("ok"):
                raise Error(reply.get("error", {}).get("message", "the frame refused"))
            return reply.get("result", {}), out
    finally:
        sock.close()


# --------------------------------------------------------------- formatting --

def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.0f%s" % (n, unit) if unit == "B" else "%.1f%s" % (n, unit)
        n /= 1024.0
    return "%.1fTB" % n


def prepare_photo(path):
    """Resize on this machine, exactly as the app does, before sending."""
    from inky_net import imaging
    with open(path, "rb") as handle:
        return imaging.prepare(handle.read())


# ---------------------------------------------------------------- commands ---

def cmd_pair(args):
    info = parse_pair_uri(args.uri)
    frames = load_frames()
    name = args.name or info["name"]
    frames[name] = info
    save_frames(frames)
    print("paired with %r" % name)
    print("  address   : %s:%s" % (info["host"], info["port"]))
    print("  bluetooth : %s" % (info["bt_mac"] or "not advertised"))
    print("  stored in : %s (0600)" % CONFIG_PATH)


def cmd_forget(args):
    frames = load_frames()
    if args.name not in frames:
        raise Error("no frame called %r" % args.name)
    del frames[args.name]
    save_frames(frames)
    print("forgotten %r" % args.name)


def cmd_frames(args):
    frames = load_frames()
    if not frames:
        print("no frames paired")
        return
    for name, frame in frames.items():
        print("%-16s %s:%s  bt=%s" % (name, frame.get("host"), frame.get("port"),
                                      frame.get("bt_mac") or "-"))


def cmd_discover(args):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.5)
    found = {}
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        try:
            sock.sendto(DISCOVERY_PROBE, ("255.255.255.255", DISCOVERY_PORT))
        except OSError:
            pass
        try:
            while True:
                data, addr = sock.recvfrom(1024)
                try:
                    info = json.loads(data.decode("utf-8"))
                except ValueError:
                    continue
                if info.get("service") == "inky-picture-frame":
                    found[addr[0]] = info
        except socket.timeout:
            pass
    sock.close()
    if not found:
        print("no frame answered - it is probably asleep, try again in a few minutes")
        return 1
    for host, info in found.items():
        print("%-16s %-16s v%s  port %s"
              % (host, info.get("name"), info.get("version"), info.get("port")))
    print("\nDiscovery finds frames but never their key - that only appears on the panel.")
    return 0


def cmd_status(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "status.get", prefer=args.transport)
    storage = result.get("storage", {})
    power = result.get("power", {})
    print("version    : %s" % result.get("version"))
    print("photos     : %s" % result.get("photos"))
    print("showing    : %s" % (result.get("current") or "nothing"))
    print("mode       : %s" % result.get("mode"))
    print("saturation : %s" % result.get("saturation"))
    print("storage    : %s free of %s"
          % (human_bytes(storage.get("free", 0)), human_bytes(storage.get("total", 0))))
    if result.get("uptime_seconds") is not None:
        print("uptime     : %d min" % (result["uptime_seconds"] // 60))
    if result.get("wifi_signal_dbm") is not None:
        print("wifi       : %s dBm" % result["wifi_signal_dbm"])
    print("next sleep : %s" % (power.get("shutdown") or "not scheduled"))
    print("next wake  : %s" % (power.get("startup") or "not scheduled"))
    drift = int(time.time()) - int(result.get("time", 0))
    marker = "  <-- clock drift will break signing" if abs(drift) > 60 else ""
    print("clock skew : %+ds%s" % (drift, marker))


def cmd_ls(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "photo.list", prefer=args.transport)
    photos = result.get("photos", [])
    if not photos:
        print("the frame has no photos")
        return
    print("%-4s %-30s %-11s %8s" % ("#", "name", "size", "bytes"))
    for photo in photos:
        marker = "*" if photo["name"] == result.get("current") else " "
        print("%-4s%s%-30s %-11s %8s"
              % (photo.get("index"), marker, photo["name"],
                 "%sx%s" % (photo.get("w"), photo.get("h")),
                 human_bytes(photo.get("bytes", 0))))
    print("\n%d photo(s), mode=%s, * = on screen"
          % (result.get("count", len(photos)), result.get("mode")))


def cmd_send(args):
    _, frame = pick_frame(args.frame)
    if args.stay_awake:
        call(frame, "power.stay_awake", {"minutes": args.stay_awake},
             prefer=args.transport)
    sent = 0
    started = time.time()
    for path in args.paths:
        if not os.path.isfile(path):
            print("  skip %s (not a file)" % path)
            continue
        try:
            data = prepare_photo(path)
        except Exception as exc:
            print("  fail %s (%s)" % (os.path.basename(path), exc))
            continue
        cmd_args = {"name": os.path.basename(path)}
        if args.show and path == args.paths[-1]:
            cmd_args["show"] = True
        result, _ = call(frame, "photo.add", cmd_args, data, prefer=args.transport)
        print("  sent %s -> %s (%s)"
              % (os.path.basename(path), result["name"], human_bytes(len(data))))
        sent += 1
    print("\n%d photo(s) in %.1fs" % (sent, time.time() - started))
    return 0 if sent else 1


def cmd_get(args):
    _, frame = pick_frame(args.frame)
    _, payload = call(frame, "photo.get", {"name": args.name}, prefer=args.transport)
    out = args.output or args.name
    with open(out, "wb") as handle:
        handle.write(payload)
    print("wrote %s (%s)" % (out, human_bytes(len(payload))))


def cmd_backup(args):
    """Pull every photo off the frame, so the library is not only on the SD card."""
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "photo.list", prefer=args.transport)
    photos = result.get("photos", [])
    os.makedirs(args.directory, exist_ok=True)
    for photo in photos:
        target = os.path.join(args.directory, photo["name"])
        if os.path.exists(target) and not args.force:
            print("  skip %s (already here)" % photo["name"])
            continue
        _, payload = call(frame, "photo.get", {"name": photo["name"]},
                          prefer=args.transport)
        with open(target, "wb") as handle:
            handle.write(payload)
        print("  saved %s (%s)" % (photo["name"], human_bytes(len(payload))))
    manifest = os.path.join(args.directory, "order.json")
    with open(manifest, "w", encoding="utf-8") as handle:
        json.dump({"order": [p["name"] for p in photos],
                   "mode": result.get("mode"),
                   "current": result.get("current")}, handle, indent=1)
    print("\n%d photo(s) in %s (order saved to order.json)"
          % (len(photos), args.directory))


def cmd_rm(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "photo.delete", {"names": args.names}, prefer=args.transport)
    print("removed: %s" % (", ".join(result.get("removed", [])) or "nothing"))
    print("%d photo(s) left" % result.get("count", 0))


def cmd_show(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "photo.show", {"name": args.name}, prefer=args.transport)
    print("now showing: %s" % result.get("current"))


def cmd_mv(args):
    """Move one photo to a given index, leaving the rest in order."""
    _, frame = pick_frame(args.frame)
    listing, _ = call(frame, "photo.list", prefer=args.transport)
    names = [p["name"] for p in listing.get("photos", [])]
    if args.name not in names:
        raise Error("no photo called %r" % args.name)
    names.remove(args.name)
    index = max(0, min(args.position, len(names)))
    names.insert(index, args.name)
    result, _ = call(frame, "photo.reorder", {"names": names}, prefer=args.transport)
    print("new order:")
    for i, name in enumerate(result.get("order", [])):
        print("  %-4d %s%s" % (i, name, "  <--" if name == args.name else ""))


def cmd_simple(cmd, describe):
    def handler(args):
        _, frame = pick_frame(args.frame)
        result, _ = call(frame, cmd, prefer=args.transport)
        print(describe % result if "%" in describe else describe)
    return handler


def cmd_mode(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "display.mode", {"mode": args.mode}, prefer=args.transport)
    print("mode: %s" % result.get("mode"))


def cmd_saturation(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "display.saturation", {"value": args.value},
                     prefer=args.transport)
    print("saturation: %s" % result.get("saturation"))


def cmd_awake(args):
    _, frame = pick_frame(args.frame)
    result, _ = call(frame, "power.stay_awake", {"minutes": args.minutes},
                     prefer=args.transport)
    print("awake for about %s minutes" % result.get("minutes"))


def cmd_update(args):
    _, frame = pick_frame(args.frame)
    info, _ = call(frame, "update.check", prefer=args.transport)
    print("installed : %s" % info.get("installed"))
    print("latest    : %s" % info.get("latest"))
    if not info.get("update_available"):
        print("\nup to date")
        return 0
    print("\nan update is available")
    if info.get("notes"):
        print("\n%s\n" % info["notes"][:500])
    if not args.apply:
        print("run with --apply to install it")
        return 0
    print("installing - the frame will restart itself...")
    result, _ = call(frame, "update.apply", prefer=args.transport)
    print("updated to %s" % result.get("version") if result.get("updated")
          else "not updated: %s" % result.get("reason"))
    return 0


def cmd_watch(args):
    """Poll until the frame answers, then print its status. For bring-up."""
    _, frame = pick_frame(args.frame)
    started = time.time()
    print("waiting for the frame to answer (Ctrl+C to stop)...")
    while time.time() - started < args.timeout:
        try:
            call(frame, "ping", prefer=args.transport, signed=False)
            print("\nawake after %.0fs\n" % (time.time() - started))
            return cmd_status(args)
        except Exception:
            sys.stdout.write(".")
            sys.stdout.flush()
            time.sleep(args.interval)
    print("\nno answer within %ds" % args.timeout)
    return 1


# ------------------------------------------------------------------- parser --

def build_parser():
    parser = argparse.ArgumentParser(
        prog="inkyctl", description="Control an Inky Picture Frame from the terminal.",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    parser.add_argument("--frame", help="which paired frame to talk to")
    parser.add_argument("--transport", choices=("wifi", "bluetooth"),
                        help="force a transport (default: Wi-Fi, then Bluetooth)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("pair", help="store a frame from its pairing link")
    p.add_argument("uri")
    p.add_argument("--name", help="call it something else locally")
    p.set_defaults(func=cmd_pair)

    p = sub.add_parser("forget", help="remove a stored frame")
    p.add_argument("name")
    p.set_defaults(func=cmd_forget)

    sub.add_parser("frames", help="list stored frames").set_defaults(func=cmd_frames)

    p = sub.add_parser("discover", help="find frames on the local network")
    p.add_argument("--timeout", type=float, default=3.0)
    p.set_defaults(func=cmd_discover)

    sub.add_parser("status", help="what the frame is doing").set_defaults(func=cmd_status)
    sub.add_parser("ls", help="list photos in display order").set_defaults(func=cmd_ls)

    p = sub.add_parser("send", help="resize and upload photos")
    p.add_argument("paths", nargs="+")
    p.add_argument("--show", action="store_true", help="display the last one")
    p.add_argument("--stay-awake", type=int, metavar="MIN", default=15,
                   help="keep the frame awake for the transfer (default: 15)")
    p.set_defaults(func=cmd_send)

    p = sub.add_parser("get", help="download one photo")
    p.add_argument("name")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("backup", help="download every photo and the order")
    p.add_argument("directory")
    p.add_argument("--force", action="store_true", help="re-download existing files")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("rm", help="delete photos")
    p.add_argument("names", nargs="+")
    p.set_defaults(func=cmd_rm)

    p = sub.add_parser("show", help="put a photo on the panel")
    p.add_argument("name")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("mv", help="move a photo in the display order")
    p.add_argument("name")
    p.add_argument("position", type=int)
    p.set_defaults(func=cmd_mv)

    sub.add_parser("next", help="next photo").set_defaults(
        func=cmd_simple("display.next", "now showing: %(current)s"))
    sub.add_parser("prev", help="previous photo").set_defaults(
        func=cmd_simple("display.previous", "now showing: %(current)s"))
    sub.add_parser("clean", help="run the de-ghosting cycle").set_defaults(
        func=cmd_simple("display.clean", "cleaning - this takes about 15 seconds"))
    sub.add_parser("refresh", help="redraw the current photo").set_defaults(
        func=cmd_simple("display.refresh", "redrawn: %(current)s"))

    p = sub.add_parser("mode", help="sequential or random")
    p.add_argument("mode", choices=("sequential", "random"))
    p.set_defaults(func=cmd_mode)

    p = sub.add_parser("saturation", help="panel saturation, 0 to 1")
    p.add_argument("value", type=float)
    p.set_defaults(func=cmd_saturation)

    p = sub.add_parser("awake", help="keep the frame awake")
    p.add_argument("minutes", type=int, nargs="?", default=15)
    p.set_defaults(func=cmd_awake)

    sub.add_parser("sleep", help="sleep now").set_defaults(
        func=cmd_simple("power.sleep", "going to sleep"))
    sub.add_parser("reboot", help="reboot the Pi").set_defaults(
        func=cmd_simple("power.reboot", "rebooting"))
    sub.add_parser("shutdown", help="shut the Pi down").set_defaults(
        func=cmd_simple("power.shutdown", "shutting down"))
    sub.add_parser("restart", help="restart just the frame service").set_defaults(
        func=cmd_simple("power.restart_service", "restarting the service"))

    p = sub.add_parser("update", help="check for a new release")
    p.add_argument("--apply", action="store_true", help="install it")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("watch", help="wait for the frame to wake, then report")
    p.add_argument("--timeout", type=int, default=20 * 60)
    p.add_argument("--interval", type=float, default=5.0)
    p.set_defaults(func=cmd_watch)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except Error as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
