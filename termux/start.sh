#!/data/data/com.termux/files/usr/bin/bash

# Keep Termux awake
termux-wake-lock

# Navigate to Telegram listener directory
cd "$HOME/telegram-listener-script" || exit 1

# Log startup
echo "$(date): Starting Telegram listener" >> "$HOME/boot.log"

# Run Telegram listener
exec python3 telegram_listener.py >> "$HOME/telegram-listener.log" 2>&1