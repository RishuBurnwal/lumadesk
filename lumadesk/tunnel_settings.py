"""Per-tunnel settings kept in the data dir (tokens, enable flag, active choice).

`tunnels.json` lives beside `secret.key` and is written `0600` where the platform supports it.
Tokens are never logged and never returned to a browser.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

PROVIDERS = ("ngrok", "cloudflared")
BINARY_NAMES = {"ngrok": ("ngrok.exe", "ngrok"),
                "cloudflared": ("cloudflared.exe", "cloudflared")}
TOKEN_MAX = 200
_TOKEN_BAD = re.compile(r"[\x00-\x1f\x7f]")


def settings_path(data_dir: Path | str) -> Path:
    return Path(data_dir) / "tunnels.json"


def _defaults() -> dict[str, Any]:
    return {
        "active": "",
        "providers": {name: {"token": "", "enabled": True} for name in PROVIDERS},
    }


def load(data_dir: Path | str) -> dict[str, Any]:
    path = settings_path(data_dir)
    data = _defaults()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return data
    if not isinstance(raw, dict):
        return data
    active = raw.get("active")
    if active in PROVIDERS:
        data["active"] = active
    stored = raw.get("providers")
    if isinstance(stored, dict):
        for name in PROVIDERS:
            entry = stored.get(name)
            if not isinstance(entry, dict):
                continue
            token = entry.get("token")
            if isinstance(token, str):
                data["providers"][name]["token"] = clean_token(token)
            data["providers"][name]["enabled"] = bool(entry.get("enabled", True))
    return data


def save(data_dir: Path | str, data: dict[str, Any]) -> None:
    path = settings_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # Windows: ACLs instead of POSIX bits


def clean_token(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    token = _TOKEN_BAD.sub("", value).strip()
    return token[:TOKEN_MAX]


def set_token(data_dir: Path | str, provider: str, token: str) -> dict[str, Any]:
    if provider not in PROVIDERS:
        raise ValueError(f"unknown tunnel {provider!r}")
    data = load(data_dir)
    data["providers"][provider]["token"] = clean_token(token)
    save(data_dir, data)
    return data


def set_enabled(data_dir: Path | str, provider: str, enabled: bool) -> dict[str, Any]:
    if provider not in PROVIDERS:
        raise ValueError(f"unknown tunnel {provider!r}")
    data = load(data_dir)
    data["providers"][provider]["enabled"] = bool(enabled)
    save(data_dir, data)
    return data


def set_active(data_dir: Path | str, provider: str) -> dict[str, Any]:
    if provider not in ("", *PROVIDERS):
        raise ValueError(f"unknown tunnel {provider!r}")
    data = load(data_dir)
    data["active"] = provider
    save(data_dir, data)
    return data


def managed_dir(data_dir: Path | str) -> Path:
    """Where Lumadesk keeps a tunnel binary it downloaded itself."""
    return Path(data_dir) / "bin"


def managed_binary(provider: str, data_dir: Path | str) -> Path | None:
    for name in BINARY_NAMES.get(provider, ()):
        candidate = managed_dir(data_dir) / name
        if candidate.exists():
            return candidate
    return None


def binary_path(provider: str, data_dir: Path | str | None = None) -> str | None:
    """PATH first, then a binary Lumadesk downloaded into the data dir."""
    found = shutil.which(provider)
    if found:
        return found
    if data_dir is not None:
        managed = managed_binary(provider, data_dir)
        if managed is not None:
            return str(managed)
    return None


def installed(provider: str, data_dir: Path | str | None = None) -> bool:
    return binary_path(provider, data_dir) is not None


def installed_providers(data_dir: Path | str | None = None) -> list[str]:
    return [name for name in PROVIDERS if installed(name, data_dir)]


def enabled_installed(data_dir: Path | str) -> list[str]:
    data = load(data_dir)
    return [name for name in installed_providers(data_dir)
            if data["providers"][name]["enabled"]]


def active_provider(data_dir: Path | str) -> str:
    """Explicit choice if it is installed+enabled, else the only installed one, else ""."""
    data = load(data_dir)
    active = data["active"]
    candidates = enabled_installed(data_dir)
    if active in candidates:
        return active
    if len(candidates) == 1:
        return candidates[0]
    return ""


def token(data_dir: Path | str, provider: str) -> str:
    return load(data_dir)["providers"].get(provider, {}).get("token", "")


def mask(value: str) -> str:
    if not value:
        return "(not set)"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def verify(data_dir: Path | str, provider: str) -> tuple[bool, str]:
    """Check the binary exists and, for ngrok, that a token is available."""
    if provider not in PROVIDERS:
        return False, f"unknown tunnel {provider!r}"
    if not installed(provider, data_dir):
        return False, f"{provider} is not installed"
    if provider == "ngrok" and not token(data_dir, provider):
        return False, "ngrok is installed but no token is saved"
    label = token(data_dir, provider)
    return True, f"{provider} is installed" + (f" (token {mask(label)})" if label else "")


def describe(data_dir: Path | str) -> list[str]:
    data = load(data_dir)
    lines = []
    for name in PROVIDERS:
        entry = data["providers"][name]
        state = "installed" if installed(name, data_dir) else "missing"
        enabled = "on" if entry["enabled"] else "off"
        token_state = mask(entry["token"])
        marker = " *active*" if active_provider(data_dir) == name else ""
        lines.append(f"{name:<11} {state:<9} enabled:{enabled:<3} token:{token_state}{marker}")
    return lines