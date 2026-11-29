"""Startup banner (T09/D19): Local / Network / Tunnel / Admin lines + firewall self-check."""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Callable

from .netinfo import Candidate


def check_health(
    host: str, port: int, *, timeout: float = 1.0, open_url: Callable = urllib.request.urlopen
) -> bool:
    url = f"http://{host}:{port}/healthz"
    try:
        with open_url(url, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except (OSError, urllib.error.URLError, ValueError):
        return False


def firewall_hint(port: int) -> str:
    return (
        "  If other devices cannot connect, allow the port in the firewall:\n"
        f'    netsh advfirewall firewall add rule name="Lumadesk {port}" '
        f"dir=in action=allow protocol=TCP localport={port}"
    )


def render(
    *,
    version: str,
    public_port: int,
    admin_port: int,
    candidates: list[Candidate],
    tunnel_url: str | None,
    tunnel_hint: str,
    health_ok: bool | None,
    local_ok: bool | None = None,
    scheme: str = "http",
) -> str:
    lines: list[str] = [f"Lumadesk {version} - remote support is ready", ""]
    lines.append(f"  Local    : {scheme}://localhost:{public_port}")

    lans = [c for c in candidates if c.label == "LAN"]
    if lans:
        primary = next((c for c in lans if c.primary), lans[0])
        lines.append(f"  Network  : {scheme}://{primary.address}:{public_port}   (primary)")
        for c in lans:
            if c.address != primary.address:
                lines.append(f"             {scheme}://{c.address}:{public_port}")
    else:
        lines.append("  Network  : not available (no LAN IPv4 address found)")

    for c in candidates:
        if c.label == "VPN":
            lines.append(f"  VPN      : {scheme}://{c.address}:{public_port}")

    if tunnel_url:
        lines.append(f"  Tunnel   : {tunnel_url}")
    else:
        lines.append(f"  Tunnel   : not available ({tunnel_hint})")

    lines.append("")
    lines.append(f"  Admin (local only): http://127.0.0.1:{admin_port}")
    lines.append("")

    if health_ok is True:
        lines.append("  Firewall self-check: PASS (host can reach its own /healthz)")
    elif health_ok is False:
        if local_ok:
            lines.append(
                "  Firewall self-check: FAIL for other devices "
                "(127.0.0.1 works, the LAN address does not - firewall likely blocks them)"
            )
        else:
            lines.append("  Firewall self-check: FAIL (host cannot reach its own /healthz)")
        lines.append(firewall_hint(public_port))
    else:
        lines.append("  Firewall self-check: skipped")

    if scheme == "http" and not tunnel_url:
        lines.append(
            "  WARNING: plain HTTP - traffic is not encrypted. Use a tunnel (menu option 4) "
            "for internet access."
        )
    return "\n".join(lines)
