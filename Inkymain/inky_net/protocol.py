#!/usr/bin/env python3
"""Wire format and authentication shared by both transports.

Every request and response is the same shape whichever way it arrived, so the
command layer never needs to know whether it is talking to a phone over Wi-Fi or
over Bluetooth:

    <JSON header line>\\n[payload bytes]

The header is one line of UTF-8 JSON terminated by a single newline. When its
``bytes`` field is non-zero, exactly that many raw bytes follow — used for photo
uploads and thumbnail downloads, which have no business being base64'd through
JSON on a device this small.

Requests are authenticated with an HMAC over the header and a digest of the
payload, using the secret established at pairing time. A timestamp and a nonce
make a captured request useless to replay, which matters because these commands
include "reboot" and "apply this update".
"""

import hashlib
import hmac
import json
import os
import time

PROTOCOL_VERSION = 1

# A request whose timestamp is further than this from ours is rejected outright.
# Generous enough for a phone with a lazily-synced clock, short enough that the
# nonce cache stays small.
CLOCK_SKEW_SECONDS = 120

# Refuse payloads larger than this. A 600x448 JPEG is ~100 KB; 16 MB is far
# beyond anything legitimate and stops a peer exhausting the Pi's memory.
MAX_PAYLOAD_BYTES = 16 * 1024 * 1024

# Guard against a malformed or hostile peer sending an endless "header".
MAX_HEADER_BYTES = 64 * 1024


class ProtocolError(Exception):
    """Malformed frame, bad signature, or a payload that broke a limit."""


def canonical(obj):
    """Serialise ``obj`` the one way both ends agree on, for signing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def payload_digest(payload):
    return hashlib.sha256(payload or b"").hexdigest()


def new_nonce():
    return os.urandom(16).hex()


def _signable(header):
    """The subset of a header that the signature covers.

    Everything that decides what the frame will *do*, plus the replay guards.
    ``auth`` itself is naturally excluded.
    """
    return {
        "v": header.get("v"),
        "cmd": header.get("cmd"),
        "args": header.get("args", {}),
        "ts": header.get("ts"),
        "nonce": header.get("nonce"),
        "sha256": header.get("sha256"),
    }


def sign(secret, header):
    """Return the hex HMAC-SHA256 of ``header`` under ``secret``."""
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    return hmac.new(secret, canonical(_signable(header)), hashlib.sha256).hexdigest()


def build_request(cmd, args=None, payload=b"", secret=None):
    """Build a signed request header for ``cmd``.

    Returns ``(header_dict, payload_bytes)``; pass both to :func:`encode`.
    """
    payload = payload or b""
    header = {
        "v": PROTOCOL_VERSION,
        "cmd": cmd,
        "args": args or {},
        "ts": int(time.time()),
        "nonce": new_nonce(),
        "sha256": payload_digest(payload),
        "bytes": len(payload),
    }
    if secret is not None:
        header["auth"] = sign(secret, header)
    return header, payload


def build_response(ok, result=None, error=None, payload=b""):
    payload = payload or b""
    header = {
        "v": PROTOCOL_VERSION,
        "ok": bool(ok),
        "bytes": len(payload),
    }
    if result is not None:
        header["result"] = result
    if error is not None:
        header["error"] = error
    return header, payload


def encode(header, payload=b""):
    """Serialise a header and payload into bytes ready for the wire."""
    payload = payload or b""
    header = dict(header)
    header["bytes"] = len(payload)
    line = json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if b"\n" in line:
        raise ProtocolError("header must not contain a newline")
    return line + b"\n" + payload


def read_exactly(stream, n):
    """Read exactly ``n`` bytes from a binary stream, or raise."""
    chunks = []
    remaining = n
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            raise ProtocolError("stream ended %d bytes early" % remaining)
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def decode(stream):
    """Read one message from a buffered binary stream.

    ``stream`` needs only ``readline(limit)`` and ``read(n)``, which a socket's
    ``makefile("rb")``, a Bluetooth channel and a ``BytesIO`` all provide alike —
    so the transports and the tests exercise identical code.

    Returns ``(header, payload)``, or ``None`` at a clean end of stream.
    """
    line = stream.readline(MAX_HEADER_BYTES + 1)
    if not line:
        return None
    if not line.endswith(b"\n"):
        raise ProtocolError("header too long or stream ended mid-header")
    line = line[:-1]
    try:
        header = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProtocolError("header is not valid JSON: %s" % exc)
    if not isinstance(header, dict):
        raise ProtocolError("header must be a JSON object")

    n = header.get("bytes", 0)
    if not isinstance(n, int) or n < 0:
        raise ProtocolError("invalid payload length")
    if n > MAX_PAYLOAD_BYTES:
        raise ProtocolError("payload of %d bytes exceeds the limit" % n)

    payload = read_exactly(stream, n) if n else b""
    return header, payload


class ReplayGuard:
    """Remembers recently seen nonces so a captured request cannot be reused."""

    def __init__(self, window=CLOCK_SKEW_SECONDS, clock=time.time):
        self.window = window
        self.clock = clock
        self._seen = {}          # nonce -> timestamp it was accepted at

    def _evict(self, now):
        cutoff = now - (self.window * 2)
        for nonce in [k for k, v in self._seen.items() if v < cutoff]:
            del self._seen[nonce]

    def check(self, nonce, ts):
        """Raise ProtocolError if this nonce/timestamp pair is not fresh."""
        now = self.clock()
        self._evict(now)
        if not isinstance(ts, int):
            raise ProtocolError("missing timestamp")
        if abs(now - ts) > self.window:
            raise ProtocolError("timestamp outside the accepted window")
        if not nonce or not isinstance(nonce, str):
            raise ProtocolError("missing nonce")
        if nonce in self._seen:
            raise ProtocolError("nonce already used")
        self._seen[nonce] = now


def verify(secret, header, payload, guard=None):
    """Authenticate a decoded request. Raises ProtocolError when it fails."""
    if header.get("v") != PROTOCOL_VERSION:
        raise ProtocolError("unsupported protocol version %r" % header.get("v"))

    auth = header.get("auth")
    if not auth or not isinstance(auth, str):
        raise ProtocolError("request is not signed")

    expected = sign(secret, header)
    if not hmac.compare_digest(expected, auth):
        raise ProtocolError("signature does not match")

    # Only now that the header is trusted is it worth hashing the payload.
    if header.get("sha256") != payload_digest(payload):
        raise ProtocolError("payload does not match its digest")

    if guard is not None:
        guard.check(header.get("nonce"), header.get("ts"))
