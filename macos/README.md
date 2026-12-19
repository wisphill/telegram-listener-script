# macOS Telegram Wake-on-LAN listener

This is a per-user `launchd` agent. Telegram long polling keeps the worker idle
while waiting for messages; `launchd` starts it at login and restarts it if it
exits. Cron is intended for scheduled jobs and is not needed for this
continuous listener. The Mac must be awake, connected to the network, and the
user must be logged in; the agent does not prevent sleep or start at boot before
login.

## Setup

On macOS Intel (amd64/x86_64) or Apple silicon (arm64), install Python 3 and
make sure `python3` and `make` are available. The Python script is
architecture-independent; there is no architecture-specific binary to compile.
Run these commands as the macOS user who will run the listener, in a logged-in
GUI session:

```sh
cd /path/to/telegram-listener-script
cp .env.example .env
# Edit .env and set TOKEN and CHAT_ID.
make build
make install
```

`make install` copies the worker into
`~/Library/Application Support/TelegramWakeListener`, installs the launch
agent, and starts it. The worker reads the repository root `.env` directly;
keep the repository at the same path after installation. To change credentials,
edit the root `.env` and run `make install` again to restart the worker. The installer uses the Python interpreter selected by
`PYTHON` (default `python3`); it must remain installed at the same path. For
example, `make install PYTHON=/usr/local/bin/python3` selects an Intel Python.

The worker listens for `/wake` in the configured chat or channel and sends the
same packet as the Termux version, to MAC `70:85:c2:7c:0f:c5` on broadcast
address `192.168.1.255`, UDP port 9. Adjust these constants in
`telegram_listener.py` before installing if your network differs. Configure the
bot for the target chat/channel. Run only one listener for a given bot token:
Telegram `getUpdates` consumers compete for the same updates. Stop the Termux
listener before starting this one.

Logs are in `~/Library/Application Support/TelegramWakeListener/listener.log`
and `listener.error.log`. The Telegram offset is stored alongside them. To
check the job, run `launchctl print gui/$(id -u)/local.telegram-wake-listener`.

```sh
make uninstall
```

Uninstall stops and removes the launch agent but preserves the installed data,
including logs and offset, for a future reinstall. Delete
`~/Library/Application Support/TelegramWakeListener` manually if no longer
needed.
