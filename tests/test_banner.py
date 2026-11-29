"""Tests for the startup banner (T09)."""

from lumadesk import banner
from lumadesk.netinfo import Candidate

CANDS = [
    Candidate("Wi-Fi", "192.168.1.20", "LAN", primary=True),
    Candidate("Wi-Fi", "192.168.1.21", "LAN"),
    Candidate("Tailscale", "100.64.0.7", "VPN"),
]


def test_banner_all_lines():
    text = banner.render(
        version="0.1.0",
        public_port=8765,
        admin_port=8766,
        candidates=CANDS,
        tunnel_url="https://abc.ngrok.app",
        tunnel_hint="start with --tunnel ngrok",
        health_ok=True,
    )
    assert "Local    : http://localhost:8765" in text
    assert "Network  : http://192.168.1.20:8765   (primary)" in text
    assert "http://192.168.1.21:8765" in text
    assert "VPN      : http://100.64.0.7:8765" in text
    assert "Tunnel   : https://abc.ngrok.app" in text
    assert "Admin (local only): http://127.0.0.1:8766" in text
    assert "Firewall self-check: PASS" in text
    assert "WARNING" not in text  # tunnel present -> no plain-HTTP warning


def test_banner_unavailable_and_fail():
    text = banner.render(
        version="0.1.0",
        public_port=8765,
        admin_port=8766,
        candidates=[],
        tunnel_url=None,
        tunnel_hint="start with --tunnel ngrok",
        health_ok=False,
    )
    assert "Network  : not available" in text
    assert "Tunnel   : not available (start with --tunnel ngrok)" in text
    assert "Firewall self-check: FAIL" in text
    assert "netsh advfirewall firewall add rule" in text
    assert "WARNING: plain HTTP" in text


def test_tunnel_https_suppresses_warning():
    text = banner.render(
        version="0.1.0",
        public_port=8765,
        admin_port=8766,
        candidates=CANDS,
        tunnel_url="https://abc.ngrok.app",
        tunnel_hint="",
        health_ok=True,
    )
    assert "WARNING" not in text
    assert "Local    : http://localhost:8765" in text
    assert "Tunnel   : https://abc.ngrok.app" in text


def test_https_scheme_no_warning():
    text = banner.render(
        version="0.1.0",
        public_port=443,
        admin_port=444,
        candidates=CANDS,
        tunnel_url="https://x.trycloudflare.com",
        tunnel_hint="",
        health_ok=None,
        scheme="https",
    )
    assert "WARNING" not in text
    assert "Firewall self-check: skipped" in text
    assert "Local    : https://localhost:443" in text


def test_banner_lan_blocked_but_local_ok():
    text = banner.render(
        version="0.1.0",
        public_port=8765,
        admin_port=8766,
        candidates=CANDS,
        tunnel_url=None,
        tunnel_hint="hint",
        health_ok=False,
        local_ok=True,
    )
    assert "FAIL for other devices" in text
    assert "127.0.0.1 works" in text
    assert "netsh advfirewall" in text


def test_check_health_true_and_false():
    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    assert banner.check_health("1.2.3.4", 80, open_url=lambda url, timeout: Resp()) is True

    def boom(url, timeout):
        raise OSError("refused")

    assert banner.check_health("1.2.3.4", 80, open_url=boom) is False
