"""Menu / config parsing tests for the main entry point (no CLI flags)."""

import asyncio
from pathlib import Path

import main
import pytest


@pytest.mark.parametrize("text,expected", [("8765", 8765), (" 0 ", 0), ("65535", 65535)])
def test_parse_port_ok(text, expected):
    assert main.parse_port(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "-1", "65536", "87 65"])
def test_parse_port_rejects(text):
    with pytest.raises(ValueError):
        main.parse_port(text)


def test_parse_host_and_data_dir():
    assert main.parse_host(" 0.0.0.0 ") == "0.0.0.0"
    assert main.parse_host("127.0.0.1") == "127.0.0.1"
    with pytest.raises(ValueError):
        main.parse_host("  ")
    with pytest.raises(ValueError):
        main.parse_host("a b")
    assert main.parse_data_dir("  ") is None
    assert main.parse_data_dir('"C:\\tmp\\x"') == "C:\\tmp\\x"


def test_render_menu_is_a_tree_of_main_options():
    text = main.render_menu(main.RunConfig(port=9000))
    for number in range(7):
        assert f"  {number})" in text
    for label in ("Start remote support server", "Complete setup", "Fetch and update",
                  "Tunnel settings", "Network and data settings", "Show version"):
        assert label in text


def test_render_network_menu_lists_settings():
    text = main.render_network_menu(main.RunConfig(port=9000, host="127.0.0.1"))
    assert "(9000)" in text and "(127.0.0.1)" in text
    assert "Set data directory" in text
    assert "  0) Back" in text


def test_render_tunnel_menu_and_provider_menu(tmp_path):
    text = main.render_tunnel_menu(tmp_path)
    assert "ngrok" in text and "cloudflared" in text
    assert "Select default tunnel" in text
    provider = main.render_provider_menu(tmp_path, "ngrok")
    for label in ("Set or update token", "Install now", "Turn on/off", "Verify"):
        assert label in provider


def test_network_submenu_applies_settings_then_exits(monkeypatch, capsys, tmp_path):
    answers = iter(["5", "1", "9000", "2", "127.0.0.1", "3", str(tmp_path), "0", "6", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert main.menu() == 0
    out = capsys.readouterr().out
    assert "(9000)" in out
    assert "(127.0.0.1)" in out
    assert "version      :" in out
    assert "bye" in out


def test_start_option_resolves_tunnel_then_calls_run(monkeypatch):
    calls = []

    async def fake_run(config):
        calls.append(config)
        return 0

    def fake_asyncio_run(coro):
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    answers = iter(["1", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(main, "run", fake_run)
    monkeypatch.setattr(main.asyncio, "run", fake_asyncio_run)
    monkeypatch.setattr(main, "resolve_start_tunnel", lambda data_dir: "none")
    assert main.menu() == 0
    assert [cfg.tunnel for cfg in calls] == ["none"]


def test_menu_eof_exits_cleanly(monkeypatch):
    def boom(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", boom)
    assert main.menu() == 0


def test_project_venv_is_found():
    venv = main._project_venv_python()
    assert venv is not None and venv.exists()
    assert main._missing_modules() == []  # running under the venv already


def test_update_menu_reports_cancel(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(main.updater, "check_and_update",
                        lambda root, url, confirm: (False, "update cancelled"))
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    main.update_menu(main.RunConfig(data_dir=str(tmp_path)))
    out = capsys.readouterr().out
    assert "update cancelled" in out


def test_complete_setup_skips_tunnel(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(main.setup, "ensure_venv", lambda root: (True, "venv"))
    monkeypatch.setattr(main.setup, "install_requirements", lambda root: (True, "packages"))
    monkeypatch.setattr(main.setup, "verify_setup", lambda data_dir: [("tunnel", True, "ok")])
    monkeypatch.setattr("builtins.input", lambda prompt="": "1")
    assert main.complete_setup(Path(tmp_path)) is True
    out = capsys.readouterr().out
    assert "Complete setup" in out and "[ok] tunnel: ok" in out