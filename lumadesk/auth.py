"""Password hashing (Argon2id, D4) and user management + first-run admin (T06)."""

from __future__ import annotations

import getpass
import os
import re
import sys
import time
from dataclasses import dataclass

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from .db import Database

# D4: OWASP baseline, measured at 64 ms/verify on this machine (T03 P5).
PARAMS = {"time_cost": 2, "memory_cost": 19456, "parallelism": 1,
          "hash_len": 32, "salt_len": 16, "type": Type.ID}
_HASHER = PasswordHasher(**PARAMS)

PASSWORD_MIN = 12
PASSWORD_MAX = 128
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

# D3: unknown users are verified against this dummy hash so timing does not reveal usernames.
# Computed lazily so `--help` and tests do not pay the 55 ms cost at import.
_DUMMY_HASH: str | None = None


def dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _HASHER.hash("lumadesk-dummy-password-not-real")
    return _DUMMY_HASH


class PasswordPolicyError(ValueError):
    pass


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        _HASHER.verify(password_hash, password)
        return True
    except (VerificationError, InvalidHashError):
        return False


def validate_password(password: str, username: str) -> None:
    if not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
        raise PasswordPolicyError(
            f"password must be {PASSWORD_MIN}..{PASSWORD_MAX} characters long"
        )
    if password.lower() == username.lower():
        raise PasswordPolicyError("password must differ from the username")


def validate_username(username: str) -> str:
    username = username.strip()
    if not USERNAME_RE.match(username):
        raise PasswordPolicyError(
            "username must be 3..32 chars of A-Z a-z 0-9 _ . -"
        )
    return username


@dataclass(frozen=True)
class User:
    id: int
    username: str
    password_hash: str
    can_control: bool
    can_shell: bool


def _row_to_user(row) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        password_hash=row["password_hash"],
        can_control=bool(row["can_control"]),
        can_shell=bool(row["can_shell"]),
    )


def count_users(db: Database) -> int:
    return db.query("SELECT COUNT(*) AS n FROM users")[0]["n"]


def get_user(db: Database, username: str) -> User | None:
    rows = db.query("SELECT * FROM users WHERE username = ?", (username,))
    return _row_to_user(rows[0]) if rows else None


def create_user(
    db: Database,
    username: str,
    password: str,
    *,
    can_control: bool = True,
    can_shell: bool = False,
) -> User:
    username = validate_username(username)
    validate_password(password, username)
    db.execute(
        "INSERT INTO users(username, password_hash, can_control, can_shell, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (username, hash_password(password), int(can_control), int(can_shell), time.time()),
    )
    user = get_user(db, username)
    assert user is not None
    return user


ENV_USER = "LUMADESK_ADMIN_USER"
ENV_PASS = "LUMADESK_ADMIN_PASSWORD"


def ensure_first_admin(
    db: Database,
    *,
    input_fn=input,
    getpass_fn=getpass.getpass,
    env: dict[str, str] | None = None,
    interactive: bool | None = None,
) -> User | None:
    """Create the first admin if no users exist. Returns the created user or None."""
    if count_users(db) > 0:
        return None

    environ = os.environ if env is None else env
    env_user, env_pass = environ.get(ENV_USER), environ.get(ENV_PASS)
    if env_user and env_pass:
        user = create_user(db, env_user, env_pass)
        db.audit("admin_created", actor=env_user, detail="from environment")
        print(f"[lumadesk] created first admin '{user.username}' from environment variables")
        return user

    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise SystemExit(
            f"no users exist and no TTY. Set {ENV_USER} and {ENV_PASS} to create the "
            "first admin once, or run interactively."
        )

    print("[lumadesk] first run: create the admin account")
    while True:
        username = input_fn("admin username: ").strip()
        try:
            validate_username(username)
        except PasswordPolicyError as e:
            print(f"  ! {e}")
            continue
        password = getpass_fn("admin password: ")
        try:
            validate_password(password, username)
        except PasswordPolicyError as e:
            print(f"  ! {e}")
            continue
        if getpass_fn("repeat password: ") != password:
            print("  ! passwords do not match")
            continue
        user = create_user(db, username, password)
        db.audit("admin_created", actor=user.username, detail="interactive")
        print(f"[lumadesk] admin '{user.username}' created")
        return user
