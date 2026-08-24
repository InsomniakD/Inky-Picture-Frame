# The frame protocol

One request/response format, carried identically over Wi-Fi (TCP) and Bluetooth
(RFCOMM). Both transports hand a byte stream to the same session code, so the
two paths cannot drift apart and "Bluetooth only" costs no functionality.

Reference implementations: `Inkymain/inky_net/protocol.py` (frame) and
`android/app/src/main/java/com/insomniakd/inkyframe/data/Protocol.kt` (app).

## Framing

```
<one line of UTF-8 JSON>\n[exactly `bytes` raw bytes]
```

The header is a single line terminated by one `\n`. If its `bytes` field is
non-zero, that many raw bytes follow immediately. Photos and thumbnails travel
as raw payload rather than base64 inside JSON — a 33% size penalty is not worth
paying on a link that may be Bluetooth.

### Request header

```json
{"v":1,"cmd":"photo.add","args":{"name":"beach.jpg"},
 "ts":1767225600,"nonce":"0123…","sha256":"e3b0…","bytes":51234,"auth":"845d…"}
```

| Field | Meaning |
|-------|---------|
| `v` | protocol version, currently `1` |
| `cmd` | command name, `area.verb` |
| `args` | command arguments |
| `ts` | Unix seconds, must be within 120 s of the frame's clock |
| `nonce` | 16 random bytes, hex; never reused |
| `sha256` | hex SHA-256 of the payload (of the empty string when there is none) |
| `bytes` | payload length |
| `auth` | hex HMAC-SHA256, see below |

### Response header

```json
{"v":1,"ok":true,"result":{"name":"beach.jpg","count":12},"bytes":0}
```

On failure: `{"v":1,"ok":false,"error":{"message":"no such photo"},"bytes":0}`.
A rejected request is answered, not dropped — the app should show the reason.

## Authentication

`auth` is `HMAC-SHA256(secret, canonical_json(signed_subset))`, hex encoded.

The signed subset is exactly:

```json
{"args":…,"cmd":…,"nonce":…,"sha256":…,"ts":…,"v":1}
```

`canonical_json` means **keys sorted, no whitespace, non-ASCII left unescaped** —
Python's `json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
Both ends must produce byte-identical output or every request fails as
"authentication failed", which looks misleadingly like a wrong key.

`Inkymain/tools/make_vectors.py` emits golden vectors into the Android test
resources; `ProtocolVectorTest` verifies the Kotlin writer against them. Run
both after touching either implementation.

Because the payload digest is inside the signed subset, swapping the photo for
another one invalidates the signature. The digest is only computed after the
signature checks out, so an unauthenticated peer cannot make the frame hash
16 MB of nonsense.

### Replay protection

The frame remembers recent nonces and rejects a repeat, and rejects any `ts`
more than 120 seconds from its own clock. Without this, capturing one valid
`power.reboot` would let anyone on the network reboot the frame at will.

Note the frame's clock comes from the Witty Pi RTC. If that battery dies, the
clock drifts and every request starts failing the timestamp check — a confusing
symptom worth remembering.

### The secret

Generated on the frame, 32 random bytes, base32. Shown **only** on the frame's
own panel as a QR code and as text. It never crosses the network in either
direction, so there is no exchange to intercept and no window in which an
attacker could race to pair first.

`inky://pair?n=<name>&h=<host>&p=<port>&b=<bt-mac>&s=<secret>`

Stored `0600` in `pairing.json`. `--reset-pairing` generates a new one and
unpairs every phone.

## Discovery

The frame answers UDP broadcasts on port 45454 containing `INKY-DISCOVER-1`:

```json
{"service":"inky-picture-frame","name":"inky","port":8765,"version":"1.0.0"}
```

Deliberately not mDNS: Android's NSD support varies too much by vendor, and the
frame is only awake a couple of minutes at a time, so discovery has to work in
the first second. The reply carries no secret — knowing where a frame is buys
nothing without the key.

## Commands

`ping` is the only command accepted unsigned, and only reports liveness.

| Command | Args | Returns |
|---------|------|---------|
| `status.get` | – | version, photo count, storage, power schedule, Wi-Fi signal |
| `photo.list` | – | ordered photos with dimensions and index |
| `photo.thumb` | `name` | JPEG thumbnail as payload |
| `photo.get` | `name` | full JPEG as payload |
| `photo.add` | `name`, `position?`, `show?` + payload | stored name |
| `photo.delete` | `names[]` | names removed |
| `photo.reorder` | `names[]` | the new order |
| `photo.show` | `name` | what is now displayed |
| `display.next` / `display.previous` | – | new current photo |
| `display.mode` | `mode`: `sequential`\|`random` | the mode |
| `display.clean` | – | runs the de-ghosting cycle |
| `display.saturation` | `value` 0–1 | the value |
| `display.refresh` | – | redraws the current photo |
| `power.stay_awake` | `minutes` 1–120 | when it will sleep |
| `power.reboot` / `power.shutdown` / `power.sleep` | – | acknowledgement |
| `power.restart_service` | – | acknowledgement |
| `update.check` | – | installed vs latest GitHub release |
| `update.apply` | `version?` | what was installed |

Commands are serialised on the frame: the panel takes seconds to refresh and the
manifest is rewritten on nearly every call, so a phone and a button press must
not interleave.

## Staying awake

The frame sleeps within a couple of minutes of waking. Every authenticated
request pushes the scheduled shutdown back, and the app calls
`power.stay_awake` before a batch — otherwise a transfer of a dozen photos gets
cut off part way.

## Threat model

Anyone holding the secret can do everything the app can, including reboot the
frame and trigger an update. Treat it as a password.

Traffic is authenticated but **not encrypted**: someone on your network can see
which photos you send. That was a deliberate trade for a Pi Zero, where TLS
handshakes are slow and certificate management for a device with no fixed name
is a genuine burden. The frame is a photo frame on a home LAN, not a safe.

Updates are deliberately *pulled* by the frame from GitHub releases rather than
pushed by the phone, so even a compromised phone cannot make the frame run code
that is not in the public repository. Release tarballs are unpacked with entries
restricted to `Inkymain/`, with symlinks and path traversal dropped.
