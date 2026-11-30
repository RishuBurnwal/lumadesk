"""Tunnel discovery and optional child start (D20)."""

from __future__ import annotations

import json
import re
import shutil

# Launches the fixed ngrok/cloudflared binaries by path.
import subprocess  # nosec B404
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

NGROK_API_PORTS = range(4040, 4046)
CF_URL_RE = re.compile(r"https://[a-z0-9][a-z0-9-]*\.trycloudflare\.com")


def _http_json(url: str, timeout: float = 1.0) -> dict:
    # Fixed localhost url.
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310
        return json.load(resp)


def ngrok_url(port: int, fetch: Callable[[str], dict] = _http_json) -> str | None:
    """Find the public https/http URL of the ngrok tunnel that points at *port*."""
    for api_port in NGROK_API_PORTS:
        try:
            data = fetch(f"http://127.0.0.1:{api_port}/api/tunnels")
        except (OSError, urllib.error.URLError, ValueError):
            continue
        matches = [
            t for t in data.get("tunnels", [])
            if str(t.get("config", {}).get("addr", "")).rstrip("/").endswith(f":{port}")
        ]
        if not matches:
            continue
        https = [t for t in matches if t.get("proto") == "https"]
        chosen = (https or matches)[0]
        url = chosen.get("public_url")
        if url:
            return url
    return None


def cloudflared_url_from_text(text: str) -> str | None:
    """Extract the quick-tunnel hostname from cloudflared log output (D20: log parsing)."""
    match = CF_URL_RE.search(text)
    return match.group(0) if match else None


@dataclass
class Tunnel:
    provider: str
    url: str
    proc: subprocess.Popen | None = None

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def start_ngrok(
    port: int,
    *,
    exe: str | None = None,
    timeout: float = 15.0,
    sleep: Callable[[float], None] = time.sleep,
    fetch: Callable[[str], dict] = _http_json,
) -> Tunnel | None:
    """Start `ngrok http <port>` as a child and poll its API for the URL."""
    exe = exe or shutil.which("ngrok")
    if exe is None:
        return None
    # Fixed argv, no shell, port is an int.
    proc = subprocess.Popen(  # nosec B603
        [exe, "http", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        url = ngrok_url(port, fetch=fetch)
        if url:
            return Tunnel("ngrok", url, proc)
        if proc.poll() is not None:
            return None
        sleep(0.5)
    Tunnel("ngrok", "", proc).stop()
    return None


def start_cloudflared(
    port: int,
    *,
    exe: str | None = None,
    timeout: float = 15.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Tunnel | None:
    """Start `cloudflared tunnel --url http://localhost:<port>` and parse its log for the URL."""
    exe = exe or shutil.which("cloudflared")
    if exe is None:
        return None
    # Fixed argv, no shell, port is an int.
    proc = subprocess.Popen(  # nosec B603
        [exe, "tunnel", "--url", f"http://localhost:{port}", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        line = proc.stdout.readline() if proc.stdout else ""
        if not line:
            if proc.poll() is not None:
                return None
            sleep(0.2)
            continue
        url = cloudflared_url_from_text(line)
        if url:
            return Tunnel("cloudflared", url, proc)
    Tunnel("cloudflared", "", proc).stop()
    return None


def detect(port: int, provider: str, data_dir=None, *, timeout: float = 15.0) -> Tunnel | None:
    from . import tunnel_settings

    exe = tunnel_settings.binary_path(provider, data_dir)
    if provider == "ngrok":
        url = ngrok_url(port)
        if url:
            return Tunnel("ngrok", url)
        return start_ngrok(port, exe=exe, timeout=timeout)
    if provider == "cloudflared":
        return start_cloudflared(port, exe=exe, timeout=timeout)
    return None
