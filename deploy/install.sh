#!/usr/bin/env bash
# Install or update crous-bot as a systemd service on a Linux server.
# Usage (from the repository folder):  sudo ./deploy/install.sh
set -euo pipefail

APP_DIR=/opt/crous-bot
APP_USER=crous-bot
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo $0" >&2
  exit 1
fi
command -v python3 >/dev/null || { echo "python3 is required (apt install python3 python3-venv)" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
  || { echo "Python 3.10+ is required" >&2; exit 1; }

id "$APP_USER" &>/dev/null || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"

install -d -o root -g root -m 755 "$APP_DIR"
install -d -o "$APP_USER" -g "$APP_USER" -m 750 "$APP_DIR/data"
rm -rf "$APP_DIR/crous_bot"
cp -r "$SRC_DIR/crous_bot" "$SRC_DIR/requirements.txt" "$APP_DIR/"

if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  python3 -m venv "$APP_DIR/.venv" \
    || { echo "Could not create a virtualenv (apt install python3-venv)" >&2; exit 1; }
fi
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

install -m 644 "$SRC_DIR/deploy/crous-bot.service" /etc/systemd/system/crous-bot.service
systemctl daemon-reload

if [[ ! -f "$APP_DIR/.env" ]]; then
  if [[ -f "$SRC_DIR/.env" ]]; then
    install -o root -g "$APP_USER" -m 640 "$SRC_DIR/.env" "$APP_DIR/.env"
  else
    install -o root -g "$APP_USER" -m 640 "$SRC_DIR/.env.example" "$APP_DIR/.env"
    echo
    echo "Created $APP_DIR/.env from the example. Fill it in, then run:"
    echo "  cd $APP_DIR && sudo -u $APP_USER .venv/bin/python -m crous_bot --test-email"
    echo "  sudo systemctl enable --now crous-bot"
    exit 0
  fi
fi

# Check the configuration before (re)starting the service.
( cd "$APP_DIR" && runuser -u "$APP_USER" -- "$APP_DIR/.venv/bin/python" -m crous_bot --check >/dev/null ) \
  || { echo "Configuration check failed: fix $APP_DIR/.env, then rerun this script." >&2; exit 1; }

systemctl enable crous-bot >/dev/null
systemctl restart crous-bot
echo "crous-bot is running. Logs: journalctl -u crous-bot -f"
