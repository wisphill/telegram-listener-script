#!/data/data/com.termux/files/usr/bin/bash

# Keep Termux awake while the Telegram listener is running.
termux-wake-lock

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$SCRIPT_DIR" || exit 1

exec python3 telegram_listener.py
