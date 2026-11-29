"""End-to-end idle-timeout tests (T14): warning, forced close, ping semantics, live setting."""

import contextlib
import time

import pytest
from lumadesk import auth, server
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

WS_HEADERS = {"origin": "http://testserver"}


def _next_of(ws, kind: str, limit: int = 10):
    """Skip unrelated notices (hello/no_capture) until the wanted message arrives."""
    for _ in range(limit):
        message = ws.receive_json()
        if message["type"] == kind:
            return message
    raise AssertionError(f"never saw {kind}")


@pytest.fixture()
def ctx(tmp_path):
    db = open_db(tmp_path / "data")
    context = server.AppContext(
        db=db,
        sessions=SessionManager(db, load_or_create_secret(tmp_path / "data")),
        throttle=auth.LoginThrottle(),
        public_port=8765,
        admin_port=8766,
    )
    yield context
    db.close()


@pytest.fixture()
def make_client(ctx):
    """Started TestClient (entered) so the app lifespan and sweeper really run."""
    stack = contextlib.ExitStack()

    def make():
        return stack.enter_context(
            TestClient(server.create_public_app(ctx), base_url="http://localhost:8765")
        )

    yield make
    stack.close()


def _backdate(db, jti, seconds):
    db.execute(
        "UPDATE sessions SET last_activity = last_activity - ? WHERE jti = ?", (seconds, jti)
    )


def _last_activity(db, jti):
    return db.query("SELECT last_activity FROM sessions WHERE jti = ?", (jti,))[0][0]


def test_warning_arrives_before_expiry(ctx, make_client):
    ctx.db.set_setting("session_timeout_min", 1)
    token, session = ctx.sessions.create("alice", approved=True)
    _backdate(ctx.db, session.jti, 52)  # ~8 s left

    client = make_client()
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        assert ws.receive_json()["type"] == "hello"
        msg = _next_of(ws, "expiring")
        assert 0 <= msg["seconds"] <= 9


def test_forced_close_after_expiry(ctx, make_client):
    ctx.db.set_setting("session_timeout_min", 1)
    token, session = ctx.sessions.create("alice", approved=True)
    _backdate(ctx.db, session.jti, 59)

    client = make_client()
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(
            "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
        ) as ws:
            while True:
                ws.receive_json()
    assert exc.value.code == server.WS_CLOSE_EXPIRED
    assert ctx.sessions.get(session.jti) is None


def test_ping_does_not_extend_idle(ctx, make_client):
    token, session = ctx.sessions.create("alice", approved=True)
    before = _last_activity(ctx.db, session.jti)
    client = make_client()
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        ws.receive_json()
        time.sleep(0.05)
        ws.send_text('{"type":"ping"}')
        assert _next_of(ws, "pong")
    assert _last_activity(ctx.db, session.jti) == before


def test_still_here_extends_idle(ctx, make_client):
    token, session = ctx.sessions.create("alice", approved=True)
    before = _last_activity(ctx.db, session.jti)
    client = make_client()
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        ws.receive_json()
        time.sleep(0.05)
        ws.send_text('{"type":"still_here"}')
        assert _next_of(ws, "pong")
    assert _last_activity(ctx.db, session.jti) > before


def test_sweeper_kicks_idle_socket(ctx, monkeypatch, make_client):
    monkeypatch.setattr(server, "SWEEP_SECONDS", 0.2)
    monkeypatch.setattr(server, "EXPIRY_CHECK_SECONDS", 30.0)  # keep the watcher out of the way
    ctx.db.set_setting("session_timeout_min", 1)
    token, session = ctx.sessions.create("alice", approved=True)

    client = make_client()
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(
            "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
        ) as ws:
            ws.receive_json()  # hello
            _backdate(ctx.db, session.jti, 61)
            while True:
                time.sleep(0.1)
                ws.send_text('{"type":"ping"}')
                ws.receive_json()
    assert exc.value.code == server.WS_CLOSE_EXPIRED
    deadline = time.time() + 3
    events: list[str] = []
    while time.time() < deadline:
        events = [r["event"] for r in ctx.db.query("SELECT event FROM audit_log")]
        if "session_expired" in events:
            break
        time.sleep(0.05)
    assert "session_expired" in events


def test_live_timeout_change_shortens_existing_session(ctx):
    ctx.db.set_setting("session_timeout_min", 60)
    token, session = ctx.sessions.create("alice", approved=True)
    _backdate(ctx.db, session.jti, 90)  # fine under 60 min
    assert ctx.sessions.verify(token) is not None
    ctx.db.set_setting("session_timeout_min", 1)  # 1 min while running
    assert ctx.sessions.verify(token) is None
