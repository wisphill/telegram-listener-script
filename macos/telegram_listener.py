#!/usr/bin/env python3
"""Listen for Telegram /wake commands and send a Wake-on-LAN packet.

Runs as a macOS launch agent; no third-party Python modules are required.
"""

import http.client
import json
import logging
import os
import random
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode, urlsplit
from urllib.request import getproxies, proxy_bypass


ROOT_DIR = Path(__file__).resolve().parent


def load_env_file() -> None:
    """Load the configured environment file, defaulting to the project root."""
    env_file = Path(os.environ.get("TELEGRAM_ENV_FILE", ROOT_DIR.parent / ".env"))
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
LOG = logging.getLogger("listener")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S %z"

TARGET_MAC = "70:85:c2:7c:0f:c5"
BROADCAST_ADDRESS = "192.168.1.255"
WOL_PORT = 9
TAILSCALE_IP = os.getenv("WAKE_TAILSCALE_IP")
TAILSCALE = shutil.which("tailscale") or "/usr/local/bin/tailscale"
WAKE_WINDOW = 120
MAX_ATTEMPTS = 5


def save_offset(path: Path, offset: int) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(str(offset), encoding="utf-8")
    temporary.replace(path)


def load_offset(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except FileNotFoundError:
        save_offset(path, 0)
        return 0


def wake() -> None:
    """Send a Wake-on-LAN magic packet to the configured machine."""
    mac = bytes.fromhex(TARGET_MAC.replace(":", ""))
    payload = b"\xff" * 6 + mac * 16

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp.bind(("0.0.0.0", 0))
        udp.sendto(payload, (BROADCAST_ADDRESS, WOL_PORT))


class RequestFailure(Exception):
    def __init__(self, reason, retry_after=0, permanent=False):
        super().__init__(reason)
        self.retry_after = retry_after
        self.permanent = permanent


class Telegram:
    def __init__(self):
        self.context = ssl.create_default_context()
        self.connection = None

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def connect(self):
        host = "api.telegram.org"
        proxy = getproxies().get("https")
        if proxy and not proxy_bypass(host):
            target = urlsplit(proxy if "://" in proxy else "http://" + proxy)
            if target.scheme != "http" or target.username or not target.hostname:
                raise RequestFailure("unsupported proxy configuration", permanent=True)
            self.connection = http.client.HTTPSConnection(
                target.hostname, target.port or 80, timeout=12, context=self.context)
            self.connection.set_tunnel(host, 443)
        else:
            self.connection = http.client.HTTPSConnection(host, timeout=12, context=self.context)
        self.connection.connect()

    def request(self, method, **params):
        # Only retry a confirmation when we know it was never submitted.
        connecting = self.connection is None
        try:
            if connecting:
                self.connect()
            connecting = False
            connection = self.connection
            connection.sock.settimeout(50 if method == "getUpdates" else 15)
            connection.request("POST", f"/bot{TOKEN}/{method}", urlencode(params),
                               {"Content-Type": "application/x-www-form-urlencoded"})
            with connection.getresponse() as response:
                status = response.status
                retry = response.getheader("Retry-After", "")
                body = response.read()
                if response.will_close:
                    self.close()
        except ssl.SSLCertVerificationError:
            self.close()
            raise RequestFailure("certificate verification failed", permanent=True) from None
        except (OSError, http.client.HTTPException) as error:
            self.close()
            reason = "connect" if connecting else "request"
            raise RequestFailure(f"{reason} {type(error).__name__}",
                                 permanent=method == "sendMessage" and reason == "request") from None

        try:
            data = json.loads(body)
        except (ValueError, UnicodeError):
            data = None
        if isinstance(data, dict) and data.get("ok") and status == 200:
            result = data.get("result")
            if method != "getUpdates" or isinstance(result, list):
                return result
        if not isinstance(data, dict):
            data = {}
        code = data.get("error_code", status)
        if not isinstance(code, int):
            code = status
        parameters = data.get("parameters")
        wait = parameters.get("retry_after", retry) if isinstance(parameters, dict) else retry
        delay = int(wait) if str(wait).isdigit() else 0
        if code == 429 and not delay:
            delay = 30
        reason = f"API {code}" if code != 200 else "invalid response"
        raise RequestFailure(reason, delay, permanent=(
            (400 <= code < 500 and code != 429) or
            (method == "sendMessage" and code != 429)))

    def call(self, method, **params):
        failures = 0
        started = time.monotonic()
        last_warning = None
        while True:
            try:
                result = self.request(method, **params)
            except RequestFailure as error:
                failures += 1
                if method == "sendMessage" and (error.permanent or failures >= 3):
                    LOG.error("Confirmation unsuccessful or unverified (%s)", error)
                    if error.retry_after:
                        time.sleep(error.retry_after)
                    return
                ceiling = min(60, 2 ** min(failures, 6))
                delay = max(error.retry_after, random.uniform(ceiling / 2, ceiling))
                if error.permanent:
                    delay = max(60, delay)
                now = time.monotonic()
                if (error.permanent or failures >= 3 or error.retry_after) and (
                        last_warning is None or now - last_warning >= 300):
                    LOG.warning("%s unavailable (%s), failures=%d, retry in %.1fs",
                                method, error, failures, delay)
                    last_warning = now
                time.sleep(delay)
                continue
            if last_warning is not None:
                LOG.info("%s recovered after %.1fs (%d retries)",
                         method, time.monotonic() - started, failures)
            if method == "sendMessage":
                LOG.info("Wake confirmation sent")
            return result


def online(timeout):
    """Require a live reply from the configured peer, even over a relay."""
    try:
        reply = subprocess.run(
            [TAILSCALE, "ping", "--c=1", "--timeout=3s", "--until-direct=false", TAILSCALE_IP],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return False
    return reply.returncode == 0 and "pong from" in reply.stdout.lower()


def wake_and_report(report, update_id, request_log):
    start = time.monotonic()
    deadline = start + WAKE_WINDOW
    attempts = 0
    packets = 0
    notified = False
    next_attempt = start
    next_probe = start + 15
    while time.monotonic() < deadline:
        now = time.monotonic()
        if now >= next_probe and now < deadline:
            try:
                if online(min(5, deadline - now)):
                    elapsed = round(time.monotonic() - start)
                    LOG.info("PC online, update=%d attempts=%d elapsed=%ds",
                             update_id, attempts, elapsed)
                    report((
                        f"✅ PC đã online qua Tailscale ({TAILSCALE_IP})\n"
                        f"Xác nhận lúc: {time.strftime(TIME_FORMAT)}\n"
                        f"Số lần thử: {attempts}/{MAX_ATTEMPTS} · Đã chờ: {elapsed} giây"))
                    return
            except OSError as error:
                LOG.error("Cannot run Tailscale, errno=%s", error.errno)
                report("⚠️ Không chạy được Tailscale để xác nhận PC online.")
                return
            next_probe = min(time.monotonic() + 5, deadline)
            continue
        if attempts < MAX_ATTEMPTS and now >= next_attempt:
            attempts += 1
            next_attempt = now + 25
            for index in range(3):
                if index:
                    time.sleep(0.5)
                try:
                    wake()
                except OSError as error:
                    LOG.error("Wake packet failed, update=%d errno=%s", update_id, error.errno)
                    continue
                packets += 1
                if packets == 1:
                    sent_at = time.strftime(TIME_FORMAT)
            LOG.info("Wake update=%d attempt=%d total_packets=%d MAC=%s",
                     update_id, attempts, packets, TARGET_MAC)
            if packets and not notified:
                notified = True
                report((
                    f"📡 Đã gửi gói Wake-on-LAN\nMAC: {TARGET_MAC}\n"
                    f"{request_log}\nGửi gói đầu tiên: {sent_at}"))
            if not TAILSCALE_IP:
                if not packets:
                    report("⚠️ Không gửi được gói Wake-on-LAN.")
                return
            continue
        until = min(deadline, next_probe, next_attempt if attempts < MAX_ATTEMPTS else deadline)
        time.sleep(max(0, until - time.monotonic()))

    LOG.warning("PC online status unconfirmed, update=%d attempts=%d packets=%d",
                update_id, attempts, packets)
    report((
        f"⚠️ Chưa xác nhận được PC online qua Tailscale ({TAILSCALE_IP}).\n"
        f"Đã thử {attempts} lần, gửi {packets} gói trong {WAKE_WINDOW} giây."))


def handle_wake(update_id, request_log):
    # The polling connection may be blocked in getUpdates for 30 seconds.
    telegram = Telegram()
    try:
        # Keep replies ordered without delaying probes during Telegram retries.
        with ThreadPoolExecutor(max_workers=1) as sender:
            def report(text):
                sender.submit(telegram.call, "sendMessage", chat_id=CHAT_ID, text=text)

            wake_and_report(report, update_id, request_log)
    finally:
        telegram.close()


def message_from_update(update: dict) -> Optional[dict]:
    # Telegram commands can arrive as ordinary, edited, or channel messages.
    return update.get("message") or update.get("edited_message") or update.get("channel_post")


def main(offset_file: Path = ROOT_DIR / "tg.offset") -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%Y-%m-%dT%H:%M:%S%z")
    if not TOKEN or not CHAT_ID:
        LOG.error("TOKEN and CHAT_ID must be set")
        raise SystemExit(1)

    offset = load_offset(offset_file)
    telegram = Telegram()
    LOG.info("Telegram listener started, Tailscale verification=%s", bool(TAILSCALE_IP))
    worker = None
    first_poll = True
    while True:
        updates = telegram.call("getUpdates", timeout=30, offset=offset)
        received_at = time.strftime(TIME_FORMAT)
        if first_poll:
            LOG.info("Telegram polling active")
            first_poll = False
        for update in updates:
            update_id = update["update_id"]
            message = message_from_update(update) or {}
            chat_id = str(message.get("chat", {}).get("id", ""))
            words = message.get("text", "").split(maxsplit=1)
            should_wake = chat_id == CHAT_ID and words and words[0].split("@", 1)[0] == "/wake"
            if should_wake:
                timestamp = message.get("edit_date") or message.get("date")
                telegram_at = (time.strftime(TIME_FORMAT, time.localtime(timestamp))
                               if timestamp else "Không rõ")
                action = "Sửa lệnh" if message.get("edit_date") else "Gửi lệnh"
                LOG.info("Received /wake, update=%d telegram_at=%s received_at=%s",
                         update_id, telegram_at, received_at)
                request_log = (f"{action} /wake trên Telegram: {telegram_at}\n"
                               f"Máy nhận lệnh: {received_at}")
                if worker and worker.is_alive():
                    LOG.info("Wake already in progress, update=%d", update_id)
                else:
                    worker = threading.Thread(target=handle_wake, args=(update_id, request_log))
                    worker.start()

            offset = update_id + 1
            save_offset(offset_file, offset)


if __name__ == "__main__":
    main()
