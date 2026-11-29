"""WebRTC ICE configuration (STUN/TURN) for the audio link.

STUN lets two peers behind NAT discover their public addresses; TURN relays the media when a
direct path is impossible (symmetric NAT, strict firewalls). Without at least STUN the audio link
only works when both sides can reach each other directly (same LAN), so a public STUN server is
the default. A TURN server is used only when configured through the environment.
"""

from __future__ import annotations

import os

DEFAULT_STUN = ("stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302")


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def ice_servers(env: dict[str, str] | None = None) -> list[dict[str, object]]:
    """Build the iceServers list from the environment.

    LUMADESK_STUN        comma-separated STUN urls ("-" disables STUN entirely)
    LUMADESK_TURN_URL    comma-separated TURN urls (enables a TURN entry)
    LUMADESK_TURN_USER   optional TURN username
    LUMADESK_TURN_PASSWORD optional TURN credential
    """
    env = dict(os.environ if env is None else env)
    servers: list[dict[str, object]] = []

    raw_stun = env.get("LUMADESK_STUN")
    if raw_stun is None:
        stun = list(DEFAULT_STUN)
    elif raw_stun.strip() in ("", "-"):
        stun = []
    else:
        stun = _split(raw_stun)
    if stun:
        servers.append({"urls": stun})

    turn_urls = _split(env.get("LUMADESK_TURN_URL", ""))
    if turn_urls:
        entry: dict[str, object] = {"urls": turn_urls}
        if env.get("LUMADESK_TURN_USER"):
            entry["username"] = env["LUMADESK_TURN_USER"]
        if env.get("LUMADESK_TURN_PASSWORD"):
            entry["credential"] = env["LUMADESK_TURN_PASSWORD"]
        servers.append(entry)

    return servers
