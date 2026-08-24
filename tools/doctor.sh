#!/usr/bin/env bash
#
# Check a frame over and report what is wrong with it.
#
#   ./tools/doctor.sh [--home DIR] [--quiet]
#
# Run this on the Pi when the frame is not behaving. It checks the things that
# actually go wrong in practice, in the order they tend to bite, and says what
# to do about each rather than only that it failed.
#
# Exit code: 0 all well, 1 warnings only, 2 something is broken.
#
# Inky Picture Frame - Copyright (c) Insomniak_D - CC BY-NC 4.0
set -uo pipefail          # deliberately not -e: a failing check must not abort the run

INKY_HOME="${INKY_HOME:-/home/$(id -un)/Inky}"
SERVICE_NAME="inky-service"
QUIET=0

while [ $# -gt 0 ]; do
  case "$1" in
    --home)  INKY_HOME="$2"; shift 2 ;;
    --quiet) QUIET=1; shift ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

if [ -t 1 ]; then
  GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[31m'; DIM=$'\033[2m'; OFF=$'\033[0m'
else
  GREEN=""; YELLOW=""; RED=""; DIM=""; OFF=""
fi

PASS=0; WARN=0; FAIL=0

ok()   { PASS=$((PASS+1)); [ "$QUIET" -eq 1 ] || printf "  %sok  %s %s\n" "$GREEN" "$OFF" "$1"; }
warn() { WARN=$((WARN+1)); printf "  %swarn%s %s\n" "$YELLOW" "$OFF" "$1"
         [ -n "${2:-}" ] && printf "       %s%s%s\n" "$DIM" "$2" "$OFF"; return 0; }
bad()  { FAIL=$((FAIL+1)); printf "  %sFAIL%s %s\n" "$RED" "$OFF" "$1"
         [ -n "${2:-}" ] && printf "       %s%s%s\n" "$DIM" "$2" "$OFF"; return 0; }
section() { printf "\n%s\n" "$1"; }

# ------------------------------------------------------------------ board ----
section "Board and OS"

if [ -f /proc/device-tree/model ]; then
  ok "$(tr -d '\0' < /proc/device-tree/model)"
else
  warn "not a Raspberry Pi (or /proc/device-tree missing)" \
       "the service will still run, but the panel and Witty Pi will not"
fi

if [ -f /etc/os-release ]; then
  . /etc/os-release
  ok "${PRETTY_NAME:-unknown OS}"
fi

FREE_MB=$(df -Pm "$INKY_HOME" 2>/dev/null | awk 'NR==2 {print $4}')
if [ -z "$FREE_MB" ]; then
  bad "cannot stat $INKY_HOME" "is the install directory right? pass --home"
elif [ "$FREE_MB" -lt 50 ]; then
  bad "only ${FREE_MB}MB free on the SD card" "photos will fail to upload"
elif [ "$FREE_MB" -lt 500 ]; then
  warn "${FREE_MB}MB free on the SD card"
else
  ok "${FREE_MB}MB free"
fi

# ------------------------------------------------------------ interfaces ----
section "Interfaces"

if [ -e /dev/spidev0.0 ]; then
  ok "SPI enabled (the panel needs it)"
else
  bad "SPI is not enabled" "sudo raspi-config nonint do_spi 0 && reboot"
fi

if [ -e /dev/i2c-1 ]; then
  ok "I2C enabled (the Witty Pi RTC needs it)"
else
  warn "I2C is not enabled" "sudo raspi-config nonint do_i2c 0 && reboot"
fi

if command -v hciconfig >/dev/null 2>&1 && hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
  ok "Bluetooth adapter is up"
  if hciconfig hci0 2>/dev/null | grep -qi "ISCAN"; then
    ok "Bluetooth is discoverable"
  else
    warn "Bluetooth is not discoverable" \
         "bluetoothctl -- discoverable on   (needed to pair a new phone)"
  fi
else
  warn "no Bluetooth adapter is up" "Wi-Fi still works; sudo systemctl start bluetooth"
fi

# ------------------------------------------------------------- the clock ----
section "Clock"
# Worth its own section: a drifting clock makes every request fail the
# timestamp check, and the app reports that as "authentication failed", which
# sends people hunting for a pairing problem that does not exist.

if command -v i2cget >/dev/null 2>&1 && [ -e /dev/i2c-1 ]; then
  if i2cget -y 1 0x68 0x00 >/dev/null 2>&1; then
    ok "Witty Pi RTC is responding at 0x68"
  else
    warn "no RTC at I2C 0x68" \
         "without it the clock resets at every boot and signing will fail"
  fi
fi

if command -v timedatectl >/dev/null 2>&1; then
  if timedatectl show -p NTPSynchronized --value 2>/dev/null | grep -q yes; then
    ok "system clock is synchronised"
  else
    warn "system clock is not NTP-synchronised" \
         "if it drifts more than 120s, every request fails as 'authentication failed'"
  fi
fi
printf "       %ssystem time: %s%s\n" "$DIM" "$(date -u '+%Y-%m-%d %H:%M:%S UTC')" "$OFF"

# --------------------------------------------------------------- install ----
section "Installation"

if [ -d "$INKY_HOME" ]; then
  ok "install directory $INKY_HOME"
else
  bad "no install directory at $INKY_HOME" "run tools/install.sh"
fi

for f in inky_service.py inky_net/protocol.py inky_net/library.py; do
  if [ -f "$INKY_HOME/$f" ]; then ok "$f present"; else bad "$f missing" "reinstall"; fi
done

if [ -f "$INKY_HOME/VERSION" ]; then
  ok "version $(cat "$INKY_HOME/VERSION")"
else
  warn "no VERSION file" "update checks will treat this as 0.0.0 and always offer an update"
fi

VENV_PY="$INKY_HOME/.venv/bin/python"
if [ -x "$VENV_PY" ]; then
  ok "virtualenv present"
  MISSING=""
  for mod in PIL inky RPi.GPIO requests; do
    "$VENV_PY" -c "import $mod" >/dev/null 2>&1 || MISSING="$MISSING $mod"
  done
  if [ -n "$MISSING" ]; then
    bad "missing Python modules:$MISSING" "$INKY_HOME/.venv/bin/pip install$MISSING"
  else
    ok "Python dependencies import cleanly"
  fi
  if "$VENV_PY" -c "import qrcode" >/dev/null 2>&1; then
    ok "qrcode present (pairing QR will render)"
  else
    warn "qrcode is not installed" \
         "pairing still works, but the screen shows the key as text only"
  fi
else
  bad "no virtualenv at $INKY_HOME/.venv" "run tools/install.sh"
fi

# ---------------------------------------------------------------- pairing ----
section "Pairing"

if [ -f "$INKY_HOME/pairing.json" ]; then
  ok "this frame has been paired"
  PERM=$(stat -c "%a" "$INKY_HOME/pairing.json" 2>/dev/null)
  if [ "$PERM" = "600" ]; then
    ok "pairing.json is 0600"
  else
    warn "pairing.json is $PERM, not 0600" \
         "chmod 600 $INKY_HOME/pairing.json - it holds the shared secret"
  fi
else
  warn "not paired yet" "hold buttons B and C on the frame to show the QR"
fi

# ---------------------------------------------------------------- service ----
section "Service"

if systemctl list-unit-files 2>/dev/null | grep -q "^${SERVICE_NAME}.service"; then
  ok "systemd unit installed"
  if systemctl is-enabled --quiet "$SERVICE_NAME" 2>/dev/null; then
    ok "enabled at boot"
  else
    warn "not enabled at boot" "sudo systemctl enable $SERVICE_NAME"
  fi
  if systemctl is-active --quiet "$SERVICE_NAME" 2>/dev/null; then
    ok "running"
  else
    bad "not running" "journalctl -u $SERVICE_NAME -n 40 --no-pager"
  fi
else
  bad "systemd unit not installed" "run tools/install.sh"
fi

if command -v ss >/dev/null 2>&1; then
  if ss -ltn 2>/dev/null | grep -q ":8765"; then
    ok "listening on tcp/8765"
  else
    bad "nothing is listening on tcp/8765" "the Wi-Fi transport is down"
  fi
  if ss -lun 2>/dev/null | grep -q ":45454"; then
    ok "discovery beacon on udp/45454"
  else
    warn "no discovery beacon on udp/45454" "the app will not find this frame automatically"
  fi
fi

if command -v sudo >/dev/null 2>&1; then
  if sudo -n /sbin/shutdown --help >/dev/null 2>&1 || [ -f /etc/sudoers.d/inky-frame ]; then
    ok "passwordless reboot/shutdown is configured"
  else
    warn "no /etc/sudoers.d/inky-frame" "reboot and shutdown from the app will fail"
  fi
fi

# --------------------------------------------------------------- the old ----
section "Leftovers from the e-mail workflow"

if crontab -l 2>/dev/null | grep -qE "Check_mail|diapo_eink|fonction_button"; then
  warn "cron still starts the old programs" \
       "they fight the service for the panel - remove those lines with 'crontab -e'"
else
  ok "no old cron entries"
fi

for prog in diapo_eink.py fonction_button.py Check_mail.py; do
  if pgrep -f "$prog" >/dev/null 2>&1; then
    bad "$prog is running" "it will fight the service for the panel; pkill -f $prog"
  fi
done

# ------------------------------------------------------------------- logs ----
section "Recent errors"

if command -v journalctl >/dev/null 2>&1; then
  ERRORS=$(journalctl -u "$SERVICE_NAME" -p err -n 5 --no-pager 2>/dev/null | grep -v "^-- " | tail -5)
  if [ -n "$ERRORS" ]; then
    warn "the service has logged errors:"
    printf "%s\n" "$ERRORS" | sed 's/^/       /'
  else
    ok "no errors in the journal"
  fi
fi

if [ -f "$INKY_HOME/inky.log" ]; then
  RECENT=$(grep -c "ERROR" "$INKY_HOME/inky.log" 2>/dev/null || echo 0)
  if [ "$RECENT" -gt 0 ]; then
    warn "$RECENT error line(s) in inky.log" "tail -40 $INKY_HOME/inky.log"
  else
    ok "inky.log is clean"
  fi
fi

# ---------------------------------------------------------------- summary ----
printf "\n%d ok, %d warning(s), %d failure(s)\n" "$PASS" "$WARN" "$FAIL"

if [ "$FAIL" -gt 0 ]; then
  printf "%sSomething is broken - see the FAIL lines above.%s\n" "$RED" "$OFF"
  exit 2
elif [ "$WARN" -gt 0 ]; then
  printf "%sWorking, with things worth tidying.%s\n" "$YELLOW" "$OFF"
  exit 1
fi
printf "%sAll good.%s\n" "$GREEN" "$OFF"
exit 0
