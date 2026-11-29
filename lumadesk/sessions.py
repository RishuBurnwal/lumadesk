"""Server-side sessions backed by JWTs (D5) with idle/absolute expiry (D6)."""

from __future__ import annotations

import os
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import jwt

from .config import secret_path
from .db import Database

WARN_BEFORE_SECONDS = 60


@dataclass(frozen=True)
class Session:
    jti: str
    username: str
    created_at: float
    last_activity: float
    expires_at: float
    approved: bool
    ip: str
    controller: bool
    display_name: str = "client"


def load_or_create_secret(data_dir: Path) -> bytes:
    path = secret_path(data_dir)
    if path.exists():
        data = path.read_bytes()
        if len(data) >= 32:
            return data
    data = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # Windows: ACLs instead of POSIX bits
    return data


def _row_to_session(row: sqlite3.Row) -> Session:
    return Session(
        jti=row["jti"],
        username=row["username"],
        created_at=row["created_at"],
        last_activity=row["last_activity"],
        expires_at=row["expires_at"],
        approved=bool(row["approved"]),
        ip=row["ip"] or "",
        controller=bool(row["controller"]),
        display_name=row["display_name"] or "client",
    )


class SessionManager:
    def __init__(self, db: Database, secret: bytes, *, clock=time.time):
        self.db = db
        self.secret = secret
        self.clock = clock

    # --- creation ---------------------------------------------------------
    def create(
        self,
        username: str,
        *,
        ip: str = "",
        approved: bool = False,
        controller: bool = False,
        display_name: str = "client",
    ) -> tuple[str, Session]:
        now = self.clock()
        hours = int(self.db.get_setting("session_max_hours"))
        jti = uuid.uuid4().hex
        expires_at = now + hours * 3600
        self.db.execute(
            "INSERT INTO sessions(jti, username, created_at, last_activity, expires_at, "
            "approved, ip, controller, display_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (jti, username, now, now, expires_at, int(approved), ip, int(controller),
             display_name),
        )
        token = jwt.encode(
            {"sub": username, "iat": int(now), "exp": int(expires_at), "jti": jti},
            self.secret,
            algorithm="HS256",
        )
        return token, Session(jti, username, now, now, expires_at, approved, ip, controller,
                             display_name)

    # --- lookup -----------------------------------------------------------
    def _expire(self, jti: str) -> None:
        self.db.execute("DELETE FROM sessions WHERE jti = ?", (jti,))

    def get(self, jti: str) -> Session | None:
        rows = self.db.query("SELECT * FROM sessions WHERE jti = ?", (jti,))
        return _row_to_session(rows[0]) if rows else None

    def idle_deadline(self, session: Session) -> float:
        """last_activity + live timeout (read from settings at call time, D6)."""
        timeout_min = int(self.db.get_setting("session_timeout_min"))
        return session.last_activity + timeout_min * 60

    def verify(self, token: str) -> Session | None:
        try:
            payload = jwt.decode(
                token,
                self.secret,
                algorithms=["HS256"],
                # exp is enforced below against the manager clock (injectable in tests);
                # PyJWT would otherwise compare it to the real wall clock.
                options={"require": ["exp", "iat", "jti", "sub"], "verify_exp": False},
            )
        except jwt.InvalidTokenError:
            return None
        session = self.get(payload["jti"])
        if session is None or session.username != payload["sub"]:
            return None  # valid JWT without an active row is rejected (D5)
        now = self.clock()
        if now >= payload["exp"] or now >= session.expires_at or now >= self.idle_deadline(session):
            self._expire(session.jti)
            return None
        return session

    # --- activity / warnings ---------------------------------------------
    def touch(self, jti: str) -> None:
        """Real user activity only. Never called for pings (D6)."""
        self.db.execute("UPDATE sessions SET last_activity = ? WHERE jti = ?", (self.clock(), jti))

    def seconds_until_idle_expiry(self, session: Session) -> float:
        return self.idle_deadline(session) - self.clock()

    def needs_warning(self, session: Session) -> bool:
        return self.seconds_until_idle_expiry(session) <= WARN_BEFORE_SECONDS

    # --- revocation -------------------------------------------------------
    def revoke(self, jti: str) -> None:
        self._expire(jti)

    def revoke_user(self, username: str) -> list[str]:
        rows = self.db.query("SELECT jti FROM sessions WHERE username = ?", (username,))
        jtis = [r["jti"] for r in rows]
        self.db.execute("DELETE FROM sessions WHERE username = ?", (username,))
        return jtis

    def revoke_all(self, *, rotate: bool = True) -> list[str]:
        rows = self.db.query("SELECT jti FROM sessions")
        jtis = [r["jti"] for r in rows]
        self.db.execute("DELETE FROM sessions")
        if rotate:
            self.rotate_secret()
        return jtis

    def rotate_secret(self) -> bytes:
        self.secret = secrets.token_bytes(32)
        path = secret_path(self.db.path.parent)
        path.write_bytes(self.secret)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return self.secret

    def approve(self, jti: str, *, controller: bool) -> bool:
        cur = self.db.execute(
            "UPDATE sessions SET approved = 1, controller = ? WHERE jti = ?",
            (int(controller), jti),
        )
        return cur.rowcount > 0

    # --- sweeper ----------------------------------------------------------
    def sweep(self) -> list[Session]:
        """Delete idle/absolute-expired rows and return them (D6, every 5 s by the server)."""
        now = self.clock()
        expired: list[Session] = []
        for session in (self.list_all()):
            if now >= session.expires_at or now >= self.idle_deadline(session):
                self._expire(session.jti)
                expired.append(session)
        return expired

    def list_all(self) -> list[Session]:
        return [_row_to_session(r) for r in self.db.query("SELECT * FROM sessions")]
