"""Menu / config parsing tests for the main entry point (no CLI flags)."""

import asyncio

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


def test_render_menu_lists_numbered_options():
    text = main.render_menu(main.RunConfig(port=9000, tunnel="ngrok"))
    for number in range(7):
        assert f"  {number})" in text
    assert "(9000)" in text
    assert "(ngrok)" in text
    assert "Start remote support server" in text


def test_menu_applies_settings_then_exits(monkeypatch, capsys, tmp_path):
    answers = iter(["2", "9000", "3", "127.0.0.1", "4", "2", "5", str(tmp_path), "6", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert main.menu() == 0
    out = capsys.readouterr().out
    assert "(9000)" in out
    assert "(127.0.0.1)" in out
    assert "(ngrok)" in out
    assert "version      :" in out
    assert "bye" in out


def test_menu_start_option_calls_run(monkeypatch):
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

    answers = iter(["2", "9100", "1", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(main, "run", fake_run)
    monkeypatch.setattr(main.asyncio, "run", fake_asyncio_run)
    assert main.menu() == 0
    assert [cfg.port for cfg in calls] == [9100]


def test_menu_eof_exits_cleanly(monkeypatch):
    def boom(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", boom)
    assert main.menu() == 0


def test_project_venv_is_found():
    venv = main._project_venv_python()
    assert venv is not None and venv.exists()
    assert main._missing_modules() == []  # running under the venv already
