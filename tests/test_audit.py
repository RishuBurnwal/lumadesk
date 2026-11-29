"""Audit log viewer/export/retention + secret-leak scan (T16, D21)."""

import pytest
from lumadesk import auth, server
from lumadesk.db import open_db
from lumadesk.logging_setup import setup_logging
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
    )
    yield context
    db.close()


@pytest.fixture()
def admin(ctx):
    return TestClient(server.create_admin_app(ctx), base_url=ADMIN_BASE, headers=HEADERS)


@pytest.fixture()
def public(ctx):
    return TestClient(server.create_public_app(ctx), base_url="http://localhost:8765")


def test_prune_removes_only_old_rows(ctx):
    ctx.db.audit("fresh")
    ctx.db.audit("old")
    ctx.db.execute("UPDATE audit_log SET ts = ts - 3*86400 WHERE event = 'old'")
    removed = ctx.db.prune_audit(1)
    assert removed == 1
    assert [r["event"] for r in ctx.db.query("SELECT event FROM audit_log")] == ["fresh"]


def test_audit_api_lists_filters_and_limits(admin, ctx):
    for i in range(5):
        ctx.db.audit("login_ok" if i % 2 else "login_failed", actor=f"u{i}")
    data = admin.get("/api/audit?limit=3").json()["entries"]
    assert len(data) == 3
    assert [e["actor"] for e in data] == ["u4", "u3", "u2"]  # newest first
    only_ok = admin.get("/api/audit?event=login_ok").json()["entries"]
    assert {e["event"] for e in only_ok} == {"login_ok"}
    assert admin.get("/api/audit?limit=9999").json()["entries"]  # clamped, not an error
    assert admin.get("/api/audit?limit=0").json()["entries"]  # clamped up to 1


def test_audit_csv_export(admin, ctx):
    ctx.db.audit("login_ok", actor="bob", detail="10.0.0.5")
    res = admin.get("/api/audit/export.csv")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    lines = res.text.strip().splitlines()
    assert lines[0] == "id,time,event,actor,detail"
    assert any(",login_ok,bob,10.0.0.5" in line for line in lines[1:])


def test_prune_endpoint_uses_setting(admin, ctx):
    ctx.db.set_setting("log_retention_days", 1)
    ctx.db.audit("ancient")
    ctx.db.execute("UPDATE audit_log SET ts = ts - 2*86400 WHERE event = 'ancient'")
    assert admin.post("/api/audit/prune").json()["removed"] == 1


def test_no_passwords_or_tokens_in_db_or_logs(ctx, public, admin, tmp_path):
    log_path = setup_logging(tmp_path / "data")
    password = "UniqueSecret-Pass-991"
    created = admin.post("/api/users", json={"username": "bob", "password": password})
    assert created.status_code == 201
    ctx.db.set_setting("unattended", True)

    login = public.post("/api/login", json={"username": "bob", "password": password})
    assert login.status_code == 200
    token = public.cookies.get("rl_session")
    assert token

    public.post("/api/login", json={"username": "bob", "password": password + "-wrong"})
    admin.post("/api/users/bob/password", json={"password": "NewSecret-Pass-772"})
    admin.post("/api/sessions/disconnect_all")

    blob = (ctx.db.path.read_bytes() + b"\n" + log_path.read_bytes()).decode(
        "utf-8", errors="ignore"
    )
    for secret in (password, password + "-wrong", "NewSecret-Pass-772", token):
        assert secret not in blob, f"secret leaked: {secret[:12]}..."
    entries = admin.get("/api/audit").json()["entries"]
    assert {e["event"] for e in entries} >= {"user_created", "login_ok", "login_failed"}
    assert all(password not in e["detail"] for e in entries)
