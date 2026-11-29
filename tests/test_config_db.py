"""Tests for settings schema and SQLite storage (T05)."""

import pytest
from lumadesk import config
from lumadesk.db import open_db


@pytest.fixture()
def db(tmp_path):
    database = open_db(tmp_path / "data")
    yield database
    database.close()


def test_defaults_match_spec(db):
    settings = db.settings()
    assert settings == config.default_settings()
    assert settings["session_timeout_min"] == 15
    assert settings["fps"] == 12
    assert settings["shell_enabled"] is False
    assert settings["require_approval"] is True


def test_wal_enabled(db):
    mode = db.query("PRAGMA journal_mode")[0][0]
    assert mode.lower() == "wal"


def test_bounds_reject_out_of_range(db):
    with pytest.raises(ValueError):
        db.set_setting("session_timeout_min", 0)
    with pytest.raises(ValueError):
        db.set_setting("session_timeout_min", 1441)
    with pytest.raises(ValueError):
        db.set_setting("fps", 31)
    with pytest.raises(ValueError):
        db.set_setting("jpeg_quality", 96)
    assert db.get_setting("session_timeout_min") == 15  # unchanged


def test_bad_types_rejected(db):
    with pytest.raises(ValueError):
        db.set_setting("fps", "fast")
    with pytest.raises(ValueError):
        db.set_setting("fps", 3.5)
    with pytest.raises(KeyError):
        db.set_setting("nope", 1)


def test_bool_and_string_coercion(db):
    assert db.set_setting("view_only", "true") is True
    assert db.get_setting("view_only") is True
    assert db.set_setting("view_only", 0) is False
    assert db.get_setting("view_only") is False
    assert db.set_setting("fps", "20") == 20


def test_update_settings_is_all_or_nothing(db):
    with pytest.raises(ValueError):
        db.update_settings({"fps": 20, "session_timeout_min": 99999})
    assert db.get_setting("fps") == 12  # first key must not be applied


def test_persistence_across_reopen(tmp_path):
    d = tmp_path / "data"
    db1 = open_db(d)
    db1.set_setting("fps", 22)
    db1.audit("test_event", actor="alice", detail="hello")
    db1.close()

    db2 = open_db(d)
    try:
        assert db2.get_setting("fps") == 22
        rows = db2.query("SELECT event, actor, detail FROM audit_log")
        assert (rows[0]["event"], rows[0]["actor"], rows[0]["detail"]) == (
            "test_event",
            "alice",
            "hello",
        )
    finally:
        db2.close()


def test_tables_exist(db):
    names = {r[0] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "sessions", "settings", "audit_log"} <= names
