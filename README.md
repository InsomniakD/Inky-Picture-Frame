# Inky Picture Frame

A digital picture frame built on a Raspberry Pi Zero and a Pimoroni Inky
Impression e-paper panel. You add and remove pictures by **sending it an
e-mail** — there is no app, no server and no port to open.

The frame is asleep almost all of the time. A Witty Pi Mini 3 wakes it for a
couple of minutes every quarter of an hour; it checks its mailbox, draws one
picture, listens for button presses, and shuts down again. E-paper keeps showing
the picture while the board is powered off.

## Hardware

| Part | Notes |
|------|-------|
| Raspberry Pi Zero (W or 2 W) | Wi-Fi is required |
| Pimoroni Inky Impression 5.7" | 600x448, seven colours, four buttons |
| Witty Pi Mini 3 | Real-time clock + scheduled power on/off |
| microSD card | 8 GB is plenty |

The four buttons on the panel are **A** next picture, **B** previous picture,
**C** clear the screen, **D** delete the picture on screen.

## How it works

```
Your PC  ──── password-protected ZIP over e-mail ────>  Gmail  <──── IMAP ────  Frame
Screen_management/                                                          Inkymain/
```

`Screen_management/` runs on your computer and mails commands to the frame.
`Inkymain/` runs on the Pi and acts on them. The subject line is the command:

| Subject | Sent by | Effect on the frame |
|---------|---------|---------------------|
| `Image_add` | `2 - Envoyer_les_images.py` | Add pictures to the library |
| `Remove_PIC` | `Supprimer_les_images.py` | Delete the listed pictures |
| `Delete_&_add` | `supprimer_tout_et_ajouter.py` | Replace the whole library |
| `Program_Update` | *(manual)* | Drop in new `.py` files and reboot |

Only messages from the frame's own address or from the one authorised address
are acted on, and every archive is password protected.

## Setting it up

### 1. The Gmail account

Create a **dedicated** Gmail account for the frame — do not use your personal
one. Turn on 2-Step Verification, then create an
[app password](https://myaccount.google.com/apppasswords): Gmail has not
accepted plain account passwords over IMAP/SMTP since May 2022.

### 2. Credentials

Both halves need a `maillogin.pwd` file, which is **gitignored** — copy the
example and fill it in:

```bash
cp Inkymain/ID/maillogin.pwd.example Inkymain/ID/maillogin.pwd
cp Screen_management/Fichiers_annexes/ID/maillogin.pwd.example \
   Screen_management/Fichiers_annexes/ID/maillogin.pwd
```

The line order is documented in the `README.md` next to each example. The app
password and the archive password must match on both sides.

### 3. The Pi

```bash
sudo apt install python3-pip
pip3 install inky[rpi] imbox pyminizip requests pillow RPi.GPIO
```

Copy `Inkymain/` to `/home/pi/Inky/` (the path is `INKY_HOME` in
`frame_buttons.py` and `Check_mail.py` — change it in both places if you use
another location), make the scripts executable, and have `Check_mail.py` then
`diapo_eink.py` run at boot. Install the
[Witty Pi software](https://www.uugear.com/product/witty-pi-mini/) for the
scheduled wake-ups; the scripts in `Inkymain/schedules/` drive its RTC directly.

### 4. Your computer

```bash
pip install pillow pyminizip
```

Python 3.8 or newer. Then, from `Screen_management/`:

1. `1 - Redimentionner_les_images.py` — drop pictures in `Image_original`, it
   resizes them to 600x448 into `Image_a_envoyer`
2. `2 - Envoyer_les_images.py` — mails them to the frame

`Toutes_les_images/` is a local mirror of what the frame currently holds, kept
up to date by the send and delete scripts.

## Language

The scripts run in English by default and can switch to French:

```bash
INKY_LANG=fr python "1 - Redimentionner_les_images.py"
```

or set `DEFAULT_LANG = "fr"` in `Screen_management/messages.py`. To add another
language, add its code to every entry of `MESSAGES` in that file.

## Repository layout

```
Inkymain/                 runs on the Raspberry Pi
  Check_mail.py           polls the mailbox, applies commands
  diapo_eink.py           boot program: shows a picture, then waits on buttons
  fonction_button.py      keeps buttons alive after Check_mail took over
  frame_buttons.py        shared slideshow + button behaviour
  clean.py / clear.py     anti-ghosting refreshes
  schedules/              Witty Pi RTC helpers (wake/shutdown times)
  img/                    built-in status screens
Screen_management/        runs on your computer
  messages.py             English/French user-facing strings
  frame_mail.py           shared archive + SMTP helpers
```

## Notes and limitations

- The wake/shutdown scripts assume UTC or CEST. If you live elsewhere, adjust
  the offsets in `Inkymain/schedules/`.
- `Program_Update` executes code the mailbox delivers. It is guarded by the
  sender check and the archive password, but treat those two secrets as the
  only thing standing between an e-mail and a root shell on the Pi.
- The frame reads JPEG only; the resize script converts PNG for you.

## Licence

MIT — see [LICENSE](LICENSE).
