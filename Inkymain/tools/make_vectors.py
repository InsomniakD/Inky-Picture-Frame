#!/usr/bin/env python3
"""Regenerate the protocol test vectors the Android app checks itself against.

The app implements the same signing scheme in Kotlin. Rather than hoping the two
canonical-JSON writers agree, the Python side is treated as authoritative and
emits vectors that ``./gradlew test`` verifies. Run this after changing anything
in ``inky_net/protocol.py``:

    python3 Inkymain/tools/make_vectors.py

then re-run the Android unit tests. A failure there means the two ends would
have disagreed in the field, where it would have looked like a wrong password.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
INKYMAIN = os.path.dirname(HERE)
REPO = os.path.dirname(INKYMAIN)
sys.path.insert(0, INKYMAIN)

from inky_net import protocol as P  # noqa: E402

OUTPUT = os.path.join(REPO, "android", "app", "src", "test", "resources",
                      "protocol_vectors.json")

# A fixed secret and fixed nonce/timestamp: the vectors must be reproducible.
SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
TS = 1767225600
NONCE = "0123456789abcdef0123456789abcdef"

# Chosen to exercise the parts most likely to drift between the two writers:
# empty args, nested lists, an integer, a real number, non-ASCII, and a binary
# payload containing bytes that are not valid UTF-8.
CASES = [
    ("status.get", {}, b""),
    ("photo.show", {"name": "beach.jpg"}, b""),
    ("photo.delete", {"names": ["a.jpg", "b.jpg"]}, b""),
    ("photo.add", {"name": "x.jpg", "position": 2}, bytes([0, 1, 2]) + b"binary" + bytes([255, 254])),
    ("display.saturation", {"value": 0.75}, b""),
    ("photo.reorder", {"names": ["z.jpg", "a.jpg"]}, b""),
    ("photo.add", {"name": "café — été.jpg"}, b"\x89PNG\r\n"),
    ("power.stay_awake", {"minutes": 15}, b""),
    ("display.mode", {"mode": "random"}, b""),
]


def build():
    vectors = []
    for cmd, args, payload in CASES:
        header = {
            "v": P.PROTOCOL_VERSION,
            "cmd": cmd,
            "args": args,
            "ts": TS,
            "nonce": NONCE,
            "sha256": P.payload_digest(payload),
            "bytes": len(payload),
        }
        header["auth"] = P.sign(SECRET, header)
        vectors.append({
            "cmd": cmd,
            "args": args,
            "payloadHex": payload.hex(),
            "ts": TS,
            "nonce": NONCE,
            "sha256": header["sha256"],
            "auth": header["auth"],
            "encodedHex": P.encode(header, payload).hex(),
        })
    return {"secret": SECRET, "vectors": vectors}


def main():
    data = build()
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=1, ensure_ascii=False)
        handle.write("\n")
    print("wrote %d vectors to %s" % (len(data["vectors"]), OUTPUT))
    for vector in data["vectors"]:
        print("  %-22s %s..." % (vector["cmd"], vector["auth"][:16]))


if __name__ == "__main__":
    main()
