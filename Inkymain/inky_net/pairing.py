#!/usr/bin/env python3
"""Pairing: how the phone and the frame come to share a secret.

The secret is generated on the frame and shown on the panel as a QR code, which
the app scans. It is never sent over Wi-Fi or Bluetooth, in either direction —
so there is no exchange for anyone to listen in on, and no window during which
an attacker on the same network could race to pair first.

The frame has an e-paper display and the phone has a camera, so this costs
nothing and avoids the usual dance of short codes and key agreement.

The QR carries everything the app needs to reconnect later:

    inky://pair?n=<name>&h=<host>&p=<port>&b=<bluetooth-mac>&s=<secret>

Unpaired frames show this screen on boot. Once paired it is only shown again on
explicit request, via ``--pair`` or by holding buttons A and D together.
"""

import base64
import json
import os
import secrets
import socket
import stat
import time

PAIRING_FILE = "pairing.json"
SECRET_BYTES = 32


def _b32(raw):
    """Base32 without padding: case-insensitive and easy to read back aloud."""
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def generate_secret():
    return _b32(secrets.token_bytes(SECRET_BYTES))


def load(home):
    """Return the stored pairing, or None if this frame has never been paired."""
    path = os.path.join(home, PAIRING_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not data.get("secret"):
        return None
    return data


def save(home, data):
    path = os.path.join(home, PAIRING_FILE)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    # The secret authenticates "reboot" and "install this update"; it has no
    # business being world-readable on a shared machine.
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    return data


def load_or_create(home, name=None):
    existing = load(home)
    if existing:
        return existing
    return reset(home, name=name)


def reset(home, name=None):
    """Generate a fresh secret, invalidating every previously paired phone."""
    return save(home, {
        "secret": generate_secret(),
        "name": name or socket.gethostname(),
        "created": int(time.time()),
    })


def local_ip():
    """The address a phone on the same network would use to reach us.

    Opening a UDP socket to a public address makes the kernel pick the outbound
    interface; nothing is actually sent. Beats parsing `ip addr` output.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 53))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def bluetooth_address():
    """The adapter's MAC, so the app can connect over Bluetooth without scanning."""
    try:
        import subprocess
        out = subprocess.check_output(["hciconfig"], stderr=subprocess.DEVNULL,
                                      timeout=5).decode("utf-8", "replace")
        for line in out.splitlines():
            if "BD Address:" in line:
                return line.split("BD Address:")[1].split()[0].strip()
    except Exception:
        pass
    return None


def pair_uri(pairing, host=None, port=8765, bt_mac=None):
    from urllib.parse import urlencode
    params = {
        "n": pairing.get("name", "inky"),
        "h": host or local_ip(),
        "p": port,
        "s": pairing["secret"],
    }
    mac = bt_mac if bt_mac is not None else bluetooth_address()
    if mac:
        params["b"] = mac
    return "inky://pair?" + urlencode(params)


# --- showing it on the panel ---------------------------------------------

PANEL_SIZE = (600, 448)
BACKGROUND = (255, 255, 255)
INK = (0, 0, 0)


def render_pairing_image(uri, secret, name, size=PANEL_SIZE):
    """Draw the pairing screen: QR on the left, readable details on the right.

    Falls back to a text-only screen when the ``qrcode`` package is missing, so
    a frame is always pairable even if that dependency failed to install.
    """
    from PIL import Image, ImageDraw

    canvas = Image.new("RGB", size, BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    font, small = _fonts()

    qr_img = _qr_image(uri, box=size[1] - 80)
    text_left = 20

    if qr_img is not None:
        canvas.paste(qr_img, (20, (size[1] - qr_img.height) // 2))
        text_left = 20 + qr_img.width + 24

    draw.text((text_left, 40), "Pair this frame", font=font, fill=INK)
    draw.text((text_left, 80), "Scan with the Inky app", font=small, fill=INK)
    draw.text((text_left, 110), "Frame: %s" % name, font=small, fill=INK)

    draw.text((text_left, 160), "Or type this key:", font=small, fill=INK)
    for i, chunk in enumerate(_chunks(secret, 13)):
        draw.text((text_left, 188 + i * 22), chunk, font=small, fill=INK)

    if qr_img is None:
        draw.text((text_left, 188 + 6 * 22 + 10),
                  "(install 'qrcode' for a scannable code)", font=small, fill=INK)
    return canvas


def _chunks(text, n):
    return [text[i:i + n] for i in range(0, len(text), n)]


def _fonts():
    from PIL import ImageFont
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(path):
            try:
                return (ImageFont.truetype(path, 26), ImageFont.truetype(path, 18))
            except OSError:
                pass
    default = ImageFont.load_default()
    return default, default


def _qr_image(uri, box):
    try:
        import qrcode
    except ImportError:
        return None
    try:
        qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(uri)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        return img.resize((box, box))
    except Exception:
        return None


def show_pairing_screen(panel, home, pairing, port=8765):
    """Render the pairing screen and put it on the panel."""
    uri = pair_uri(pairing, port=port)
    image = render_pairing_image(uri, pairing["secret"], pairing.get("name", "inky"))
    path = os.path.join(home, "img", "pairing.jpg")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, "JPEG", quality=92)
    panel.show(path)
    return uri
