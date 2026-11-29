"""Password hashing (Argon2id, D4), user management, first-run admin (T06), auth core (T10)."""

from __future__ import annotations

import asyncio
import getpass
import os
import re
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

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
    if user is None:  # pragma: no cover - the insert above just succeeded
        raise RuntimeError("user vanished after insert")
    return user


ENV_USER = "LUMADESK_ADMIN_USER"
# This constant is the environment variable *name*, not a secret value.
ENV_PASS = "LUMADESK_ADMIN_PASSWORD"  # nosec B105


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


# --- T10: hashing off the event loop + login throttling (D3, D4) ------------

_HASH_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lumadesk-hash")
_VERIFY_SEM: asyncio.Semaphore | None = None


def _verify_semaphore() -> asyncio.Semaphore:
    """At most 2 concurrent hash operations (D4). Created lazily per event loop."""
    global _VERIFY_SEM
    if _VERIFY_SEM is None:
        _VERIFY_SEM = asyncio.Semaphore(2)
    return _VERIFY_SEM


async def verify_password_async(password_hash: str, password: str) -> bool:
    async with _verify_semaphore():
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(_HASH_POOL, verify_password, password_hash, password)


async def hash_password_async(password: str) -> str:
    async with _verify_semaphore():
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(_HASH_POOL, hash_password, password)


@dataclass
class LoginThrottle:
    """Progressive per-(user, ip) delay plus a global attempts-per-minute cap. No lockouts."""

    max_per_minute: int = 60
    window: float = 60.0
    cap: float = 60.0
    _failures: dict[tuple[str, str], int] = field(default_factory=dict)
    _recent: deque[float] = field(default_factory=deque)

    def allow(self, now: float) -> bool:
        """Record one login attempt; False when the global per-minute cap is exceeded."""
        while self._recent and now - self._recent[0] > self.window:
            self._recent.popleft()
        if len(self._recent) >= self.max_per_minute:
            return False
        self._recent.append(now)
        return True

    def delay_for(self, key: tuple[str, str]) -> float:
        n = self._failures.get(key, 0)
        if n == 0:
            return 0.0
        return min(float(2 ** (n - 1)), self.cap)  # 1, 2, 4, ... capped

    def record_failure(self, key: tuple[str, str]) -> None:
        self._failures[key] = self._failures.get(key, 0) + 1

    def record_success(self, key: tuple[str, str]) -> None:
        self._failures.pop(key, None)


async def authenticate(
    db: Database,
    username: str,
    password: str,
    *,
    ip: str = "",
    throttle: LoginThrottle | None = None,
    sleep=asyncio.sleep,
    now=time.monotonic,
) -> User | None:
    """Verify credentials. Unknown users still pay a dummy-hash verify (timing safety)."""
    key = (username.lower(), ip)
    if throttle is not None:
        delay = throttle.delay_for(key)
        if delay:
            await sleep(delay)
    user = get_user(db, username)
    if user is None:
        await verify_password_async(dummy_hash(), password)
        if throttle is not None:
            throttle.record_failure(key)
        return None
    if await verify_password_async(user.password_hash, password):
        if throttle is not None:
            throttle.record_success(key)
        return user
    if throttle is not None:
        throttle.record_failure(key)
    return None
