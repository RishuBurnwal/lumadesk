"""Terminal (T21): shell whitelist, PTY round-trip, process-tree kill, permission gating."""

import os
import time

import psutil
import pytest
from lumadesk import auth, server, terminal
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient

ADMIN = 19102
ADMIN_BASE = f"http://127.0.0.1:{ADMIN}"
WS_ORIGIN = "http://testserver"


def test_whitelist_only():
    name = terminal.default_shell()
    assert name in terminal.available_shells()
    with pytest.raises(ValueError):
        terminal.argv_for("rm -rf /")
    with pytest.raises(ValueError):
        terminal.argv_for("nope-shell")


def test_admin_argv_uses_sudo_then_pkexec(monkeypatch):
    monkeypatch.setattr(terminal, "IS_WINDOWS", False)
    monkeypatch.setattr(terminal, "_is_elevated", lambda: False)
    monkeypatch.setattr(terminal, "available_shells", lambda: ["bash"])
    monkeypatch.setattr(terminal.shutil, "which",
                        lambda name: "/usr/bin/sudo" if name == "sudo" else None)
    assert terminal.argv_for("bash", admin=True) == ["sudo", "--", "/bin/bash", "-i"]
    monkeypatch.setattr(terminal.shutil, "which",
                        lambda name: "/usr/bin/pkexec" if name == "pkexec" else None)
    assert terminal.argv_for("bash", admin=True) == ["pkexec", "/bin/bash", "-i"]


def test_admin_argv_reuses_an_already_elevated_server(monkeypatch):
    monkeypatch.setattr(terminal, "_is_elevated", lambda: True)
    monkeypatch.setattr(terminal, "available_shells", lambda: ["bash"])
    assert terminal.argv_for("bash", admin=True) == ["/bin/bash", "-i"]
    assert terminal.argv_for("bash") == ["/bin/bash", "-i"]


def test_admin_argv_accepts_windows_sudo(monkeypatch):
    monkeypatch.setattr(terminal, "IS_WINDOWS", True)
    monkeypatch.setattr(terminal, "_is_elevated", lambda: False)
    monkeypatch.setattr(terminal, "_windows_sudo_usable", lambda sudo: True)
    monkeypatch.setattr(terminal, "available_shells", lambda: ["cmd"])
    monkeypatch.setattr(terminal.shutil, "which",
                        lambda name: r"C:\Windows\System32\sudo.exe"
                        if name in ("sudo.exe", "sudo") else None)
    assert terminal.argv_for("cmd", admin=True) == [r"C:\Windows\System32\sudo.exe",
                                                    "cmd.exe"]


def test_disabled_windows_sudo_blocks_admin_shell(monkeypatch):
    monkeypatch.setattr(terminal, "IS_WINDOWS", True)
    monkeypatch.setattr(terminal, "_is_elevated", lambda: False)
    monkeypatch.setattr(terminal, "_windows_sudo_usable", lambda sudo: False)
    monkeypatch.setattr(terminal, "available_shells", lambda: ["cmd"])
    monkeypatch.setattr(terminal.shutil, "which",
                        lambda name: r"C:\Windows\System32\sudo.exe"
                        if name in ("sudo.exe", "sudo") else None)
    with pytest.raises(ValueError, match="administrator shell"):
        terminal.argv_for("cmd", admin=True)


def test_admin_argv_reports_a_missing_elevation_helper(monkeypatch):
    monkeypatch.setattr(terminal, "IS_WINDOWS", False)
    monkeypatch.setattr(terminal, "_is_elevated", lambda: False)
    monkeypatch.setattr(terminal, "available_shells", lambda: ["bash"])
    monkeypatch.setattr(terminal.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="administrator shell"):
        terminal.argv_for("bash", admin=True)


def test_available_shells_non_empty_on_supported_platforms():
    shells = terminal.available_shells()
    assert shells, "expected at least one shell on this platform"
    assert set(shells) <= set(terminal.SHELLS)


def _pty_name():
    return "powershell" if os.name == "nt" else "bash"


def test_pty_round_trip():
    if _pty_name() not in terminal.available_shells():
        pytest.skip("shell not available")
    out = bytearray()
    session = terminal.TerminalSession(_pty_name(), on_output=out.extend)
    session.start()
    try:
        if os.name == "nt":
            session.write(b"Write-Output lumadesk-ok\r\n")
        else:
            session.write(b"echo lumadesk-ok\n")
        deadline = time.time() + 15
        while time.time() < deadline and b"lumadesk-ok" not in out:
            time.sleep(0.1)
        assert b"lumadesk-ok" in out
    finally:
        session.close()


@pytest.mark.skipif(os.name != "nt", reason="child-process proof uses cmd.exe")
def test_close_kills_the_process_tree():
    session = terminal.TerminalSession("powershell", on_output=lambda data: None)
    session.start()
    try:
        # ping keeps running without console input (timeout exits at once when redirected).
        session.write(b"Start-Process cmd.exe -ArgumentList '/c','ping -n 60 127.0.0.1 >nul'\r\n")
        deadline = time.time() + 15
        while time.time() < deadline and not session._children():
            time.sleep(0.25)
        killed = session.close()
    finally:
        session.close()
    assert killed, "expected the started child to be tracked"
    time.sleep(0.5)
    alive = []
    for pid in killed:
        try:
            proc = psutil.Process(pid)
            if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                alive.append(pid)
        except psutil.NoSuchProcess:
            continue
    assert not alive, f"processes survived close(): {alive}"


# --- server gating ---------------------------------------------------------
class FakeEngine:
    def latest(self):
        return None

    def set_viewers(self, count):
        pass


class FakeTerminal:
    instances = []

    def __init__(self, name, on_output, on_exit=None, size=None, admin=False):
        self.name = name
        self.admin = admin
        self.on_output = on_output
        self.on_exit = on_exit
        self.inputs = []
        self.resized = []
        self.closed = False
        FakeTerminal.instances.append(self)

    def start(self):
        pass

    def write_b64(self, text):
        import base64

        self.inputs.append(base64.b64decode(text))

    def resize(self, rows, cols):
        self.resized.append((rows, cols))

    def close(self):
        self.closed = True


def _viewer_cookie(ctx):
    token, _ = ctx.sessions.create("alice", approved=True, controller=True)
    return f"rl_session={token}"


@pytest.fixture()
def apps(tmp_path):
    db = open_db(tmp_path / "data")
    auth.create_user(db, "alice", "terminal-pass-123", can_control=True, can_shell=True)
    ctx = server.AppContext(
        db=db,
        sessions=SessionManager(db, load_or_create_secret(tmp_path / "data")),
        throttle=auth.LoginThrottle(),
        public_port=8765,
        admin_port=ADMIN,
        hub=server.SessionHub(),
        engine=FakeEngine(),
    )
    public = TestClient(server.create_public_app(ctx), base_url="http://testserver")
    admin = TestClient(server.create_admin_app(ctx), base_url=ADMIN_BASE)
    yield ctx, public, admin
    db.close()


def _drain_until(ws, want, tries=40):
    import json

    for _ in range(tries):
        message = ws.receive()
        if "text" not in message:
            continue
        data = json.loads(message["text"])
        if data.get("type") == want:
            return data
    raise AssertionError(f"no {want}")


def test_shell_denied_when_setting_is_off(apps):
    ctx, public, _ = apps
    assert not int(ctx.db.get_setting("shell_enabled"))
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"powershell"}')
        error = _drain_until(ws, "shell_error")
        assert error["reason"] == "terminal_not_allowed"


def test_shell_denied_for_a_user_without_can_shell(apps):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    token, _ = ctx.sessions.create("bob", approved=True, controller=True)
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": f"rl_session={token}"}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"powershell"}')
        assert _drain_until(ws, "shell_error")["reason"] == "terminal_not_allowed"


def test_shell_allowed_streams_and_closes(apps, monkeypatch):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    monkeypatch.setattr(server.terminal, "TerminalSession", FakeTerminal)
    FakeTerminal.instances.clear()
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"bash"}')
        started = _drain_until(ws, "shell_started")
        assert started["shell"] == "bash"
        fake = FakeTerminal.instances[-1]
        assert not fake.closed

        ws.send_text('{"type":"shell_input","data":"bHMK"}')  # "ls\n"
        time.sleep(0.1)
        assert fake.inputs == [b"ls\n"]

        ws.send_text('{"type":"shell_resize","rows":40,"cols":120}')
        time.sleep(0.1)
        assert fake.resized == [(40, 120)]

        ws.send_text('{"type":"shell_close"}')
        time.sleep(0.1)
        assert fake.closed


def test_shell_input_rejected_when_not_open(apps):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_input","data":"bHMK"}')
        # nothing crashes and the socket stays usable
        ws.send_text('{"type":"ping"}')
        assert _drain_until(ws, "pong")["type"] == "pong"


def test_unknown_shell_name_is_rejected(apps, monkeypatch):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"rm -rf /"}')
        error = _drain_until(ws, "shell_error")
        assert "not allowed" in error["reason"]


def test_admin_flag_must_be_boolean(apps):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"bash","admin":"yes"}')
        error = _drain_until(ws, "shell_error")
        assert "boolean" in error["reason"]


def test_admin_shell_request_is_forwarded(apps, monkeypatch):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    monkeypatch.setattr(server.terminal, "TerminalSession", FakeTerminal)
    FakeTerminal.instances.clear()
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"bash","admin":true}')
        started = _drain_until(ws, "shell_started")
        assert started["admin"] is True
        assert FakeTerminal.instances[-1].admin is True


def test_websocket_disconnect_closes_the_shell(apps, monkeypatch):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    monkeypatch.setattr(server.terminal, "TerminalSession", FakeTerminal)
    FakeTerminal.instances.clear()
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _viewer_cookie(ctx)}) as ws:
        ws.receive_json()
        ws.send_text('{"type":"shell_open","shell":"bash"}')
        _drain_until(ws, "shell_started")
        fake = FakeTerminal.instances[-1]
    time.sleep(0.2)
    assert fake.closed


def test_session_endpoint_reports_shell_permissions(apps):
    ctx, public, _ = apps
    ctx.db.set_setting("shell_enabled", 1)
    data = public.get("/api/session", headers={"cookie": _viewer_cookie(ctx)}).json()
    assert data["can_shell"] is True
    assert data["shell_enabled"] is True
    assert isinstance(data["shells"], list)


def test_vendor_xterm_is_served(apps):
    _, public, _ = apps
    page = public.get("/vendor/xterm.js")
    assert page.status_code == 200
    css = public.get("/vendor/xterm.css")
    assert css.status_code == 200 and "text/css" in css.headers["content-type"]


def test_terminal_panel_is_in_the_viewer_page(apps):
    ctx, public, _ = apps
    html = public.get("/", headers={"cookie": _viewer_cookie(ctx)}).text
    assert 'id="terminal-panel"' in html and "/vendor/xterm.js" in html