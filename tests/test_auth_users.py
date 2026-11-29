"""Tests for first-run admin creation and password policy (T06)."""

from pathlib import Path

import pytest
from lumadesk import auth
from lumadesk.db import open_db

GOOD_USER = "admin"
GOOD_PASS = "correct-horse-battery"


@pytest.fixture()
def db(tmp_path):
    database = open_db(tmp_path / "data")
    yield database
    database.close()


def test_env_creates_admin_and_hashes(db):
    user = auth.ensure_first_admin(
        db,
        env={auth.ENV_USER: GOOD_USER, auth.ENV_PASS: GOOD_PASS},
        interactive=False,
    )
    assert user is not None
    row = db.query("SELECT password_hash FROM users WHERE username = ?", (GOOD_USER,))[0]
    assert row["password_hash"].startswith("$argon2id$")
    assert auth.verify_password(row["password_hash"], GOOD_PASS)
    assert not auth.verify_password(row["password_hash"], "wrong-password")


def test_no_plaintext_in_db_file(db, tmp_path):
    auth.ensure_first_admin(
        db, env={auth.ENV_USER: GOOD_USER, auth.ENV_PASS: GOOD_PASS}, interactive=False
    )
    db.close()
    blob = b""
    for f in Path(tmp_path).rglob("*"):
        if f.is_file():
            blob += f.read_bytes()
    assert GOOD_PASS.encode() not in blob
    assert b"$argon2id$" in blob


def test_second_call_is_noop(db):
    auth.ensure_first_admin(
        db, env={auth.ENV_USER: GOOD_USER, auth.ENV_PASS: GOOD_PASS}, interactive=False
    )
    again = auth.ensure_first_admin(
        db, env={auth.ENV_USER: "other", auth.ENV_PASS: "another-long-pass"}, interactive=False
    )
    assert again is None
    assert auth.count_users(db) == 1


def test_no_tty_no_env_raises(db):
    with pytest.raises(SystemExit):
        auth.ensure_first_admin(db, env={}, interactive=False)


def test_interactive_flow(db):
    answers = iter(["bad!", GOOD_USER, "short", GOOD_USER, GOOD_PASS, GOOD_PASS])
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return next(answers)

    def fake_getpass(prompt=""):
        prompts.append(prompt)
        return next(answers)

    user = auth.ensure_first_admin(
        db, input_fn=fake_input, getpass_fn=fake_getpass, interactive=True
    )
    assert user is not None and user.username == GOOD_USER
    assert auth.count_users(db) == 1


@pytest.mark.parametrize(
    "password,username",
    [
        ("tooshort", "admin"),
        ("x" * 129, "admin"),
        ("Admin", "admin"),
    ],
)
def test_password_policy(password, username):
    with pytest.raises(auth.PasswordPolicyError):
        auth.validate_password(password, username)


@pytest.mark.parametrize("name", ["a", "has space", "bad/char", "x" * 33])
def test_username_policy(name):
    with pytest.raises(auth.PasswordPolicyError):
        auth.validate_username(name)
