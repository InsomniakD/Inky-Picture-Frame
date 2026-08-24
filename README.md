# Inky Picture Frame

A digital picture frame built on a Raspberry Pi Zero and a Pimoroni Inky
Impression e-paper panel, controlled from an Android app over Wi-Fi or
Bluetooth.

The frame is asleep almost all of the time. A Witty Pi Mini 3 wakes it for a
couple of minutes every quarter of an hour; it draws a picture, listens for the
app and for button presses, then shuts down again. E-paper keeps showing the
picture while the board is powered off.

## Status

> **This is the `experimental/android-app` branch.** It replaces the e-mail
> workflow with a network service and a phone app.
>
> The Python service passes 169 unit tests and the Android app builds and passes
> its 9 unit tests — including the one that proves both ends sign requests
> byte-identically. But **none of it has touched real hardware**: no Raspberry
> Pi, no panel, no phone. Treat the first run as a bring-up exercise, and start
> with `tools/inkyctl.py` from a laptop rather than the app.
>
> The stable e-mail version is on `main`.
>
> Longer term this should be rewritten in C for a newer board; the current
> hardware is what it is, so this branch stays Python.

## What changed

The e-mail workflow is gone. Previously you resized photos on a PC, zipped them
with a password, mailed them to the frame's own Gmail account, and waited for
the frame to poll IMAP. Now the app talks to the frame directly.

| Then | Now |
|------|-----|
| Three programs, killing each other to take the panel | One service |
| Gmail + IMAP + app passwords + a checked-in CA bundle | Direct TCP or Bluetooth |
| Random order from a "not shown yet" folder | An explicit, reorderable library |
| No way to see what was on the frame | Thumbnails in the app |
| Delete by mailing a zip of filenames | Long-press, delete |

`Check_mail.py` is still in the tree but nothing starts it. If you want the
e-mail path back, run it from cron as before — the two do not conflict, though
only the service knows about `library.json`.

## Hardware

| Part | Notes |
|------|-------|
| Raspberry Pi Zero W / 2 W | Wi-Fi and Bluetooth both used |
| Pimoroni Inky Impression 5.7" | 600×448, seven colours, four buttons |
| Witty Pi Mini 3 | RTC and scheduled power on/off |
| microSD card | 8 GB is plenty |

Buttons: **A** next · **B** previous · **C** clean the panel · **D** delete the
photo on screen (asks first). **B + C together** re-shows the pairing QR.

## Installing on a new Pi

```bash
git clone -b experimental/android-app https://github.com/InsomniakD/Inky-Picture-Frame
cd Inky-Picture-Frame
./tools/install.sh
```

It installs the packages, enables SPI/I²C/Bluetooth, creates a virtualenv, sets
up a systemd unit, grants the service passwordless `reboot`/`shutdown` only, and
starts it. Safe to re-run. `--dry-run` shows what it would do.

Witty Pi is **not** installed automatically — the script prints the one-liner.
Without it the frame never sleeps, which is convenient while setting up and
wrong for daily use.

Then hold **B + C** on the frame, and scan the QR with the app.

### Bringing it up without the app

`tools/inkyctl.py` speaks the same protocol from a terminal, which is the
quickest way to tell whether a problem is in the frame or in the phone:

```bash
./tools/inkyctl.py pair 'inky://pair?...'   # paste what the QR encodes
./tools/inkyctl.py status
./tools/inkyctl.py send ~/photos/*.jpg
./tools/inkyctl.py ls
./tools/inkyctl.py watch                    # wait for the frame to wake, then report
```

When something is wrong, run `./tools/doctor.sh` **on the Pi**. It checks the
things that actually go wrong — SPI off, no RTC, a drifting clock, the old
e-mail programs still running — and says what to do about each.

## How it fits together

```
Android app  ──TCP 8765 or RFCOMM ch3──▶  inky_service.py
                                              │
                          ┌───────────────────┼───────────────────┐
                          ▼                   ▼                   ▼
                     library.py          hardware.py          buttons.py
                   (order, thumbs)     (panel, Witty Pi)    (the 4 buttons)
```

Everything goes through one command dispatcher, so the phone and the buttons
cannot disagree about what is on screen — which the old design could, because
the slideshow tracked its own position in a file nothing else read.

```
Inkymain/
  inky_service.py        the one long-running process
  inky_net/
    protocol.py          wire format + HMAC (see docs/PROTOCOL.md)
    server.py            TCP and RFCOMM transports, discovery beacon
    commands.py          the command set
    library.py           library.json: order, current photo, thumbnails
    imaging.py           validate and refit incoming photos
    hardware.py          panel and power, with fakes for testing
    buttons.py           GPIO wiring
    pairing.py           secret generation and the on-screen QR
    updater.py           version check and self-update from GitHub releases
    diagnostics.py       status screen on the panel, crash-safe logging
  tests/                 169 tests, no hardware needed
  tools/
    make_vectors.py      golden vectors for the Android protocol test
    check_release.py     rehearse a self-update before publishing a release
  VERSION                what the update check compares against GitHub
android/                 the app (see android/README.md)
tools/
  install.sh             set up a brand-new Pi
  doctor.sh              diagnose a misbehaving frame
  inkyctl.py             command-line client - the app, without the app
docs/PROTOCOL.md         the wire protocol
.github/workflows/       CI: tests, APK build, protocol-drift check
```

## Running the tests

```bash
cd Inkymain && python3 -m unittest discover -s tests -t .
```

No Raspberry Pi required: the panel, the power schedule and GPIO are all behind
small interfaces with fakes. The suite includes an end-to-end run of the real
CLI against a real service over real sockets, and a rehearsal of the self-update
against a GitHub-shaped release tarball.

CI runs the same suite on every push, builds the APK and attaches it as an
artifact, and fails if `protocol.py` and the Kotlin client would disagree.

## Security

Pairing shows a secret on the frame's own panel as a QR code; it never crosses
the network. Requests are HMAC-signed with a timestamp and a nonce, so a
captured `reboot` cannot be replayed.

Traffic is authenticated but **not encrypted** — someone on your network can see
which photos you send. A deliberate trade on a Pi Zero. Updates are pulled by
the frame from GitHub rather than pushed from the phone, so a compromised phone
cannot make the frame run arbitrary code.

Full details, including what the threat model does *not* cover, are in
[docs/PROTOCOL.md](docs/PROTOCOL.md).

## Known limitations

- The frame answers only while awake. The app queues everything else — but if
  the Witty Pi is not installed or its RTC battery is flat, wake times drift and
  the app will seem unreliable.
- A flat RTC battery also breaks request signing, because timestamps fall
  outside the accepted window. The symptom is "authentication failed" on
  every request.
- Bluetooth photo transfer is much slower than Wi-Fi. Expect a few seconds per
  photo rather than a fraction of one.
- `power.stay_awake` re-arms the existing Witty Pi windows rather than booking
  an arbitrary one, so "stay awake 40 minutes" is approximate.
- The panel takes 15–30 seconds to refresh. That is the hardware, not the code.
- If the frame has no photos, or cannot draw, it shows a status screen with its
  IP address and what is wrong instead of a blank panel. `--diagnostics` forces
  it at any time.

## Licence

**CC BY-NC 4.0** — see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).

You may use, modify and share this **provided you credit InsomniakD and do not
use it commercially**. For commercial use, ask.

`Inkymain/schedules/utilities.sh` and its siblings are UUGear's Witty Pi code
and remain under their own terms — see [NOTICE.md](NOTICE.md).
