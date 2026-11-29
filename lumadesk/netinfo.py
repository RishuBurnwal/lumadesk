"""Network info for the startup banner (D19): pure filtering + primary selection."""

from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

VIRTUAL_ADAPTER_RE = re.compile(
    r"docker|veth|^br-|virbr|vbox|virtualbox|vmnet|vethernet|wsl", re.IGNORECASE
)
VPN_NETWORK = ipaddress.ip_network("100.64.0.0/10")  # RFC 6598 CGNAT (Tailscale etc.)


@dataclass(frozen=True)
class Candidate:
    name: str
    address: str
    label: str  # "LAN" or "VPN"
    primary: bool = False


def classify(address: str) -> str | None:
    """Return 'LAN', 'VPN', or None when the address should be skipped."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return None
    if ip.version != 4 or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        return None
    if ip in VPN_NETWORK:
        return "VPN"
    if ip.is_private:
        return "LAN"
    return None


def is_virtual_adapter(name: str) -> bool:
    return bool(VIRTUAL_ADAPTER_RE.search(name))


def candidates(
    addresses: Mapping[str, Iterable[str]],
    up: Mapping[str, bool] | None = None,
) -> list[Candidate]:
    """Filter interface addresses down to usable LAN/VPN candidates."""
    result: list[Candidate] = []
    for name, addrs in addresses.items():
        if is_virtual_adapter(name):
            continue
        if up is not None and not up.get(name, False):
            continue
        for address in addrs:
            label = classify(address)
            if label is not None:
                result.append(Candidate(name=name, address=address, label=label))
    return result


def mark_primary(cands: list[Candidate], primary_ip: str | None) -> list[Candidate]:
    """Flag the candidate matching primary_ip; fall back to the first LAN, then first."""
    chosen = None
    if primary_ip:
        chosen = next((c.address for c in cands if c.address == primary_ip), None)
    if chosen is None:
        first_lan = next((c.address for c in cands if c.label == "LAN"), None)
        chosen = first_lan or (cands[0].address if cands else None)
    return [
        Candidate(c.name, c.address, c.label, primary=(c.address == chosen)) for c in cands
    ]


def udp_primary_ip() -> str | None:
    """Address the OS would use for outbound traffic. Sends no packet (D19)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None


def collect() -> list[Candidate]:
    """Real interfaces -> candidates with the primary flagged."""
    import psutil

    addresses: dict[str, list[str]] = {}
    for name, addrs in psutil.net_if_addrs().items():
        addresses[name] = [a.address for a in addrs if a.family == socket.AF_INET]
    up = {name: st.isup for name, st in psutil.net_if_stats().items()}
    return mark_primary(candidates(addresses, up), udp_primary_ip())
