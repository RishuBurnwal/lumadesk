"""Complete-setup helpers: venv, dependencies and tunnel binaries.

Every external command uses a fixed argv and no shell. A failure returns (False, reason)
instead of raising, so the menu can show it and continue.
"""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REQUIRED_MODULES = ("uvicorn", "starlette", "mss", "pynput", "jwt", "psutil", "argon2", "PIL")
WINGET_IDS = {"ngrok": "Ngrok.Ngrok", "cloudflared": "Cloudflare.cloudflared"}
# Official release locations used when winget is unavailable.
NGROK_WIN_URL = "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip"
CLOUDFLARED_WIN_URL = ("https://github.com/cloudflare/cloudflared/releases/latest/download/"
                       "cloudflared-windows-amd64.exe")


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def missing_modules() -> list[str]:
    return [name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None]


def venv_python(root: Path | None = None) -> Path | None:
    root = root or project_root()
    for relative in (Path(".venv/Scripts/python.exe"), Path(".venv/bin/python")):
        candidate = root / relative
        if candidate.exists():
            return candidate
    return None


def ensure_venv(root: Path | None = None, *, runner=subprocess.run) -> tuple[bool, str]:
    root = root or project_root()
    existing = venv_python(root)
    if existing is not None:
        return True, str(existing)
    # Fixed interpreter + module, no shell.
    result = runner(  # nosec B603
        [sys.executable, "-m", "venv", str(root / ".venv")],
        capture_output=True, text=True,
    )
    created = venv_python(root)
    if result.returncode != 0 or created is None:
        return False, (result.stderr or result.stdout or "venv creation failed").strip()
    return True, str(created)


def install_requirements(
    root: Path | None = None, python: Path | None = None, *, runner=subprocess.run
) -> tuple[bool, str]:
    root = root or project_root()
    python = python or venv_python(root)
    if python is None:
        return False, "no project venv (run Complete setup again)"
    req = root / "requirements.txt"
    if not req.exists():
        return False, "requirements.txt is missing"
    # Fixed argv: the venv interpreter and the checked-in requirements file only.
    result = runner(  # nosec B603
        [str(python), "-m", "pip", "install", "-r", str(req)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-3:]
        return False, "pip failed: " + " | ".join(tail)
    return True, "dependencies installed"


def download_tunnel(provider: str, data_dir: Path | str, *, opener=urllib.request.urlopen
                    ) -> tuple[bool, str]:
    """Fetch the official Windows binary into <data dir>/bin when winget cannot install it."""
    from . import tunnel_settings

    if provider not in WINGET_IDS:
        return False, f"unknown tunnel {provider!r}"
    target_dir = tunnel_settings.managed_dir(data_dir)
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if provider == "ngrok":
            with opener(NGROK_WIN_URL, timeout=60) as resp:  # nosec B310 - fixed https URL
                blob = resp.read()
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                member = next(name for name in archive.namelist()
                              if name.lower().endswith("ngrok.exe"))
                binary = target_dir / "ngrok.exe"
                binary.write_bytes(archive.read(member))
        else:
            binary = target_dir / "cloudflared.exe"
            with opener(CLOUDFLARED_WIN_URL, timeout=120) as resp:  # nosec B310 - fixed https
                binary.write_bytes(resp.read())
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        return False, f"download failed: {exc}"
    return True, f"{provider} downloaded to {binary}"


def install_tunnel(provider: str, data_dir: Path | str | None = None, *,
                   runner=subprocess.run) -> tuple[bool, str]:
    """winget on Windows, then a direct download into the data dir; hints elsewhere."""
    from . import tunnel_settings

    if provider not in WINGET_IDS:
        return False, f"unknown tunnel {provider!r}"
    if tunnel_settings.installed(provider, data_dir):
        return True, f"{provider} is already installed"
    if os.name != "nt":
        hint = {
            "ngrok": "brew install ngrok/ngrok/ngrok",
            "cloudflared": "brew install cloudflared",
        }[provider]
        return False, f"install it with: {hint}"
    winget_error = ""
    if shutil.which("winget") is not None:
        # Fixed package id from WINGET_IDS, no shell.
        result = runner(  # nosec B603
            ["winget", "install", "--id", WINGET_IDS[provider], "-e", "--silent",
             "--accept-source-agreements", "--accept-package-agreements"],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            return True, (f"{provider} installed (restart the terminal if it is not on PATH yet)")
        winget_error = (result.stderr or result.stdout or "winget failed").strip()[:200]
    if data_dir is None:
        return False, ("winget is not available; install it from the Microsoft Store"
                       if not winget_error else f"winget failed: {winget_error}")
    ok, detail = download_tunnel(provider, data_dir)
    if ok:
        return True, detail
    return False, f"{detail} (winget: {winget_error})" if winget_error else detail


def configure_ngrok_token(token: str, data_dir: Path | str | None = None, *,
                          runner=subprocess.run) -> tuple[bool, str]:
    from . import tunnel_settings

    exe = tunnel_settings.binary_path("ngrok", data_dir)
    if exe is None:
        return False, "ngrok is not installed"
    if not token:
        return False, "no token was given"
    # Fixed executable + literal argv; the token is passed as one argument.
    result = runner(  # nosec B603
        [exe, "config", "add-authtoken", token], capture_output=True, text=True,
    )
    if result.returncode != 0:
        return False, (result.stderr or result.stdout or "ngrok rejected the token").strip()[:400]
    return True, "ngrok token saved"


def _venv_missing_modules(python: Path) -> list[str]:
    """Ask the venv interpreter (not the bootstrap one) which modules it can import."""
    code = ("import importlib.util as u;"
            f"print(','.join(n for n in {REQUIRED_MODULES!r} if u.find_spec(n) is None))")
    try:
        # Fixed interpreter + literal code, no shell.
        result = subprocess.run(  # nosec B603
            [str(python), "-c", code], capture_output=True, text=True,
        )
    except OSError:
        return ["venv interpreter failed"]
    if result.returncode != 0:
        return ["venv interpreter failed"]
    return [name for name in result.stdout.strip().split(",") if name]


def verify_setup(data_dir: Path | str) -> list[tuple[str, bool, str]]:
    """(item, ok, detail) rows the menu can print after setup or before start."""
    from . import tunnel_settings

    rows: list[tuple[str, bool, str]] = []
    python = venv_python()
    missing = _venv_missing_modules(python) if python else missing_modules()
    rows.append(("python dependencies", not missing,
                 "all present" if not missing else "missing: " + ", ".join(missing)))
    rows.append(("project venv", python is not None, str(python or "not created")))
    active = tunnel_settings.active_provider(data_dir)
    active_ok, active_detail = tunnel_settings.verify(data_dir, active) if active else (False, "")
    rows.append(("tunnel", bool(active) and active_ok,
                 active_detail if active else
                 "none installed/selected (start will still work locally)"))
    for name in tunnel_settings.PROVIDERS:
        ok, detail = tunnel_settings.verify(data_dir, name)
        rows.append((f"tunnel: {name}", ok, detail))
    return rows