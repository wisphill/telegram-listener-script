#!/usr/bin/env python3
"""Run the shared Telegram listener in Termux or a container."""
from pathlib import Path

from macos.telegram_listener import main


if __name__ == "__main__":
    offset = Path("/data/tg.offset")
    main(offset if offset.exists() else Path("tg.offset"))
