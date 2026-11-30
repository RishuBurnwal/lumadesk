"""Tests for tunnel detection (T08), with mocked HTTP and processes."""

import io

from lumadesk import tunnels

URL_HTML = "https://abc123.ngrok-free.app"


def _tunnel(addr: str, proto: str = "https", url: str = URL_HTML) -> dict:
    return {"proto": proto, "public_url": url, "config": {"addr": addr}}


def test_ngrok_port_match_on_4040():
    calls = []

    def fetch(url):
        calls.append(url)
        return {"tunnels": [_tunnel("http://localhost:8765")]}

    assert tunnels.ngrok_url(8765, fetch=fetch) == URL_HTML
    assert calls == ["http://127.0.0.1:4040/api/tunnels"]


def test_ngrok_found_on_4041():
    def fetch(url):
        if ":4040" in url:
            raise OSError("refused")
        if ":4041" in url:
            return {"tunnels": [_tunnel("http://localhost:8765")]}
        raise OSError("refused")

    assert tunnels.ngrok_url(8765, fetch=fetch) == URL_HTML


def test_ngrok_no_tunnel_for_our_port():
    def fetch(url):
        return {"tunnels": [_tunnel("http://localhost:9999")]}

    assert tunnels.ngrok_url(8765, fetch=fetch) is None


def test_ngrok_not_running():
    def fetch(url):
        raise OSError("refused")

    assert tunnels.ngrok_url(8765, fetch=fetch) is None


def test_ngrok_prefers_https():
    def fetch(url):
        return {
            "tunnels": [
                _tunnel("http://localhost:8765", proto="http", url="http://abc.ngrok.io"),
                _tunnel("http://localhost:8765", proto="https", url=URL_HTML),
            ]
        }

    assert tunnels.ngrok_url(8765, fetch=fetch) == URL_HTML


def test_cloudflared_log_parsing():
    sample = (
        "2026-11-29T05:00:00Z INF +----+\n"
        "2026-11-29T05:00:00Z INF |  https://random-words-here.trycloudflare.com  |\n"
    )
    assert (
        tunnels.cloudflared_url_from_text(sample)
        == "https://random-words-here.trycloudflare.com"
    )
    assert tunnels.cloudflared_url_from_text("no url here") is None


class FakeProc:
    def __init__(self):
        self.terminated = False
        self.killed = False
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0

    @property
    def stdout(self):
        return io.StringIO("")


def test_start_ngrok_polls_until_url(monkeypatch):
    proc = FakeProc()
    monkeypatch.setattr(tunnels.shutil, "which", lambda name: "ngrok.exe")
    monkeypatch.setattr(tunnels.subprocess, "Popen", lambda *a, **k: proc)

    state = {"n": 0}

    def fetch(url):
        state["n"] += 1
        if state["n"] < 3:
            raise OSError("not yet")
        return {"tunnels": [_tunnel("http://localhost:8765")]}

    result = tunnels.start_ngrok(8765, fetch=fetch, sleep=lambda s: None)
    assert result is not None and result.url == URL_HTML
    assert result.proc is proc


def test_start_ngrok_gives_up_and_stops(monkeypatch):
    proc = FakeProc()
    monkeypatch.setattr(tunnels.shutil, "which", lambda name: "ngrok.exe")
    monkeypatch.setattr(tunnels.subprocess, "Popen", lambda *a, **k: proc)

    def fetch(url):
        raise OSError("refused")

    assert tunnels.start_ngrok(8765, fetch=fetch, sleep=lambda s: None, timeout=0.01) is None
    assert proc.terminated or proc.killed


def test_start_ngrok_missing_binary(monkeypatch):
    monkeypatch.setattr(tunnels.shutil, "which", lambda name: None)
    assert tunnels.start_ngrok(8765) is None


def test_start_ngrok_uses_explicit_exe(monkeypatch):
    calls = []
    proc = FakeProc()
    monkeypatch.setattr(tunnels.subprocess, "Popen",
                        lambda argv, **kw: calls.append(argv) or proc)
    url = tunnels.start_ngrok(8765, exe="C:/bin/ngrok.exe",
                              fetch=lambda u: {"tunnels": [_tunnel("http://localhost:8765")]},
                              sleep=lambda s: None)
    assert url is not None and calls[0][0] == "C:/bin/ngrok.exe"


def test_detect_prefers_the_managed_binary(tmp_path, monkeypatch):
    from lumadesk import tunnel_settings

    binary = tmp_path / "bin" / "ngrok.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"MZ")
    monkeypatch.setattr(tunnel_settings.shutil, "which", lambda name: None)
    monkeypatch.setattr(tunnels, "ngrok_url", lambda port: None)
    started = {}

    def fake_start(port, exe=None, **kwargs):
        started["exe"] = exe
        return None

    monkeypatch.setattr(tunnels, "start_ngrok", fake_start)
    assert tunnels.detect(8765, "ngrok", tmp_path) is None
    assert started["exe"] == str(binary)
