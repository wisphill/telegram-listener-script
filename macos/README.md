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

## Connection and logs

Both entry points use the worker in `macos/telegram_listener.py`. Keep that
directory when copying the project to Termux. The worker reuses a verified
HTTPS connection, allows 12 seconds for connection setup and 50 seconds for
a 30-second long poll. It reconnects after transport errors. Poll retries
use randomized exponential delays capped at 60 seconds, subject to Telegram's
`retry_after` (30 seconds by default for 429 without a delay).

New log entries include local time and UTC offset. The first two transient
poll failures are silent. Persistent failures produce at most one warning
every five minutes and a recovery entry. Certificate, configuration and
rate-limit errors are reported immediately. Successful empty polls are quiet
after the first response. Message text, tokens and chat IDs are omitted.

The worker saves the offset after scheduling a wake job. It only
retries a confirmation after connection setup failure or explicit rate
limiting (three attempts total). An ambiguous delivery is logged instead of
risking duplicate messages.

## Wake confirmation

Set `WAKE_TAILSCALE_IP` in the root .env to the target PC's Tailscale IP.
Install the Tailscale CLI in PATH or /usr/local/bin/tailscale and enable
Tailscale at startup on the PC. Run `make install` after configuration changes.

Each /wake sends three packets 500 ms apart. Telegram receives the command
and packet timestamps after the first successful send. With a configured IP,
the listener starts checking for a live Tailscale pong after 15 seconds and
repeats the burst roughly every 25 seconds (up to five bursts in two minutes).
A reply stops further bursts and triggers an online notification. A timeout
means the PC could not be confirmed reachable. It may still have booted.
Commands received during an active job share its result. Without an IP only
one burst is sent and no online status is claimed.
