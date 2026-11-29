"""Complete-setup helpers: venv, pip, winget and verification rows."""

import os

from lumadesk import setup


class Result:
    def __init__(self, code=0, out="", err=""):
        self.returncode = code
        self.stdout = out
        self.stderr = err


def test_missing_modules_reports_known_ones():
    missing = setup.missing_modules()
    assert missing == []  # the test suite runs under the venv


def test_ensure_venv_returns_existing(tmp_path, monkeypatch):
    fake = tmp_path / ".venv" / "Scripts" / "python.exe"
    fake.parent.mkdir(parents=True)
    fake.write_text("")
    assert setup.ensure_venv(tmp_path) == (True, str(fake))


def test_install_requirements_without_venv(tmp_path):
    ok, detail = setup.install_requirements(tmp_path)
    assert ok is False and "venv" in detail


def test_install_requirements_runs_pip(tmp_path):
    python = tmp_path / "py"
    (tmp_path / "requirements.txt").write_text("x")
    calls = []

    def runner(argv, **kwargs):
        calls.append(argv)
        return Result(0)

    ok, detail = setup.install_requirements(tmp_path, python, runner=runner)
    assert ok is True and detail == "dependencies installed"
    assert calls[0][0] == str(python) and calls[0][1:4] == ["-m", "pip", "install"]


def test_install_requirements_reports_pip_failure(tmp_path):
    python = tmp_path / "py"
    (tmp_path / "requirements.txt").write_text("x")
    ok, detail = setup.install_requirements(
        tmp_path, python, runner=lambda argv, **k: Result(1, err="boom")
    )
    assert ok is False and "pip failed" in detail


def test_install_tunnel_skips_when_present(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda name: "C:/ngrok.exe" if name == "ngrok"
                        else None)
    assert setup.install_tunnel("ngrok") == (True, "ngrok is already installed")


def test_install_tunnel_uses_fixed_winget_id(monkeypatch):
    monkeypatch.setattr(setup.os, "name", "nt")
    monkeypatch.setattr(setup.shutil, "which", lambda name: "winget" if name == "winget" else None)
    calls = []

    def runner(argv, **kwargs):
        calls.append(argv)
        return Result(0)

    ok, detail = setup.install_tunnel("cloudflared", runner=runner)
    assert ok is True and "installed" in detail
    assert calls[0][:5] == ["winget", "install", "--id", "Cloudflare.cloudflared", "-e"]


def test_install_tunnel_without_winget(monkeypatch):
    monkeypatch.setattr(setup.os, "name", "nt")
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    ok, detail = setup.install_tunnel("ngrok")
    assert ok is False and "winget" in detail


def test_install_tunnel_non_windows_prints_hint(monkeypatch):
    monkeypatch.setattr(setup.os, "name", "posix")
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    ok, detail = setup.install_tunnel("ngrok")
    assert ok is False and "brew" in detail


def test_install_tunnel_unknown():
    ok, detail = setup.install_tunnel("hamachi")
    assert ok is False and "unknown" in detail


def test_configure_ngrok_token(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda name: "C:/ngrok.exe")
    calls = []

    def runner(argv, **kwargs):
        calls.append(argv)
        return Result(0)

    ok, detail = setup.configure_ngrok_token("secret-token", runner=runner)
    assert ok is True
    assert calls[0] == ["C:/ngrok.exe", "config", "add-authtoken", "secret-token"]


def test_configure_ngrok_token_rejected(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda name: "C:/ngrok.exe")
    ok, detail = setup.configure_ngrok_token(
        "bad", runner=lambda argv, **k: Result(1, err="invalid token")
    )
    assert ok is False and "invalid token" in detail


def test_venv_missing_modules_queries_that_interpreter():
    import sys
    from pathlib import Path

    assert setup._venv_missing_modules(Path(sys.executable)) == []


def test_venv_missing_modules_reports_broken_interpreter(tmp_path):
    assert setup._venv_missing_modules(tmp_path / "missing-python") == [
        "venv interpreter failed"]


def test_verify_setup_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "missing_modules", lambda: [])
    monkeypatch.setattr(setup, "_venv_missing_modules", lambda python: [])
    monkeypatch.setattr(setup, "venv_python", lambda root=None: tmp_path / "py")
    rows = setup.verify_setup(tmp_path)
    items = [row[0] for row in rows]
    assert "python dependencies" in items and "project venv" in items
    assert "tunnel: ngrok" in items and "tunnel: cloudflared" in items
    assert os.path.sep in str(rows[1][2]) or rows[1][1] is True