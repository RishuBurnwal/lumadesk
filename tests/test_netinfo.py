"""Tests for netinfo filtering and primary selection (T07)."""

from lumadesk import netinfo


def test_classify():
    assert netinfo.classify("192.168.1.10") == "LAN"
    assert netinfo.classify("10.0.0.5") == "LAN"
    assert netinfo.classify("172.16.4.4") == "LAN"
    assert netinfo.classify("100.64.0.7") == "VPN"
    assert netinfo.classify("127.0.0.1") is None
    assert netinfo.classify("169.254.1.1") is None
    assert netinfo.classify("8.8.8.8") is None
    assert netinfo.classify("not-an-ip") is None


def test_virtual_adapters_filtered():
    addrs = {
        "Docker0": ["172.17.0.1"],
        "vEthernet (WSL)": ["172.30.0.1"],
        "VirtualBox Host-Only": ["192.168.56.1"],
        "vmnet8": ["192.168.79.1"],
        "vboxnet0": ["192.168.99.1"],
        "br-abc123": ["172.18.0.1"],
        "virbr0": ["192.168.122.1"],
        "Wi-Fi": ["192.168.1.20"],
    }
    up = dict.fromkeys(addrs, True)
    got = netinfo.candidates(addrs, up)
    assert [(c.name, c.address) for c in got] == [("Wi-Fi", "192.168.1.20")]


def test_down_interfaces_excluded():
    addrs = {"Wi-Fi": ["192.168.1.20"], "Ethernet": ["192.168.1.21"]}
    up = {"Wi-Fi": True, "Ethernet": False}
    got = netinfo.candidates(addrs, up)
    assert [c.address for c in got] == ["192.168.1.20"]


def test_primary_from_probe():
    cands = netinfo.candidates(
        {"Wi-Fi": ["192.168.1.20"], "Tailscale": ["100.64.0.7"]}, {"Wi-Fi": True, "Tailscale": True}
    )
    marked = netinfo.mark_primary(cands, "192.168.1.20")
    primary = [c for c in marked if c.primary]
    assert len(primary) == 1 and primary[0].address == "192.168.1.20"


def test_primary_falls_back_to_lan_then_first():
    cands = netinfo.candidates(
        {"Tailscale": ["100.64.0.7"], "Wi-Fi": ["192.168.1.20"]},
        {"Tailscale": True, "Wi-Fi": True},
    )
    # probe returned some unrelated address -> pick first LAN
    marked = netinfo.mark_primary(cands, "192.168.9.9")
    assert [c.address for c in marked if c.primary] == ["192.168.1.20"]

    only_vpn = netinfo.candidates({"Tailscale": ["100.64.0.7"]}, {"Tailscale": True})
    marked_vpn = netinfo.mark_primary(only_vpn, None)
    assert [c.address for c in marked_vpn if c.primary] == ["100.64.0.7"]


def test_mark_primary_empty():
    assert netinfo.mark_primary([], "1.2.3.4") == []
