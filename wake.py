#!/usr/bin/env python3
"""Send a Wake-on-LAN magic packet from Termux."""

import socket


TARGET_MAC = "70:85:c2:7c:0f:c5"
BROADCAST_ADDRESS = "192.168.1.255"
WOL_PORT = 9


def wake() -> None:
    mac = bytes.fromhex(TARGET_MAC.replace(":", ""))
    if len(mac) != 6:
        raise ValueError("TARGET_MAC must contain exactly six bytes")

    payload = b"\xff" * 6 + mac * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp.bind(("0.0.0.0", 0))
        udp.sendto(payload, (BROADCAST_ADDRESS, WOL_PORT))

    print(f"Sent magic packet to {TARGET_MAC} successfully.")


if __name__ == "__main__":
    wake()
