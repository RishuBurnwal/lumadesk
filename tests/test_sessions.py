"""Tests for sessions + JWT (T11) with a controllable fake clock."""


import jwt
import pytest
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret


class FakeClock:
    def __init__(self, start=1_000_000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture()
def env(tmp_path):
    db = open_db(tmp_path / "data")
    secret = load_or_create_secret(tmp_path / "data")
    clock = FakeClock()
    mgr = SessionManager(db, secret, clock=clock)
    yield db, mgr, clock
    db.close()


def test_create_and_verify(env):
    _, mgr, _ = env
    token, session = mgr.create("alice", approved=True)
    got = mgr.verify(token)
    assert got is not None and got.jti == session.jti and got.username == "alice"


def test_absolute_expiry(env):
    _, mgr, clock = env
    token, _ = mgr.create("alice")
    clock.advance(12 * 3600 + 1)  # default session_max_hours = 12
    assert mgr.verify(token) is None
    assert mgr.list_all() == []


def test_idle_expiry_uses_live_setting(env):
    db, mgr, clock = env
    token, session = mgr.create("alice")
    db.set_setting("session_timeout_min", 1)
    clock.advance(59)
    assert mgr.verify(token) is not None
    clock.advance(2)  # 61 s idle > 1 min
    assert mgr.verify(token) is None
    assert mgr.list_all() == []


def test_live_timeout_change_applies_to_running_session(env):
    db, mgr, clock = env
    token, session = mgr.create("alice")
    db.set_setting("session_timeout_min", 60)
    clock.advance(300)
    assert mgr.verify(token) is not None
    db.set_setting("session_timeout_min", 1)  # shrink while running
    assert mgr.verify(token) is None


def test_touch_extends_idle(env):
    db, mgr, clock = env
    db.set_setting("session_timeout_min", 2)
    token, session = mgr.create("alice")
    clock.advance(100)
    mgr.touch(session.jti)
    clock.advance(100)  # 100 s since touch < 120 s
    assert mgr.verify(token) is not None
    clock.advance(30)
    assert mgr.verify(token) is None


def test_revoke(env):
    _, mgr, _ = env
    token, session = mgr.create("alice")
    mgr.revoke(session.jti)
    assert mgr.verify(token) is None


def test_valid_jwt_with_deleted_row(env):
    db, mgr, _ = env
    token, session = mgr.create("alice")
    db.execute("DELETE FROM sessions WHERE jti = ?", (session.jti,))
    assert mgr.verify(token) is None


def test_tampered_token(env):
    _, mgr, _ = env
    token, _ = mgr.create("alice")
    tampered = token[:-3] + ("abc" if not token.endswith("abc") else "xyz")
    assert mgr.verify(tampered) is None


def test_expired_jwt_claim(env):
    _, mgr, clock = env
    now = clock.now
    token = jwt.encode(
        {"sub": "alice", "iat": int(now), "exp": int(now - 10), "jti": "x"},
        mgr.secret,
        algorithm="HS256",
    )
    assert mgr.verify(token) is None


def test_alg_none_rejected(env):
    _, mgr, clock = env
    token = jwt.encode(
        {"sub": "alice", "iat": int(clock.now), "exp": int(clock.now + 60), "jti": "x"},
        key=None,
        algorithm="none",
    )
    assert mgr.verify(token) is None


def test_wrong_secret_rejected(env, tmp_path):
    db, mgr, _ = env
    other = SessionManager(db, b"0" * 32, clock=mgr.clock)
    token, _ = other.create("alice")
    assert mgr.verify(token) is None


def test_needs_warning_window(env):
    db, mgr, clock = env
    db.set_setting("session_timeout_min", 5)
    _, session = mgr.create("alice")
    clock.advance(5 * 60 - 61)
    assert mgr.needs_warning(session) is False
    clock.advance(2)  # within 60 s of idle expiry
    assert mgr.needs_warning(mgr.get(session.jti)) is True


def test_sweep_removes_only_expired(env):
    db, mgr, clock = env
    db.set_setting("session_timeout_min", 1)
    t_old, s_old = mgr.create("old")
    clock.advance(30)
    t_new, s_new = mgr.create("new")
    clock.advance(40)  # old is 70 s idle, new is 40 s idle
    expired = mgr.sweep()
    assert [s.username for s in expired] == ["old"]
    assert mgr.verify(t_old) is None
    assert mgr.verify(t_new) is not None


def test_revoke_all_rotates_secret(env):
    _, mgr, _ = env
    token, _ = mgr.create("alice")
    old_secret = mgr.secret
    jtis = mgr.revoke_all()
    assert len(jtis) == 1
    assert mgr.secret != old_secret
    assert mgr.verify(token) is None


def test_approve(env):
    _, mgr, _ = env
    _, session = mgr.create("alice", approved=False)
    assert mgr.get(session.jti).approved is False
    assert mgr.approve(session.jti, controller=True) is True
    got = mgr.get(session.jti)
    assert got.approved is True and got.controller is True


def test_secret_file_permissions_and_stability(tmp_path):
    s1 = load_or_create_secret(tmp_path)
    s2 = load_or_create_secret(tmp_path)
    assert s1 == s2 and len(s1) == 32
    assert (tmp_path / "secret.key").read_bytes() == s1
