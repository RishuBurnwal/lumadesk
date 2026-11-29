"""Admin API tests (T15): settings bounds, users, sessions, CSRF guard."""

import pytest
from lumadesk import auth, server
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient

ADMIN_BASE = "http://127.0.0.1:8766"
HEADERS = {"X-RL-Admin": "1", "Origin": ADMIN_BASE}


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
def admin(ctx):
    return TestClient(server.create_admin_app(ctx), base_url=ADMIN_BASE, headers=HEADERS)


def test_settings_expose_spec_and_defaults(admin):
    data = admin.get("/api/settings").json()
    assert data["settings"]["fps"] == 12
    assert data["spec"]["fps"] == {"default": 12, "lo": 1, "hi": 30, "kind": "int"}


@pytest.mark.parametrize(
    "payload",
    [
        {"fps": 0},
        {"fps": 31},
        {"fps": "fast"},
        {"session_timeout_min": 0},
        {"jpeg_quality": 500},
        {"view_only": "maybe"},
    ],
)
def test_settings_reject_out_of_bounds(admin, ctx, payload):
    res = admin.put("/api/settings", json=payload)
    assert res.status_code == 400, payload
    assert res.json()["detail"]
    assert ctx.db.get_setting("fps") == 12  # nothing written


def test_settings_reject_unknown_key(admin, ctx):
    res = admin.put("/api/settings", json={"fps": 20, "evil_key": 1})
    assert res.status_code == 400 and "unknown" in res.json()["detail"]
    assert ctx.db.get_setting("fps") == 12


def test_settings_update_is_atomic_and_live(admin, ctx):
    res = admin.put("/api/settings", json={"fps": 20, "view_only": True})
    assert res.status_code == 200
    assert ctx.db.get_setting("fps") == 20 and ctx.db.get_setting("view_only") is True
    events = [r["event"] for r in ctx.db.query("SELECT event FROM audit_log")]
    assert "settings_changed" in events


def test_user_crud(admin, ctx):
    assert admin.get("/api/users").json()["users"] == []
    created = admin.post("/api/users", json={"username": "bob", "password": "long-enough-pass"})
    assert created.status_code == 201
    users = admin.get("/api/users").json()["users"]
    assert [u["username"] for u in users] == ["bob"]
    assert "password_hash" not in users[0]

    dup = admin.post("/api/users", json={"username": "bob", "password": "long-enough-pass"})
    assert dup.status_code == 409
    weak = admin.post("/api/users", json={"username": "eve", "password": "short"})
    assert weak.status_code == 400

    ghost = admin.post("/api/users/ghost/password", json={"password": "long-enough-pass"})
    assert ghost.status_code == 404
    assert admin.delete("/api/users/ghost").status_code == 404
    # last user cannot be deleted
    assert admin.delete("/api/users/bob").status_code == 400
    admin.post("/api/users", json={"username": "carol", "password": "long-enough-pass"})
    assert admin.delete("/api/users/bob").status_code == 200
    assert [u["username"] for u in admin.get("/api/users").json()["users"]] == ["carol"]


def test_password_reset_revokes_that_users_sessions(admin, ctx):
    auth.create_user(ctx.db, "bob", "long-enough-pass")
    token, session = ctx.sessions.create("bob", approved=True)
    assert admin.post("/api/users/bob/password",
                      json={"password": "another-good-pass"}).status_code == 200
    assert ctx.sessions.get(session.jti) is None


def test_sessions_list_and_revoke(admin, ctx):
    _, session = ctx.sessions.create("bob", approved=True, ip="10.0.0.5")
    listed = admin.get("/api/sessions").json()["sessions"]
    assert listed[0]["jti"] == session.jti and listed[0]["ip"] == "10.0.0.5"
    assert listed[0]["active"] is True

    assert admin.post(f"/api/sessions/{session.jti}/revoke").status_code == 200
    assert ctx.sessions.get(session.jti) is None
    assert admin.post(f"/api/sessions/{session.jti}/revoke").status_code == 404


def test_approve_pending_session_enables_control(admin, ctx):
    auth.create_user(ctx.db, "bob", "long-enough-pass", can_control=True)
    _, session = ctx.sessions.create("bob", approved=False)
    assert session.approved is False

    res = admin.post(f"/api/sessions/{session.jti}/approve")
    assert res.status_code == 200 and res.json()["controller"] is True
    got = ctx.sessions.get(session.jti)
    assert got.approved is True and got.controller is True

    again = admin.post(f"/api/sessions/{session.jti}/approve")
    assert again.status_code == 200 and again.json().get("already") is True
    assert admin.post("/api/sessions/nope/approve").status_code == 404


def test_approve_without_control_permission(admin, ctx):
    auth.create_user(ctx.db, "viewer", "long-enough-pass", can_control=False)
    _, session = ctx.sessions.create("viewer", approved=False)
    res = admin.post(f"/api/sessions/{session.jti}/approve")
    assert res.status_code == 200 and res.json()["controller"] is False
    got = ctx.sessions.get(session.jti)
    assert got.approved is True and got.controller is False


def test_disconnect_all(admin, ctx):
    for name in ("bob", "carol"):
        ctx.sessions.create(name, approved=True)
    res = admin.post("/api/sessions/disconnect_all")
    assert res.status_code == 200 and res.json()["revoked"] == 2
    assert ctx.sessions.list_all() == []


def test_admin_mutations_need_header_and_origin(admin, ctx):
    res = admin.put("/api/settings", json={"fps": 20},
                    headers={"X-RL-Admin": "", "Origin": ADMIN_BASE})
    assert res.status_code == 403
    res = admin.put("/api/settings", json={"fps": 20},
                    headers={"X-RL-Admin": "1", "Origin": "http://evil.example"})
    assert res.status_code == 403


def test_admin_page_is_served(admin):
    res = admin.get("/")
    assert res.status_code == 200 and "Settings" in res.text
