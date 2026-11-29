"""HTTP/WebSocket server skeleton: public + admin listeners (D1, D2, D7, D8, D9)."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import socket
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.websockets import WebSocketDisconnect

from . import auth
from .db import Database
from .sessions import Session, SessionManager

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
COOKIE_NAME = "rl_session"
EXPIRY_CHECK_SECONDS = 1.0
SWEEP_SECONDS = 5.0
WS_CLOSE_EXPIRED = 4000


class SessionHub:
    """jti -> live WebSockets, so the sweeper can kick expired sessions (D6)."""

    def __init__(self) -> None:
        self._conns: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def add(self, jti: str, ws: WebSocket) -> None:
        async with self._lock:
            self._conns.setdefault(jti, set()).add(ws)

    async def remove(self, jti: str, ws: WebSocket) -> None:
        async with self._lock:
            conns = self._conns.get(jti)
            if conns is not None:
                conns.discard(ws)
                if not conns:
                    self._conns.pop(jti, None)

    async def send_json(self, jti: str, payload: dict) -> None:
        for ws in list(self._conns.get(jti, ())):
            with contextlib.suppress(RuntimeError):
                await ws.send_json(payload)

    async def close_jti(self, jti: str, code: int = WS_CLOSE_EXPIRED,
                        reason: str = "session expired") -> None:
        for ws in list(self._conns.get(jti, ())):
            with contextlib.suppress(RuntimeError):
                await ws.close(code=code, reason=reason)


@dataclass
class AppContext:
    db: Database
    sessions: SessionManager
    throttle: auth.LoginThrottle
    public_port: int
    admin_port: int
    secure_cookie: bool = False


# --- request helpers (D2, D7) ---------------------------------------------
def _peer_is_loopback(request: Request | WebSocket) -> bool:
    client = request.client
    if client is None:
        return False
    try:
        return ipaddress.ip_address(client.host).is_loopback
    except ValueError:
        return False


def client_ip(request: Request | WebSocket) -> str:
    """Socket peer; forwarded headers only trusted from a loopback peer (D2)."""
    peer = request.client.host if request.client else ""
    if _peer_is_loopback(request):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        cf = request.headers.get("cf-connecting-ip")
        if cf:
            return cf.strip()
    return peer


def is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    if _peer_is_loopback(request):
        return request.headers.get("x-forwarded-proto", "").lower() == "https"
    return False


def host_only(value: str) -> str:
    """Host header ('localhost:8765') -> 'localhost'."""
    return value.rsplit(":", 1)[0].strip("[]").lower() if value else ""


def origin_host(origin: str) -> str:
    """Origin URL ('http://localhost:8765') -> 'localhost'."""
    from urllib.parse import urlsplit

    return (urlsplit(origin).hostname or "").lower()


# --- cookies (D7) ----------------------------------------------------------
def set_session_cookie(response: Response, token: str, request: Request) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="strict",
        secure=is_https(request),
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def session_from_request(ctx: AppContext, request: Request) -> Session | None:
    token = request.cookies.get(COOKIE_NAME)
    return ctx.sessions.verify(token) if token else None


def safe_next(value: str | None) -> str:
    """Allow only same-origin relative redirects (no scheme, no '//', no backslashes)."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or "\r" in value or "\n" in value or value.startswith("/\t"):
        return "/"
    return value


# --- pydantic bodies -------------------------------------------------------
class LoginBody(BaseModel):
    username: str
    password: str
    next: str = "/"


LOGIN_PAGE = WEB_DIR / "login.html"
VIEWER_PAGE = WEB_DIR / "viewer.html"
ADMIN_PAGE = WEB_DIR / "admin.html"


def _approved_by_default(ctx: AppContext) -> bool:
    settings = ctx.db.settings()
    return bool(settings["unattended"]) or not bool(settings["require_approval"])


# --- security headers (D9) -------------------------------------------------
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _apply_security_headers(response: Response) -> Response:
    for name, value in SECURITY_HEADERS.items():
        response.headers[name] = value
    return response


# --- public app (D1) -------------------------------------------------------
def create_public_app(ctx: AppContext) -> FastAPI:
    hub = SessionHub()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(_sweeper(ctx, hub))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.hub = hub

    @app.middleware("http")
    async def headers(request: Request, call_next):
        return _apply_security_headers(await call_next(request))

    if (WEB_DIR / "static").is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/login")
    def login_page(request: Request) -> Response:
        if session_from_request(ctx, request) is not None:
            return RedirectResponse("/", status_code=303)
        return FileResponse(LOGIN_PAGE)

    @app.post("/api/login")
    async def api_login(body: LoginBody, request: Request) -> Response:
        ip = client_ip(request)
        if not ctx.throttle.allow(__import__("time").monotonic()):
            raise HTTPException(status_code=429, detail="too many attempts, slow down")
        user = await auth.authenticate(
            ctx.db, body.username, body.password, ip=ip, throttle=ctx.throttle
        )
        if user is None:
            ctx.db.audit("login_failed", actor=body.username, detail=ip)
            raise HTTPException(status_code=401, detail="invalid credentials")
        approved = _approved_by_default(ctx)
        token, session = ctx.sessions.create(
            user.username, ip=ip, approved=approved, controller=user.can_control and approved
        )
        ctx.db.audit("login_ok", actor=user.username, detail=ip)
        response = JSONResponse(
            {"ok": True, "approved": approved, "jti": session.jti,
             "redirect": safe_next(body.next)}
        )
        set_session_cookie(response, token, request)
        return response

    @app.post("/api/logout")
    def api_logout(request: Request) -> Response:
        session = session_from_request(ctx, request)
        if session is not None:
            ctx.sessions.revoke(session.jti)
            ctx.db.audit("logout", actor=session.username)
        response = JSONResponse({"ok": True})
        clear_session_cookie(response)
        return response

    @app.get("/")
    def viewer(request: Request) -> Response:
        if session_from_request(ctx, request) is None:
            return RedirectResponse("/login?next=/", status_code=303)
        return FileResponse(VIEWER_PAGE)

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        token = websocket.cookies.get(COOKIE_NAME)
        session = ctx.sessions.verify(token) if token else None
        origin = websocket.headers.get("origin", "")
        host = websocket.headers.get("host", "")
        origin_ok = bool(origin) and origin_host(origin) == host_only(host)
        if session is None or not session.approved or not origin_ok:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        await hub.add(session.jti, websocket)
        watcher = asyncio.create_task(_watch_expiry(ctx, hub, websocket, token, session.jti))
        # Streaming/input handling is added in T17-T19.
        await websocket.send_json({"type": "hello", "jti": session.jti})
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                kind = message.get("type") if isinstance(message, dict) else None
                if kind == "ping":
                    await websocket.send_json({"type": "pong"})  # never extends idle (D6)
                elif kind in ("activity", "still_here"):
                    ctx.sessions.touch(session.jti)
                    await websocket.send_json({"type": "pong"})
        except (RuntimeError, WebSocketDisconnect):
            pass
        finally:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
            await hub.remove(session.jti, websocket)

    return app


async def _watch_expiry(
    ctx: AppContext, hub: SessionHub, ws: WebSocket, token: str, jti: str
) -> None:
    """Warn 60 s before idle expiry, then close and revoke (D6)."""
    while True:
        await asyncio.sleep(EXPIRY_CHECK_SECONDS)
        stored = ctx.sessions.get(jti)
        if stored is not None and ctx.sessions.seconds_until_idle_expiry(stored) <= 0:
            ctx.sessions.revoke(jti)
            ctx.db.audit("session_expired", actor=stored.username, detail="idle")
            await hub.close_jti(jti)
            return
        session = ctx.sessions.verify(token)
        if session is None:
            await hub.close_jti(jti)
            return
        remaining = ctx.sessions.seconds_until_idle_expiry(session)
        if remaining <= 60:
            await ws.send_json({"type": "expiring", "seconds": max(0, int(remaining))})


async def _sweeper(ctx: AppContext, hub: SessionHub) -> None:
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        for expired in ctx.sessions.sweep():
            await hub.close_jti(expired.jti)
            ctx.db.audit("session_expired", actor=expired.username, detail="idle or absolute")


# --- admin app (D9) --------------------------------------------------------
def create_admin_app(ctx: AppContext) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    allowed_hosts = {
        f"localhost:{ctx.admin_port}",
        f"127.0.0.1:{ctx.admin_port}",
    }
    allowed_origins = {f"http://{h}" for h in allowed_hosts}
    allowed_origins |= {f"https://{h}" for h in allowed_hosts}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in allowed_hosts:
            return _apply_security_headers(
                JSONResponse({"detail": "bad host"}, status_code=403)
            )
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.headers.get("x-rl-admin") != "1":
                return _apply_security_headers(
                    JSONResponse({"detail": "missing X-RL-Admin"}, status_code=403)
                )
            origin = request.headers.get("origin")
            if not origin or origin not in allowed_origins:
                return _apply_security_headers(
                    JSONResponse({"detail": "bad origin"}, status_code=403)
                )
        return _apply_security_headers(await call_next(request))

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "admin": True}

    @app.get("/")
    def admin_page() -> Response:
        return FileResponse(ADMIN_PAGE)

    return app


# --- lifecycle -------------------------------------------------------------
def find_free_port(start: int, host: str = "127.0.0.1", tries: int = 50) -> int:
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
            except OSError:
                continue
            return port
    raise OSError(f"no free port in {start}..{start + tries - 1}")


class QuietServer(uvicorn.Server):
    """Two servers share one process; neither may steal the signal handlers."""

    def capture_signals(self):
        import contextlib

        return contextlib.nullcontext()
