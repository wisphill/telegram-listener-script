# Telegram Wake-on-LAN listener

Run this in Termux to wake `70:85:c2:7c:0f:c5` using a Telegram `/wake` command.

```sh
pkg install python
cd /path/to/telegram-listener-script
export TOKEN='your-telegram-bot-token'
export CHAT_ID='your-telegram-chat-id'
python telegram_listener.py
```

The listener stores its Telegram update position in `tg.offset`, preventing old
commands from running again. To send a wake packet manually:

```sh
python wake.py
```

For a macOS background worker, including Intel and Apple silicon setup, see
[macos/README.md](macos/README.md).
