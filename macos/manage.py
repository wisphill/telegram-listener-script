#!/usr/bin/env python3
"""Install or remove the macOS per-user launch agent."""
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "local.telegram-wake-listener"
HOME = Path.home()
APP = HOME / "Library/Application Support/TelegramWakeListener"
AGENT = HOME / "Library/LaunchAgents" / (LABEL + ".plist")
SOURCE = Path(__file__).resolve().parent


def launchctl(*args, check=True):
    return subprocess.run(["launchctl", *args], check=check)


def stop_if_loaded():
    """Stop an existing agent; a missing agent is normal on first install."""
    service = f"gui/{os.getuid()}/{LABEL}"
    result = subprocess.run(
        ["launchctl", "print", service],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode == 0:
        launchctl("bootout", service)


def install():
    if sys.platform != "darwin":
        raise SystemExit("Installation requires macOS.")
    config = SOURCE.parent / ".env"
    if not config.is_file():
        raise SystemExit("Create the root .env from .env.example before installing.")
    APP.mkdir(parents=True, exist_ok=True)
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    stop_if_loaded()
    shutil.copyfile(SOURCE / "telegram_listener.py", APP / "telegram_listener.py")
    # Resolve the interpreter now: launchd has a minimal PATH. Do not use a venv
    # that may later be deleted or moved.
    python = str(Path(sys.executable).resolve())
    plist = {
        "Label": LABEL,
        "ProgramArguments": [python, "-u", str(APP / "telegram_listener.py")],
        "WorkingDirectory": str(APP),
        "EnvironmentVariables": {"TELEGRAM_ENV_FILE": str(config)},
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "StandardOutPath": str(APP / "listener.log"),
        "StandardErrorPath": str(APP / "listener.error.log"),
    }
    domain = f"gui/{os.getuid()}"
    with AGENT.open("wb") as file:
        plistlib.dump(plist, file)
    try:
        launchctl("bootstrap", domain, str(AGENT))
    except subprocess.CalledProcessError:
        raise SystemExit("Could not load the agent. Run install as the logged-in macOS user in a GUI session.")
    print(f"Installed and started {LABEL}. Logs and offset: {APP}")


def uninstall():
    if sys.platform != "darwin":
        raise SystemExit("Uninstallation requires macOS.")
    stop_if_loaded()
    if AGENT.exists():
        AGENT.unlink()
    # Preserve logs and offset for a future reinstall.
    print(f"Uninstalled {LABEL}. Data retained in {APP}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("install", "uninstall"):
        raise SystemExit("Usage: manage.py install|uninstall")
    globals()[sys.argv[1]]()
