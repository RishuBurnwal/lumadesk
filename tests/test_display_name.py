"""Client display name (host-visible label) and multi-viewer naming."""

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
        hub=server.SessionHub(),
        link=server.LinkHub(),
    )
    yield context
    db.close()


@pytest.fixture()
def public(ctx):
    return TestClient(server.create_public_app(ctx), base_url="http://localhost:8765")


@pytest.fixture()
def admin(ctx):
    return TestClient(server.create_admin_app(ctx), base_url=ADMIN_BASE, headers=HEADERS)


def _user(ctx, name="alice"):
    auth.create_user(ctx.db, name, "correct-horse-battery", can_control=True, can_shell=True)
    ctx.db.set_setting("unattended", True)


def _login(public, name):
    return public.post("/api/login", json={
        "username": "alice", "password": "correct-horse-battery", "display_name": name,
    })


def test_display_name_is_stored_and_shown_to_host(ctx, public, admin):
    _user(ctx)
    assert _login(public, "  Ravi  ").status_code == 200
    status = public.get("/api/session").json()
    assert status["display_name"] == "Ravi"
    listed = admin.get("/api/sessions").json()["sessions"]
    assert listed[0]["display_name"] == "Ravi"


def test_blank_display_name_defaults_to_client(ctx, public):
    _user(ctx)
    assert _login(public, "   ").status_code == 200
    assert public.get("/api/session").json()["display_name"] == "client"
    assert ctx.sessions.list_all()[0].display_name == "client"


def test_display_name_is_printable_and_capped(ctx, public):
    _user(ctx)
    assert _login(public, "Ra\x00vi\x1b").status_code == 200
    assert ctx.sessions.list_all()[0].display_name == "Ravi"
    public.post("/api/logout")
    assert _login(public, "x" * 200).status_code == 200
    assert len(ctx.sessions.list_all()[0].display_name) == server.MAX_DISPLAY_NAME


def test_two_viewers_keep_their_own_names(ctx, public, admin):
    _user(ctx)
    ctx.db.set_setting("max_viewers", 2)
    first = TestClient(server.create_public_app(ctx), base_url="http://localhost:8765")
    second = TestClient(server.create_public_app(ctx), base_url="http://localhost:8765")
    assert _login(first, "Ravi").status_code == 200
    assert _login(second, "Sita").status_code == 200
    names = {s["display_name"] for s in admin.get("/api/sessions").json()["sessions"]}
    assert names == {"Ravi", "Sita"}
    assert ctx.sessions.list_all()[0].display_name in {"Ravi", "Sita"}


def test_link_presence_reports_names(ctx):
    hub = server.LinkHub()
    hub._names["jti-1"] = "Ravi"
    hub._viewers["jti-1"] = set()
    assert hub.viewers_info() == [{"id": "jti-1", "name": "Ravi"}]