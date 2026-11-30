"""Tunnel settings store: tokens, enable flag, active choice and verification."""

import json

import pytest
from lumadesk import tunnel_settings


def test_defaults_are_empty(tmp_path):
    data = tunnel_settings.load(tmp_path)
    assert data["active"] == ""
    assert set(data["providers"]) == {"ngrok", "cloudflared"}
    assert all(entry == {"token": "", "enabled": True}
               for entry in data["providers"].values())


def test_set_token_cleans_and_persists(tmp_path):
    tunnel_settings.set_token(tmp_path, "ngrok", "  ab\x00cd-123456  ")
    assert tunnel_settings.token(tmp_path, "ngrok") == "abcd-123456"
    stored = json.loads((tmp_path / "tunnels.json").read_text(encoding="utf-8"))
    assert stored["providers"]["ngrok"]["token"] == "abcd-123456"


def test_token_is_capped(tmp_path):
    tunnel_settings.set_token(tmp_path, "ngrok", "x" * 500)
    assert len(tunnel_settings.token(tmp_path, "ngrok")) == tunnel_settings.TOKEN_MAX


def test_mask_hides_the_middle():
    assert tunnel_settings.mask("") == "(not set)"
    assert tunnel_settings.mask("short") == "*****"
    assert tunnel_settings.mask("2abcdefghijklmnop") == "2abc...mnop"


def test_enable_and_disable(tmp_path):
    tunnel_settings.set_enabled(tmp_path, "cloudflared", False)
    assert tunnel_settings.load(tmp_path)["providers"]["cloudflared"]["enabled"] is False
    tunnel_settings.set_enabled(tmp_path, "cloudflared", True)
    assert tunnel_settings.load(tmp_path)["providers"]["cloudflared"]["enabled"] is True


def test_active_single_installed_is_used(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed_providers", lambda data_dir=None: ["ngrok"])
    assert tunnel_settings.active_provider(tmp_path) == "ngrok"


def test_active_multiple_installed_requires_a_choice(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed_providers",
                        lambda data_dir=None: ["ngrok", "cloudflared"])
    assert tunnel_settings.active_provider(tmp_path) == ""
    tunnel_settings.set_active(tmp_path, "cloudflared")
    assert tunnel_settings.active_provider(tmp_path) == "cloudflared"


def test_active_ignores_disabled_or_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed_providers",
                        lambda data_dir=None: ["ngrok", "cloudflared"])
    tunnel_settings.set_active(tmp_path, "ngrok")
    tunnel_settings.set_enabled(tmp_path, "ngrok", False)
    # one enabled tunnel left: auto picks it instead of the disabled choice
    assert tunnel_settings.active_provider(tmp_path) == "cloudflared"
    tunnel_settings.set_enabled(tmp_path, "cloudflared", False)
    assert tunnel_settings.active_provider(tmp_path) == ""


def test_set_active_rejects_unknown(tmp_path):
    with pytest.raises(ValueError):
        tunnel_settings.set_active(tmp_path, "hamachi")


def test_verify_reports_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed", lambda name, data_dir=None: False)
    ok, detail = tunnel_settings.verify(tmp_path, "ngrok")
    assert ok is False and "not installed" in detail


def test_verify_ngrok_needs_a_token(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed", lambda name, data_dir=None: True)
    ok, detail = tunnel_settings.verify(tmp_path, "ngrok")
    assert ok is False and "no token" in detail
    tunnel_settings.set_token(tmp_path, "ngrok", "2abcdefghijklmnop")
    ok, detail = tunnel_settings.verify(tmp_path, "ngrok")
    assert ok is True and "2abc...mnop" in detail


def test_verify_cloudflared_needs_no_token(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed", lambda name, data_dir=None: True)
    ok, detail = tunnel_settings.verify(tmp_path, "cloudflared")
    assert ok is True


def test_describe_marks_active(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings, "installed_providers", lambda data_dir=None: ["ngrok"])
    tunnel_settings.set_token(tmp_path, "ngrok", "2abcdefghijklmnop")
    lines = tunnel_settings.describe(tmp_path)
    assert any("ngrok" in line and "*active*" in line for line in lines)
def test_managed_binary_is_used_when_not_on_path(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings.shutil, "which", lambda name: None)
    binary = tmp_path / "bin" / "ngrok.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"MZ")
    assert tunnel_settings.binary_path("ngrok", tmp_path) == str(binary)
    assert tunnel_settings.installed("ngrok", tmp_path) is True
    assert tunnel_settings.installed_providers(tmp_path) == ["ngrok"]


def test_managed_binary_needs_a_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings.shutil, "which", lambda name: None)
    binary = tmp_path / "bin" / "ngrok.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"MZ")
    assert tunnel_settings.binary_path("ngrok") is None
    assert tunnel_settings.installed("ngrok") is False


def test_verify_accepts_managed_binary_with_token(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel_settings.shutil, "which", lambda name: None)
    binary = tmp_path / "bin" / "ngrok.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"MZ")
    tunnel_settings.set_token(tmp_path, "ngrok", "2abcdefghijklmnop")
    ok, detail = tunnel_settings.verify(tmp_path, "ngrok")
    assert ok is True and "token" in detail
