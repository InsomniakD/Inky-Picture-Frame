#!/usr/bin/env bash
#
# Set up a brand-new Raspberry Pi as an Inky Picture Frame.
#
#   curl -fsSL https://raw.githubusercontent.com/InsomniakD/Inky-Picture-Frame/experimental/android-app/tools/install.sh | bash
#
# or, from a clone:
#
#   ./tools/install.sh [--dry-run] [--no-wittypi] [--home DIR]
#
# Safe to re-run: every step checks before it acts, so you can use this to
# repair a half-finished install as well as to create a new one.
#
# Inky Picture Frame - Copyright (c) InsomniakD - CC BY-NC 4.0
set -euo pipefail

INKY_HOME="${INKY_HOME:-/home/$(id -un)/Inky}"
SERVICE_NAME="inky-service"
REPO_URL="https://github.com/InsomniakD/Inky-Picture-Frame"
BRANCH="experimental/android-app"
DRY_RUN=0
INSTALL_WITTYPI=1
RUN_USER="$(id -un)"

# ---------------------------------------------------------------- output ----
if [ -t 1 ]; then
  BOLD=$'\033[1m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[31m'; OFF=$'\033[0m'
else
  BOLD=""; GREEN=""; YELLOW=""; RED=""; OFF=""
fi

step()  { printf "\n%s==>%s %s%s\n" "$GREEN" "$OFF" "$BOLD" "$*$OFF"; }
info()  { printf "    %s\n" "$*"; }
warn()  { printf "%s !! %s%s\n" "$YELLOW" "$*" "$OFF" >&2; }
die()   { printf "%s !! %s%s\n" "$RED" "$*" "$OFF" >&2; exit 1; }

run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    printf "    [dry-run] %s\n" "$*"
  else
    "$@"
  fi
}

# ------------------------------------------------------------------ args ----
usage() {
  cat <<'USAGE'
Usage: install.sh [options]

  --home DIR      install to DIR (default: ~/Inky)
  --no-wittypi    skip the Witty Pi real-time clock software
  --dry-run       print what would happen, change nothing
  -h, --help      this message
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --home)       INKY_HOME="$2"; shift 2 ;;
    --no-wittypi) INSTALL_WITTYPI=0; shift ;;
    --dry-run)    DRY_RUN=1; shift ;;
    -h|--help)    usage; exit 0 ;;
    *)            die "unknown option: $1 (try --help)" ;;
  esac
done

# ------------------------------------------------------------- pre-flight ----
step "Checking the machine"

[ "$(id -u)" -eq 0 ] && die "run this as your normal user, not root - it will use sudo where needed"

if ! command -v sudo >/dev/null 2>&1; then
  die "sudo is required"
fi

if [ -f /proc/device-tree/model ]; then
  MODEL="$(tr -d '\0' < /proc/device-tree/model)"
  info "Board: $MODEL"
  case "$MODEL" in
    *"Raspberry Pi"*) ;;
    *) warn "this does not look like a Raspberry Pi; continuing anyway" ;;
  esac
else
  warn "cannot identify the board; continuing anyway"
fi

if [ -f /etc/os-release ]; then
  . /etc/os-release
  info "OS: ${PRETTY_NAME:-unknown}"
  OS_CODENAME="${VERSION_CODENAME:-}"
else
  OS_CODENAME=""
fi

info "Install directory: $INKY_HOME"
info "Service user: $RUN_USER"

# --------------------------------------------------------------- packages ----
step "Installing system packages"

APT_PACKAGES=(
  python3 python3-pip python3-venv python3-dev
  python3-pil python3-numpy python3-rpi.gpio
  git rsync i2c-tools
  libopenjp2-7 libjpeg-dev zlib1g-dev
  bluetooth bluez
  fonts-dejavu-core
)

if [ "$DRY_RUN" -eq 0 ]; then
  sudo apt-get update -qq
  sudo apt-get install -y "${APT_PACKAGES[@]}"
else
  info "[dry-run] apt-get install ${APT_PACKAGES[*]}"
fi

# ------------------------------------------------------------- interfaces ----
step "Enabling SPI, I2C and Bluetooth"

if command -v raspi-config >/dev/null 2>&1; then
  run sudo raspi-config nonint do_spi 0    # 0 means "enable"
  run sudo raspi-config nonint do_i2c 0
  info "SPI and I2C enabled"
else
  warn "raspi-config not found - enable SPI and I2C yourself in /boot/config.txt"
fi

run sudo systemctl enable bluetooth
run sudo systemctl start bluetooth

# The RFCOMM transport needs the adapter discoverable and accepting connections.
if command -v bluetoothctl >/dev/null 2>&1 && [ "$DRY_RUN" -eq 0 ]; then
  bluetoothctl <<'BTEOF' >/dev/null 2>&1 || warn "could not configure bluetoothctl"
power on
discoverable on
pairable on
BTEOF
  info "Bluetooth adapter powered on and discoverable"
fi

# Let the service register an RFCOMM channel without being root.
if [ "$DRY_RUN" -eq 0 ]; then
  sudo usermod -aG bluetooth "$RUN_USER" || warn "could not add $RUN_USER to the bluetooth group"
fi

# ----------------------------------------------------------------- files ----
step "Installing the frame software"

SOURCE_DIR=""
if [ -d "$(dirname "$0")/../Inkymain" ]; then
  SOURCE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
  info "Installing from this clone: $SOURCE_DIR"
else
  CLONE_DIR="$(mktemp -d)"
  info "Cloning $REPO_URL ($BRANCH)"
  run git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$CLONE_DIR"
  SOURCE_DIR="$CLONE_DIR"
fi

run mkdir -p "$INKY_HOME"
if [ "$DRY_RUN" -eq 0 ]; then
  # Copy the program, but never clobber photos or the pairing secret.
  rsync -a --delete \
    --exclude 'savepic/' --exclude 'thumbs/' --exclude 'diapo/' \
    --exclude 'recent/' --exclude 'ID/' --exclude 'library.json' \
    --exclude 'pairing.json' --exclude '__pycache__/' \
    "$SOURCE_DIR/Inkymain/" "$INKY_HOME/"
fi

for dir in savepic thumbs img; do
  run mkdir -p "$INKY_HOME/$dir"
done

if [ "$DRY_RUN" -eq 0 ] && [ ! -f "$INKY_HOME/VERSION" ]; then
  ( cd "$SOURCE_DIR" && git describe --tags --always 2>/dev/null || echo "0.0.0" ) \
    | sed 's/^v//' > "$INKY_HOME/VERSION"
fi

run chmod +x "$INKY_HOME/inky_service.py" || true
[ -d "$INKY_HOME/schedules" ] && run chmod +x "$INKY_HOME/schedules/"*.sh || true

# ------------------------------------------------------------------ venv ----
step "Creating the Python environment"

VENV="$INKY_HOME/.venv"
# --system-site-packages so the apt build of RPi.GPIO and Pillow is reused;
# building those from source on a Pi Zero takes the better part of an hour.
if [ ! -d "$VENV" ]; then
  run python3 -m venv --system-site-packages "$VENV"
fi

PIP_PACKAGES=(inky requests qrcode)
if [ "$DRY_RUN" -eq 0 ]; then
  "$VENV/bin/pip" install --upgrade pip >/dev/null
  # Bookworm marks the system Python externally managed (PEP 668); installing
  # into this venv sidesteps that without --break-system-packages.
  "$VENV/bin/pip" install "${PIP_PACKAGES[@]}"
else
  info "[dry-run] pip install ${PIP_PACKAGES[*]}"
fi

# --------------------------------------------------------------- witty pi ----
if [ "$INSTALL_WITTYPI" -eq 1 ]; then
  step "Witty Pi (scheduled wake and sleep)"
  if [ -d "$HOME/wittypi" ]; then
    info "Already installed at ~/wittypi"
  else
    warn "Witty Pi software is not installed."
    info "The frame runs without it, but will never sleep or wake on its own."
    info "To install it:  curl -sSL https://www.uugear.com/repo/WittyPi4/install.sh | sudo bash"
  fi
else
  step "Skipping Witty Pi (--no-wittypi)"
fi

# ---------------------------------------------------------------- systemd ----
step "Installing the systemd service"

UNIT_PATH="/etc/systemd/system/${SERVICE_NAME}.service"
UNIT_CONTENT="[Unit]
Description=Inky Picture Frame service
After=network-online.target bluetooth.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${INKY_HOME}
Environment=INKY_HOME=${INKY_HOME}
ExecStart=${VENV}/bin/python ${INKY_HOME}/inky_service.py --home ${INKY_HOME}
Restart=on-failure
RestartSec=5

# The frame is powered off abruptly by the Witty Pi, so flush logs promptly.
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"

if [ "$DRY_RUN" -eq 0 ]; then
  printf '%s' "$UNIT_CONTENT" | sudo tee "$UNIT_PATH" >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable "$SERVICE_NAME"
else
  info "[dry-run] would write $UNIT_PATH"
fi

# The service needs to reboot, shut down and restart itself on request, without
# a password prompt there is no one present to answer.
SUDOERS_PATH="/etc/sudoers.d/inky-frame"
SUDOERS_CONTENT="${RUN_USER} ALL=(root) NOPASSWD: /sbin/shutdown, /sbin/reboot, /usr/bin/systemctl restart ${SERVICE_NAME}
"
if [ "$DRY_RUN" -eq 0 ]; then
  printf '%s' "$SUDOERS_CONTENT" | sudo tee "$SUDOERS_PATH" >/dev/null
  sudo chmod 0440 "$SUDOERS_PATH"
  sudo visudo -cf "$SUDOERS_PATH" >/dev/null || die "generated sudoers file is invalid"
  info "Granted passwordless reboot/shutdown to $RUN_USER (that list only)"
fi

# ---------------------------------------------------- retire the old paths ----
step "Retiring the e-mail workflow"

if crontab -l 2>/dev/null | grep -qE "Check_mail|diapo_eink|fonction_button"; then
  warn "Your crontab still starts the old e-mail programs."
  info "The service replaces all three. Remove those lines with: crontab -e"
else
  info "No old cron entries found"
fi

if [ -f /etc/rc.local ] && grep -qE "Check_mail|diapo_eink" /etc/rc.local 2>/dev/null; then
  warn "/etc/rc.local still starts the old programs - remove those lines"
fi

# ----------------------------------------------------------------- finish ----
step "Starting the service"

if [ "$DRY_RUN" -eq 0 ]; then
  sudo systemctl restart "$SERVICE_NAME"
  sleep 3
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    info "${GREEN}Running.${OFF}"
  else
    warn "The service did not start. Look at:  journalctl -u $SERVICE_NAME -n 50"
    exit 1
  fi
fi

cat <<EOF

${BOLD}Done.${OFF}

  The frame is showing a pairing QR code. Open the Inky app on your phone,
  tap "Add frame" and scan it. The secret is only ever shown on that screen -
  it is never sent over the network.

  Useful commands:

    systemctl status ${SERVICE_NAME}         is it running?
    journalctl -u ${SERVICE_NAME} -f         watch the log
    ${VENV}/bin/python ${INKY_HOME}/inky_service.py --pair
                                             show the QR again
    sudo systemctl restart ${SERVICE_NAME}   restart it

  If you have no camera to hand, the same screen prints the key as text.

  Note: unless the Witty Pi software is installed, the frame stays on all the
  time. That is convenient while setting up, but it is not how it is meant to
  live - see the README.

EOF
