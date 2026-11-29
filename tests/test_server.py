"""Server skeleton tests (T12): listeners, headers, Host/Origin, cookie flags, WS auth."""

import pytest
from fastapi.routing import APIRoute
from lumadesk import auth, server
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

PUBLIC = 8765
ADMIN = 8766
ORIGIN = f"http://localhost:{PUBLIC}"
# starlette TestClient dials ws://testserver regardless of base_url, so Host == "testserver".
WS_ORIGIN = "http://testserver"


@pytest.fixture()
def ctx(tmp_path):
    db = open_db(tmp_path / "data")
    secret = load_or_create_secret(tmp_path / "data")
    context = server.AppContext(
        db=db,
        sessions=SessionManager(db, secret),
        throttle=auth.LoginThrottle(),
        public_port=PUBLIC,
        admin_port=ADMIN,
    )
    auth.create_user(db, "alice", "correct-horse-battery")
    yield context
    db.close()


@pytest.fixture()
def public(ctx):
    return TestClient(server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}")


@pytest.fixture()
def admin(ctx):
    return TestClient(server.create_admin_app(ctx), base_url=f"http://localhost:{ADMIN}")


def test_route_enumeration_requires_auth(ctx):
    app = server.create_public_app(ctx)
    public_paths = {"/healthz", "/login", "/api/login", "/api/logout"}
    client = TestClient(app, base_url=f"http://localhost:{PUBLIC}")
    checked = 0
    for route in app.routes:
        if not isinstance(route, APIRoute) or "GET" not in route.methods:
            continue
        if route.path in public_paths or route.path.startswith("/static"):
            continue
        resp = client.get(route.path, follow_redirects=False)
        assert resp.status_code in (303, 401, 403), route.path
        checked += 1
    assert checked >= 1  # at least the viewer route


def test_healthz_public(public):
    assert public.get("/healthz").json() == {"ok": True}


def test_admin_route_absent_on_public(public):
    assert public.get("/admin").status_code == 404
    assert public.get("/api/settings").status_code == 404


def test_security_headers_present(public):
    resp = public.get("/healthz")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'self'" in resp.headers["content-security-policy"]


def test_admin_wrong_host_forbidden(ctx):
    client = TestClient(server.create_admin_app(ctx), base_url="http://evil.example:8766")
    assert client.get("/healthz").status_code == 403


def test_admin_right_host_ok(admin):
    assert admin.get("/healthz").json() == {"ok": True, "admin": True}


def test_admin_state_change_requires_header_and_origin(ctx):
    app = server.create_admin_app(ctx)
    client = TestClient(app, base_url=f"http://localhost:{ADMIN}")
    # no X-RL-Admin header
    assert client.post("/healthz").status_code == 403

    # header but no origin
    r = client.post("/healthz", headers={"X-RL-Admin": "1"})
    assert r.status_code == 403

    # header + wrong origin
    r = client.post("/healthz", headers={"X-RL-Admin": "1", "Origin": "http://evil.example"})
    assert r.status_code == 403

    # header + right origin but route does not accept POST -> 405, not 403
    r = client.post("/healthz", headers={"X-RL-Admin": "1", "Origin": f"http://localhost:{ADMIN}"})
    assert r.status_code == 405


def test_login_sets_cookie_without_secure_on_http(ctx):
    client = TestClient(
        server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}",
        client=("127.0.0.1", 50000),
    )
    ctx.db.set_setting("unattended", True)  # skip approval for this test
    resp = client.post(
        "/api/login", json={"username": "alice", "password": "correct-horse-battery"}
    )
    assert resp.status_code == 200
    cookie = resp.headers["set-cookie"]
    lowered = cookie.lower()
    assert "rl_session=" in cookie
    assert "httponly" in lowered
    assert "samesite=strict" in lowered
    assert "secure" not in lowered


def test_login_sets_secure_cookie_via_forwarded_https(ctx):
    client = TestClient(
        server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}",
        client=("127.0.0.1", 50000),
    )
    ctx.db.set_setting("unattended", True)
    resp = client.post(
        "/api/login",
        json={"username": "alice", "password": "correct-horse-battery"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert resp.status_code == 200
    assert "secure" in resp.headers["set-cookie"].lower()


def test_forwarded_headers_ignored_for_non_loopback(ctx):
    client = TestClient(
        server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}",
        client=("203.0.113.9", 40000),
    )
    ctx.db.set_setting("unattended", True)
    resp = client.post(
        "/api/login",
        json={"username": "alice", "password": "correct-horse-battery"},
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "1.1.1.1"},
    )
    assert "secure" not in resp.headers["set-cookie"].lower()
    rows = ctx.db.query("SELECT ip FROM sessions")
    assert rows[0]["ip"] == "203.0.113.9"


def test_ws_without_cookie_refused(public):
    with pytest.raises(WebSocketDisconnect):
        with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN}) as ws:
            ws.receive_json()


def test_ws_wrong_origin_refused(ctx, public):
    token, _ = ctx.sessions.create("alice", approved=True)
    with pytest.raises(WebSocketDisconnect):
        with public.websocket_connect(
            "/ws",
            headers={"origin": "http://evil.example", "cookie": f"rl_session={token}"},
        ) as ws:
            ws.receive_json()


def test_ws_unapproved_refused(ctx, public):
    token, _ = ctx.sessions.create("alice", approved=False)
    with pytest.raises(WebSocketDisconnect):
        with public.websocket_connect(
            "/ws", headers={"origin": WS_ORIGIN, "cookie": f"rl_session={token}"}
        ) as ws:
            ws.receive_json()


def test_security_headers_include_policy_and_coop(public):
    headers = public.get("/healthz").headers
    assert "microphone=(self)" in headers["permissions-policy"]
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert headers["x-frame-options"] == "DENY"


def test_ws_message_flood_is_closed(ctx, public, monkeypatch):
    monkeypatch.setattr(server, "WS_MAX_MESSAGES_PER_SECOND", 5)
    token, _ = ctx.sessions.create("alice", approved=True)
    with pytest.raises(WebSocketDisconnect):
        with public.websocket_connect(
            "/ws", headers={"origin": WS_ORIGIN, "cookie": f"rl_session={token}"}
        ) as ws:
            ws.receive_json()
            for _ in range(12):
                ws.send_text('{"type":"ping"}')
                ws.receive_json()


def test_ws_connection_cap_per_ip(ctx, public, monkeypatch):
    monkeypatch.setattr(server, "WS_MAX_PER_IP", 2)
    ctx.db.set_setting("max_viewers", 5)
    token, _ = ctx.sessions.create("alice", approved=True)
    headers = {"origin": WS_ORIGIN, "cookie": f"rl_session={token}"}
    with public.websocket_connect("/ws", headers=headers) as first:
        first.receive_json()
        with public.websocket_connect("/ws", headers=headers) as second:
            second.receive_json()
            with pytest.raises(WebSocketDisconnect):
                with public.websocket_connect("/ws", headers=headers) as third:
                    third.receive_json()


def test_ws_approved_accepted(ctx, public):
    token, session = ctx.sessions.create("alice", approved=True)
    with public.websocket_connect(
        "/ws", headers={"origin": WS_ORIGIN, "cookie": f"rl_session={token}"}
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["jti"] == session.jti


def test_viewer_redirects_without_session(public):
    resp = public.get("/", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/login?next=/"


def test_safe_next_allowlist():
    assert server.safe_next("/") == "/"
    assert server.safe_next("/viewer?x=1") == "/viewer?x=1"
    assert server.safe_next(None) == "/"
    assert server.safe_next("") == "/"
    for bad in ("//evil.com", "http://evil.com", "https://evil.com", "/\\evil.com",
                "\\\\evil.com", "/\tevil", "/x\r\nSet-Cookie: a=b", "evil"):
        assert server.safe_next(bad) == "/", bad


def test_login_returns_safe_redirect(ctx):
    ctx.db.set_setting("unattended", True)
    client = TestClient(server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}")
    body = {"username": "alice", "password": "correct-horse-battery"}
    ok = client.post("/api/login", json={**body, "next": "/viewer"}).json()
    assert ok["redirect"] == "/viewer"
    bad = client.post("/api/login", json={**body, "next": "//evil.com"}).json()
    assert bad["redirect"] == "/"


def test_session_status_reports_pending_then_approved(ctx, public):
    token, session = ctx.sessions.create("alice", approved=False)
    public.cookies.set(server.COOKIE_NAME, token)
    data = public.get("/api/session").json()
    assert data["username"] == "alice"
    assert data["approved"] is False and data["controller"] is False
    assert data["can_shell"] is False and data["shell_enabled"] is False
    ctx.sessions.approve(session.jti, controller=True)
    data = public.get("/api/session").json()
    assert data["approved"] is True and data["controller"] is True


def test_session_status_without_login(ctx, public):
    assert public.get("/api/session").status_code == 401


def test_login_page_redirects_when_signed_in(ctx):
    token, _ = ctx.sessions.create("alice", approved=True)
    client = TestClient(server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}")
    client.cookies.set(server.COOKIE_NAME, token)
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/"


def test_login_rejects_bad_credentials_and_audits(ctx):
    client = TestClient(server.create_public_app(ctx), base_url=f"http://localhost:{PUBLIC}")
    resp = client.post("/api/login", json={"username": "alice", "password": "nope-nope-nope"})
    assert resp.status_code == 401
    events = [r["event"] for r in ctx.db.query("SELECT event FROM audit_log")]
    assert "login_failed" in events


def test_logout_clears_cookie(ctx, public):
    token, _ = ctx.sessions.create("alice", approved=True)
    public.cookies.set(server.COOKIE_NAME, token)
    resp = public.post("/api/logout")
    assert resp.status_code == 200
    assert "rl_session=" in resp.headers["set-cookie"]
    assert ctx.sessions.list_all() == []
