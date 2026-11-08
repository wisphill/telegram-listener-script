#!/usr/bin/env python3
"""Listen for Telegram /wake commands and send a Wake-on-LAN packet.

Designed to run with the Python package shipped by Termux; no third-party
Python modules are required.
"""

import json
import os
import socket
import time
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen


ROOT_DIR = Path(__file__).resolve().parent


def load_env_file() -> None:
    """Load environment variables from a .env in the same directory as this script."""
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_env_file()

TOKEN = os.getenv("TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
OFFSET_FILE = Path("/data/tg.offset")

# Use the current directory when the persistent container volume is absent,
# which is the normal case when this is run directly in Termux.
if not OFFSET_FILE.exists():
    OFFSET_FILE = Path("tg.offset")

TARGET_MAC = "70:85:c2:7c:0f:c5"
BROADCAST_ADDRESS = "192.168.1.255"
WOL_PORT = 9


def save_offset(offset: int) -> None:
    OFFSET_FILE.write_text(str(offset), encoding="utf-8")


def load_offset() -> int:
    try:
        return int(OFFSET_FILE.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError, OSError):
        save_offset(0)
        return 0


def wake() -> None:
    """Send a Wake-on-LAN magic packet to the configured machine."""
    mac = bytes.fromhex(TARGET_MAC.replace(":", ""))
    payload = b"\xff" * 6 + mac * 16

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp.bind(("0.0.0.0", 0))
        udp.sendto(payload, (BROADCAST_ADDRESS, WOL_PORT))

    print(f"Sent magic packet to {TARGET_MAC} successfully.")


def get_updates(offset: int) -> dict:
    parameters = urlencode({"timeout": 30, "offset": offset})
    url = f"https://api.telegram.org/bot{TOKEN}/getUpdates?{parameters}"
    # HTTP timeout slightly exceeds Telegram's long-poll timeout.
    with urlopen(url, timeout=40) as response:
        return json.loads(response.read().decode("utf-8"))


def send_message(chat_id: str, text: str) -> None:
    """Send a Telegram message to the provided chat."""
    parameters = urlencode({"chat_id": chat_id, "text": text})
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage?{parameters}"
    with urlopen(url, timeout=10) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError(f"Telegram message failed: {result}")

    print(f"Telegram message sent to {chat_id}: {text}")


def message_from_update(update: dict) -> Optional[dict]:
    # Telegram commands can arrive as ordinary, edited, or channel messages.
    return update.get("message") or update.get("edited_message") or update.get("channel_post")


def main() -> None:
    if not TOKEN or not CHAT_ID:
        raise SystemExit("TOKEN and CHAT_ID environment variables must be set.")

    offset = load_offset()
    print("Telegram listener started...")
    print(f"Using offset file: {OFFSET_FILE}")
    print(f"Watching chat ID: {CHAT_ID}")

    while True:
        try:
            response = get_updates(offset)
            if not response.get("ok"):
                print(f"Telegram API error: {response}")
                time.sleep(5)
                continue

            for update in response.get("result", []):
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    offset = update_id + 1

                message = message_from_update(update)
                if message:
                    chat_id = str(message.get("chat", {}).get("id", ""))
                    text = message.get("text", "")
                    print(f"Chat ID: {chat_id}")
                    if text:
                        print(f"Message: {text}")

                    # Support '/wake' as well as '/wake@bot_name' in groups.
                    command = text.split(maxsplit=1)[0] if text else ""
                    if chat_id == str(CHAT_ID) and (command == "/wake" or command.startswith("/wake@")):
                        print("Wake command received")
                        wake()
                        try:
                            send_message(chat_id, "Wake-on-LAN packet sent successfully.")
                        except (HTTPError, URLError, TimeoutError, OSError, RuntimeError, json.JSONDecodeError) as error:
                            print(f"Failed to send wake confirmation: {error}")

                if isinstance(update_id, int):
                    save_offset(offset)

        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
            print(f"Telegram request failed or timed out: {error}")
            time.sleep(5)

        time.sleep(1)


if __name__ == "__main__":
    main()
