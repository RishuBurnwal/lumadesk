"""HTTP/WebSocket server skeleton: public + admin listeners (D1, D2, D7, D8, D9)."""

from __future__ import annotations

import asyncio
import contextlib
import csv
import hashlib
import io
import ipaddress
import json
import shutil
import socket
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.websockets import WebSocketDisconnect

from . import auth, input_ctl, rtc, terminal, transfers
from .config import SETTINGS_SPEC
from .db import Database
from .sessions import Session, SessionManager

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
COOKIE_NAME = "rl_session"
EXPIRY_CHECK_SECONDS = 1.0
SWEEP_SECONDS = 5.0
PRUNE_SECONDS = 3600.0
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


class LinkHub:
    """Text chat and WebRTC signalling between the host console and viewers (T23).

    Host sockets come from the localhost admin app, viewer sockets from the public app;
    the server only relays, so no audio ever passes through it. Each viewer is identified by its
    session id (jti) so the host can keep one peer connection per viewer and target its answers.
    """

    MAX_TEXT = 2000
    MAX_SDP = 200_000
    MAX_CANDIDATE = 4000
    MAX_CLIPBOARD = 200_000

    def __init__(self) -> None:
        self._hosts: set[WebSocket] = set()
        self._viewers: dict[str, set[WebSocket]] = {}
        self._names: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def add(self, role: str, ws: WebSocket, conn_id: str = "", name: str = "") -> None:
        async with self._lock:
            if role == "host":
                self._hosts.add(ws)
            else:
                self._viewers.setdefault(conn_id, set()).add(ws)
                if name:
                    self._names[conn_id] = name

    async def remove(self, role: str, ws: WebSocket, conn_id: str = "") -> None:
        async with self._lock:
            if role == "host":
                self._hosts.discard(ws)
                return
            conns = self._viewers.get(conn_id)
            if conns is not None:
                conns.discard(ws)
                if not conns:
                    self._viewers.pop(conn_id, None)
                    self._names.pop(conn_id, None)

    def viewer_count(self) -> int:
        return sum(len(sockets) for sockets in self._viewers.values())

    def viewer_ids(self) -> list[str]:
        return sorted(self._viewers)

    def viewers_info(self) -> list[dict[str, str]]:
        return [{"id": jti, "name": self._names.get(jti, "client")}
                for jti in self.viewer_ids()]

    def host_online(self) -> bool:
        return bool(self._hosts)

    @staticmethod
    async def _send(targets: set[WebSocket], payload: dict) -> None:
        for ws in list(targets):
            with contextlib.suppress(RuntimeError):
                await ws.send_json(payload)

    async def chat(self, role: str, actor: str, text: str, user: str = "") -> None:
        everyone = set(self._hosts)
        for sockets in self._viewers.values():
            everyone |= sockets
        await self._send(everyone, {"type": "chat", "from": role, "actor": actor,
                                    "user": user, "text": text})

    async def signal(self, role: str, payload: dict, conn_id: str = "", target: str = "") -> None:
        """Relay a signalling message.

        Viewer -> host: delivered to the host console, tagged with the viewer's id.
        Host -> viewer: delivered only to `target` (one viewer); without a target the message is
        broadcast to every viewer, which keeps the single-viewer case simple.
        """
        if role == "viewer":
            message = {**payload, "from": conn_id}
            await self._send(self._hosts, message)
            return
        if target and target in self._viewers:
            await self._send(self._viewers[target], payload)
            return
        everyone: set[WebSocket] = set()
        for sockets in self._viewers.values():
            everyone |= sockets
        await self._send(everyone, payload)

    async def clipboard(self, role: str, text: str, conn_id: str = "", target: str = "") -> None:
        """Relay clipboard text: viewer -> host console, or host -> one/all viewers."""
        if role == "viewer":
            await self._send(self._hosts, {"type": "clipboard", "from": conn_id, "text": text})
            return
        payload = {"type": "clipboard", "from": "host", "text": text}
        if target and target in self._viewers:
            await self._send(self._viewers[target], payload)
            return
        everyone: set[WebSocket] = set()
        for sockets in self._viewers.values():
            everyone |= sockets
        await self._send(everyone, payload)

    def close_viewer(self, conn_id: str) -> None:
        """Drop the sockets of a viewer that vanished, so counts stay honest."""
        self._viewers.pop(conn_id, None)

    async def presence(self) -> None:
        await self._send(self._hosts, {
            "type": "peer",
            "viewers": self.viewer_count(),
            "viewer_ids": self.viewer_ids(),
            "viewers_info": self.viewers_info(),
        })
        await self._send(set().union(*self._viewers.values()) if self._viewers else set(),
                         {"type": "host", "online": self.host_online()})


def validate_chat(message: dict) -> str:
    text = message.get("text")
    if not isinstance(text, str):
        raise ValueError("chat text must be a string")
    text = text.strip()
    if not text:
        raise ValueError("chat text is empty")
    if len(text) > LinkHub.MAX_TEXT:
        raise ValueError(f"chat text is longer than {LinkHub.MAX_TEXT} characters")
    return text


def validate_clipboard(message: dict) -> str:
    text = message.get("text")
    if not isinstance(text, str):
        raise ValueError("clipboard text must be a string")
    if len(text) > LinkHub.MAX_CLIPBOARD:
        raise ValueError("clipboard text is too large")
    return text


MAX_DISPLAY_NAME = 40


def clean_display_name(value: object) -> str:
    """A viewer-chosen label the host sees; never trusted as HTML, capped and printable."""
    if not isinstance(value, str):
        return "client"
    text = "".join(ch for ch in value if ch.isprintable()).strip()
    return text[:MAX_DISPLAY_NAME] or "client"


def validate_rtc(message: dict) -> dict:
    kind = message.get("kind")
    if kind in ("offer", "answer"):
        sdp = message.get("sdp")
        if not isinstance(sdp, str) or not sdp:
            raise ValueError("rtc offer/answer needs an sdp string")
        if len(sdp) > LinkHub.MAX_SDP:
            raise ValueError("rtc sdp is too large")
        return {"type": "rtc", "kind": kind, "sdp": sdp}
    if kind == "candidate":
        candidate = message.get("candidate")
        if candidate is not None:
            if not isinstance(candidate, dict):
                raise ValueError("rtc candidate must be an object or null")
            if len(json.dumps(candidate)) > LinkHub.MAX_CANDIDATE:
                raise ValueError("rtc candidate is too large")
        return {"type": "rtc", "kind": "candidate", "candidate": candidate}
    raise ValueError("rtc kind must be offer, answer or candidate")


@dataclass
class AppContext:
    db: Database
    sessions: SessionManager
    throttle: auth.LoginThrottle
    public_port: int
    admin_port: int
    secure_cookie: bool = False
    hub: SessionHub | None = None  # shared with the admin app so revoke can close sockets
    engine: object | None = None  # capture.CaptureEngine when this platform can stream
    input_ctl: object | None = None  # input_ctl.InputController
    link: LinkHub | None = None  # shared host<->viewer chat/audio relay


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
    display_name: str = ""


class UserBody(BaseModel):
    username: str
    password: str
    can_control: bool = True
    can_shell: bool = False


class PasswordBody(BaseModel):
    password: str


LOGIN_PAGE = WEB_DIR / "login.html"
VIEWER_PAGE = WEB_DIR / "viewer.html"
ADMIN_PAGE = WEB_DIR / "admin.html"


def _approved_by_default(ctx: AppContext) -> bool:
    settings = ctx.db.settings()
    return bool(settings["unattended"]) or not bool(settings["require_approval"])


# --- security headers (D9) -------------------------------------------------
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' blob:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=(), display-capture=()",
}

# WebSocket abuse limits (a viewer sends mouse moves ~30/s + keys, so this is generous).
WS_MAX_MESSAGES_PER_SECOND = 400
WS_MAX_PER_IP = 6


def _apply_security_headers(response: Response, request: Request | None = None) -> Response:
    for name, value in SECURITY_HEADERS.items():
        response.headers[name] = value
    if request is not None and is_https(request):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# --- public app (D1) -------------------------------------------------------
def create_public_app(ctx: AppContext) -> FastAPI:
    hub = ctx.hub if ctx.hub is not None else SessionHub()
    ctx.hub = hub
    link = ctx.link if ctx.link is not None else LinkHub()
    ctx.link = link
    viewer_count = 0
    viewer_lock = asyncio.Lock()
    ws_ip_counts: dict[str, int] = {}
    ws_ip_lock = asyncio.Lock()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        ctx.db.prune_audit(int(ctx.db.get_setting("log_retention_days")))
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
        return _apply_security_headers(await call_next(request), request)

    if (WEB_DIR / "static").is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
    if (WEB_DIR / "vendor").is_dir():
        app.mount("/vendor", StaticFiles(directory=WEB_DIR / "vendor"), name="vendor")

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
            user.username, ip=ip, approved=approved, controller=user.can_control and approved,
            display_name=clean_display_name(body.display_name),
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

    @app.get("/api/session")
    def session_status(request: Request) -> Response:
        """Lets the viewer page tell 'waiting for approval' apart from 'signed out'."""
        session = session_from_request(ctx, request)
        if session is None:
            return JSONResponse({"detail": "no session"}, status_code=401)
        username = session.username
        user = auth.get_user(ctx.db, username)
        shell_enabled = bool(int(ctx.db.get_setting("shell_enabled")))
        return JSONResponse({
            "username": username,
            "display_name": session.display_name,
            "approved": session.approved,
            "controller": session.controller,
            "can_shell": bool(user.can_shell) if user is not None else False,
            "shell_enabled": shell_enabled,
            "shells": terminal.available_shells() if shell_enabled else [],
        })

    @app.post("/api/files")
    async def upload_file(request: Request) -> Response:
        """A viewer sends a file to the host. Raw body + X-File-Name (no multipart dependency)."""
        session = session_from_request(ctx, request)
        if session is None:
            return JSONResponse({"detail": "no session"}, status_code=401)
        return await _store_stream(ctx, request, "viewer", session.username)

    @app.get("/api/files")
    def list_files(request: Request) -> Response:
        session = session_from_request(ctx, request)
        if session is None:
            return JSONResponse({"detail": "no session"}, status_code=401)
        return JSONResponse({"files": transfers.list_transfers(ctx.db.path.parent, "host")})

    @app.get("/api/files/{transfer_id}")
    def download_file(transfer_id: str, request: Request) -> Response:
        session = session_from_request(ctx, request)
        if session is None:
            return JSONResponse({"detail": "no session"}, status_code=401)
        found = transfers.load_transfer(ctx.db.path.parent, transfer_id, "host")
        if found is None:
            return JSONResponse({"detail": "not found"}, status_code=404)
        meta, path = found
        return FileResponse(path, filename=meta.get("name", "file"),
                            media_type=meta.get("content_type", "application/octet-stream"))

    @app.get("/api/rtc-config")
    def rtc_config(request: Request) -> Response:
        """ICE servers for the audio link; only a signed-in viewer may read them (TURN creds)."""
        if session_from_request(ctx, request) is None:
            return JSONResponse({"detail": "no session"}, status_code=401)
        return JSONResponse({"iceServers": rtc.ice_servers()})

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        nonlocal viewer_count
        token = websocket.cookies.get(COOKIE_NAME)
        session = ctx.sessions.verify(token) if token else None
        origin = websocket.headers.get("origin", "")
        host = websocket.headers.get("host", "")
        origin_ok = bool(origin) and origin_host(origin) == host_only(host)
        if session is None or not session.approved or not origin_ok:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        max_viewers = int(ctx.db.get_setting("max_viewers"))
        async with viewer_lock:
            if viewer_count >= max_viewers:
                await websocket.send_json(
                    {"type": "full", "message": f"only {max_viewers} viewer(s) allowed"}
                )
                await websocket.close(code=1013)
                return
            viewer_count += 1
            if ctx.engine is not None:
                ctx.engine.set_viewers(viewer_count)

        socket_ip = client_ip(websocket)
        async with ws_ip_lock:
            if ws_ip_counts.get(socket_ip, 0) >= WS_MAX_PER_IP:
                await websocket.close(code=1013, reason="too many connections")
                return
            ws_ip_counts[socket_ip] = ws_ip_counts.get(socket_ip, 0) + 1

        await hub.add(session.jti, websocket)
        # hello goes out before the frame pump starts, so the client always sees it first
        await websocket.send_json({"type": "hello", "jti": session.jti})
        paused = {"value": False}
        watcher = asyncio.create_task(_watch_expiry(ctx, hub, websocket, token, session.jti))
        pump = (
            asyncio.create_task(_pump_frames(ctx, websocket, paused))
            if ctx.engine is not None else None
        )
        try:
            if ctx.engine is None:
                await websocket.send_json({
                    "type": "no_capture",
                    "message": "screen sharing is not available on this platform",
                })
            await link.add("viewer", websocket, session.jti, session.display_name)
            await link.presence()
            shell: dict[str, terminal.TerminalSession | None] = {"session": None}
            rate_start = time.monotonic()
            rate_count = 0
            while True:
                rate_count += 1
                if rate_count > WS_MAX_MESSAGES_PER_SECOND:
                    now = time.monotonic()
                    if now - rate_start < 1.0:
                        ctx.db.audit("ws_rate_limited", actor=session.username, detail=socket_ip)
                        await websocket.close(code=1008, reason="rate limited")
                        break
                    rate_start = now
                    rate_count = 1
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
                elif kind == "stream":
                    # A hidden tab tells us to stop encoding/sending frames (CPU saving).
                    paused["value"] = bool(message.get("paused"))
                elif kind in ("mouse", "wheel", "key", "combo"):
                    await _handle_input(ctx, websocket, session, message)
                elif kind in ("chat", "rtc", "clipboard"):
                    await _handle_link(ctx, websocket, "viewer", session.display_name, message,
                                       conn_id=session.jti, user=session.username)
                elif kind == "shell_open":
                    await _shell_open(ctx, websocket, session, message, shell)
                elif kind == "shell_input":
                    if shell["session"] is not None:
                        shell["session"].write_b64(str(message.get("data", "")))
                elif kind == "shell_resize":
                    if shell["session"] is not None:
                        shell["session"].resize(message.get("rows", 30), message.get("cols", 100))
                elif kind == "shell_close":
                    _shell_close(shell)
        except (RuntimeError, WebSocketDisconnect):
            pass
        finally:
            _shell_close(shell)
            for task in (watcher, pump):
                if task is not None:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            await hub.remove(session.jti, websocket)
            if ctx.link is not None:
                await ctx.link.remove("viewer", websocket, session.jti)
                await ctx.link.presence()
            async with viewer_lock:
                viewer_count -= 1
                if ctx.engine is not None:
                    ctx.engine.set_viewers(viewer_count)
            async with ws_ip_lock:
                remaining = ws_ip_counts.get(socket_ip, 1) - 1
                if remaining > 0:
                    ws_ip_counts[socket_ip] = remaining
                else:
                    ws_ip_counts.pop(socket_ip, None)

    return app


async def _handle_input(
    ctx: AppContext, ws: WebSocket, session: Session, message: dict
) -> None:
    """D15/D16: only the approved controller may inject, and only view+control is on."""
    if not session.controller or not session.approved or bool(ctx.db.get_setting("view_only")):
        await ws.send_json({"type": "rejected", "reason": "view_only"})
        return
    try:
        action = input_ctl.validate_message(message)
    except ValueError as exc:
        await ws.send_json({"type": "rejected", "reason": "schema", "detail": str(exc)})
        return
    if ctx.input_ctl is None:
        await ws.send_json({"type": "rejected", "reason": "input_unavailable"})
        return
    frame = ctx.engine.latest() if ctx.engine is not None else None
    if frame is None:
        await ws.send_json({"type": "rejected", "reason": "no_frame"})
        return
    try:
        await asyncio.to_thread(ctx.input_ctl.inject, action, frame.monitor)
    except Exception as exc:  # noqa: BLE001 - OS refused the injection
        await ws.send_json({"type": "rejected", "reason": "inject_failed", "detail": str(exc)})
        return
    ctx.sessions.touch(session.jti)


async def _handle_link(
    ctx: AppContext, ws: WebSocket, role: str, actor: str, message: dict, conn_id: str = "",
    target: str = "", user: str = "",
) -> None:
    """Relay chat text and WebRTC signalling; both sides only ever see validated data."""
    if ctx.link is None:
        await ws.send_json({"type": "rejected", "reason": "link_unavailable"})
        return
    if message.get("type") == "chat":
        try:
            text = validate_chat(message)
        except ValueError as exc:
            await ws.send_json({"type": "rejected", "reason": "chat", "detail": str(exc)})
            return
        await ctx.link.chat(role, actor, text, user=user)
        return
    if message.get("type") == "clipboard":
        try:
            text = validate_clipboard(message)
        except ValueError as exc:
            await ws.send_json({"type": "rejected", "reason": "clipboard", "detail": str(exc)})
            return
        await ctx.link.clipboard(role, text, conn_id=conn_id, target=target)
        return
    try:
        payload = validate_rtc(message)
    except ValueError as exc:
        await ws.send_json({"type": "rejected", "reason": "rtc", "detail": str(exc)})
        return
    await ctx.link.signal(role, payload, conn_id=conn_id, target=target)


def _shell_allowed(ctx: AppContext, session: Session) -> bool:
    """Terminal access needs: host setting on, the user's can_shell permission, approval+control."""
    if not (session.approved and session.controller):
        return False
    user = auth.get_user(ctx.db, session.username)
    if user is None or not user.can_shell:
        return False
    return bool(int(ctx.db.get_setting("shell_enabled")))


async def _safe_send(ws: WebSocket, payload: dict) -> None:
    with contextlib.suppress(RuntimeError, WebSocketDisconnect):
        await ws.send_json(payload)


def _shell_close(shell: dict) -> None:
    term = shell.get("session")
    shell["session"] = None
    if term is not None:
        term.close()


async def _shell_open(
    ctx: AppContext, ws: WebSocket, session: Session, message: dict, shell: dict
) -> None:
    """Spawn a whitelisted shell for this viewer (D17); one per connection."""
    if not _shell_allowed(ctx, session):
        await ws.send_json({"type": "shell_error", "reason": "terminal_not_allowed"})
        return
    _shell_close(shell)
    name = message.get("shell") or terminal.default_shell() or ""
    admin = message.get("admin", False)
    if not isinstance(admin, bool):
        await ws.send_json({"type": "shell_error", "reason": "admin must be a boolean"})
        return
    loop = asyncio.get_running_loop()

    def on_output(data: bytes) -> None:
        payload = {"type": "shell_data", "data": terminal.encode_output(data)}
        loop.call_soon_threadsafe(lambda p=payload: asyncio.create_task(_safe_send(ws, p)))

    def on_exit() -> None:
        loop.call_soon_threadsafe(
            lambda: asyncio.create_task(_safe_send(ws, {"type": "shell_exit"}))
        )

    try:
        term = terminal.TerminalSession(str(name), on_output=on_output, on_exit=on_exit,
                                        admin=admin)
    except ValueError as exc:
        await ws.send_json({"type": "shell_error", "reason": str(exc),
                            "shells": terminal.available_shells()})
        return
    try:
        await asyncio.to_thread(term.start)
    except Exception as exc:  # noqa: BLE001 - the PTY refused to start
        await ws.send_json({"type": "shell_error", "reason": f"spawn_failed: {exc}"})
        return
    shell["session"] = term
    ctx.db.audit("shell_opened", actor=session.username,
                 detail=f"{name} ({'admin' if admin else 'user'})")
    await ws.send_json({
        "type": "shell_started",
        "shell": name,
        "admin": admin,
        "shells": terminal.available_shells(),
        "note": terminal.shell_platform_note(admin),
    })


async def _store_stream(
    ctx: AppContext, request: Request, direction: str, uploader: str
) -> Response:
    """Save the raw request body as a transfer, capped at MAX_BYTES, with a SHA256."""
    name = transfers.safe_name(request.headers.get("x-file-name", "file"))
    data_dir = ctx.db.path.parent
    transfer_id = transfers.new_id()
    folder = transfers.transfer_dir(data_dir, transfer_id)
    folder.mkdir(parents=True)
    target = folder / "data"
    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as out:
            async for chunk in request.stream():
                if not chunk:
                    continue
                size += len(chunk)
                if size > transfers.MAX_BYTES:
                    raise _FileTooLarge
                digest.update(chunk)
                out.write(chunk)
    except _FileTooLarge:
        shutil.rmtree(folder, ignore_errors=True)
        return JSONResponse({"detail": "file too large"}, status_code=413)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    meta = {
        "name": name,
        "size": size,
        "sha256": digest.hexdigest(),
        "direction": direction,
        "uploader": uploader,
        "created": time.time(),
        "content_type": request.headers.get("content-type", "application/octet-stream"),
    }
    transfers.write_meta(folder, meta)
    ctx.db.audit("file_upload", actor=uploader, detail=f"{name} {size}b {direction}")
    meta["id"] = transfer_id
    return JSONResponse(meta)


class _FileTooLarge(Exception):
    pass


async def _pump_frames(
    ctx: AppContext, ws: WebSocket, paused: dict[str, bool] | None = None
) -> None:
    """Send every new frame as header JSON + binary JPEG; latest frame wins.

    Sending the latest frame (never a queue) bounds memory even for a slow client: while a send
    is in flight the capture thread simply overwrites the single buffer.
    """
    last_seq = -1
    while True:
        if paused is not None and paused.get("value"):
            await asyncio.sleep(0.1)
            continue
        frame = ctx.engine.latest() if ctx.engine is not None else None
        if frame is not None and frame.seq != last_seq:
            last_seq = frame.seq
            started = time.perf_counter()
            await ws.send_json(frame.header())
            await ws.send_bytes(frame.jpeg)
            note = getattr(ctx.engine, "note_send", None)
            if note is not None:
                note((time.perf_counter() - started) * 1000)
        await asyncio.sleep(0.02)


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
    next_prune = time.monotonic() + PRUNE_SECONDS
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        for expired in ctx.sessions.sweep():
            await hub.close_jti(expired.jti)
            ctx.db.audit("session_expired", actor=expired.username, detail="idle or absolute")
        if time.monotonic() >= next_prune:
            ctx.db.prune_audit(int(ctx.db.get_setting("log_retention_days")))
            next_prune = time.monotonic() + PRUNE_SECONDS


# --- admin app (D9) --------------------------------------------------------
def create_admin_app(ctx: AppContext) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    link = ctx.link if ctx.link is not None else LinkHub()
    ctx.link = link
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
                JSONResponse({"detail": "bad host"}, status_code=403), request
            )
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.headers.get("x-rl-admin") != "1":
                return _apply_security_headers(
                    JSONResponse({"detail": "missing X-RL-Admin"}, status_code=403), request
                )
            origin = request.headers.get("origin")
            if not origin or origin not in allowed_origins:
                return _apply_security_headers(
                    JSONResponse({"detail": "bad origin"}, status_code=403), request
                )
        return _apply_security_headers(await call_next(request), request)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "admin": True}

    if (WEB_DIR / "static").is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
    if (WEB_DIR / "vendor").is_dir():
        app.mount("/vendor", StaticFiles(directory=WEB_DIR / "vendor"), name="vendor")

    @app.get("/")
    def admin_page() -> Response:
        return FileResponse(ADMIN_PAGE)

    @app.get("/api/rtc-config")
    def rtc_config() -> Response:
        return JSONResponse({"iceServers": rtc.ice_servers()})

    @app.websocket("/ws/host")
    async def ws_host(websocket: WebSocket) -> None:
        """Local host console: chat + WebRTC signalling partner for the viewer."""
        host = websocket.headers.get("host", "")
        origin = websocket.headers.get("origin", "")
        if host not in allowed_hosts or not origin or origin_host(origin) != host_only(host):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        await link.add("host", websocket)
        try:
            await websocket.send_json({"type": "hello", "role": "host"})
            await link.presence()
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(message, dict) and message.get("type") in (
                    "chat", "rtc", "clipboard",
                ):
                    target = message.get("to") if isinstance(message.get("to"), str) else ""
                    await _handle_link(ctx, websocket, "host", "host", message, target=target)
        except (RuntimeError, WebSocketDisconnect):
            pass
        finally:
            await link.remove("host", websocket)
            await link.presence()

    # --- settings ---------------------------------------------------------
    @app.get("/api/settings")
    def get_settings() -> Response:
        spec = {
            name: {"default": s.default, "lo": s.lo, "hi": s.hi, "kind": s.kind}
            for name, s in SETTINGS_SPEC.items()
        }
        return JSONResponse({"settings": ctx.db.settings(), "spec": spec})

    @app.put("/api/settings")
    def update_settings(values: dict[str, object]) -> Response:
        unknown = sorted(set(values) - set(SETTINGS_SPEC))
        if unknown:
            return JSONResponse({"detail": f"unknown setting(s): {', '.join(unknown)}"},
                                status_code=400)
        try:
            clean = ctx.db.update_settings(values)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=400)
        ctx.db.audit("settings_changed", detail=json.dumps(values, sort_keys=True))
        return JSONResponse({"settings": clean})

    # --- users ------------------------------------------------------------
    @app.get("/api/users")
    def list_users() -> Response:
        rows = ctx.db.query(
            "SELECT id, username, can_control, can_shell, created_at FROM users ORDER BY id"
        )
        return JSONResponse({"users": [dict(r) for r in rows]})

    @app.post("/api/users")
    async def add_user(body: UserBody) -> Response:
        try:
            await asyncio.to_thread(
                auth.create_user, ctx.db, body.username, body.password,
                can_control=body.can_control, can_shell=body.can_shell,
            )
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=400)
        except Exception as exc:  # sqlite UNIQUE violation
            return JSONResponse({"detail": f"cannot create user: {exc}"}, status_code=409)
        ctx.db.audit("user_created", actor=body.username)
        return JSONResponse({"ok": True}, status_code=201)

    @app.post("/api/users/{username}/password")
    async def reset_password(username: str, body: PasswordBody) -> Response:
        if auth.get_user(ctx.db, username) is None:
            return JSONResponse({"detail": "no such user"}, status_code=404)
        try:
            hashed = await auth.hash_password_async(body.password)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=400)
        ctx.db.execute("UPDATE users SET password_hash = ? WHERE username = ?", (hashed, username))
        ctx.sessions.revoke_user(username)
        ctx.db.audit("password_reset", actor=username)
        return JSONResponse({"ok": True})

    @app.delete("/api/users/{username}")
    def delete_user(username: str) -> Response:
        if auth.get_user(ctx.db, username) is None:
            return JSONResponse({"detail": "no such user"}, status_code=404)
        count = ctx.db.query("SELECT COUNT(*) AS n FROM users")[0]["n"]
        if count <= 1:
            return JSONResponse({"detail": "cannot delete the last user"}, status_code=400)
        ctx.sessions.revoke_user(username)
        ctx.db.execute("DELETE FROM users WHERE username = ?", (username,))
        ctx.db.audit("user_deleted", actor=username)
        return JSONResponse({"ok": True})

    # --- sessions ---------------------------------------------------------
    @app.get("/api/sessions")
    def list_sessions() -> Response:
        now = time.time()
        sessions = []
        for s in ctx.sessions.list_all():
            idle_left = ctx.sessions.seconds_until_idle_expiry(s)
            sessions.append({
                "jti": s.jti,
                "username": s.username,
                "display_name": s.display_name,
                "ip": s.ip,
                "approved": s.approved,
                "controller": s.controller,
                "created_at": s.created_at,
                "last_activity": s.last_activity,
                "expires_at": s.expires_at,
                "idle_left": max(0, int(idle_left)),
                "active": idle_left > 0 and s.expires_at > now,
            })
        return JSONResponse({"sessions": sessions})

    @app.post("/api/files")
    async def upload_file(request: Request) -> Response:
        """The host sends a file to the viewers. Raw body + X-File-Name."""
        return await _store_stream(ctx, request, "host", "host")

    @app.get("/api/files")
    def list_files() -> Response:
        return JSONResponse({"files": transfers.list_transfers(ctx.db.path.parent, "viewer")})

    @app.get("/api/files/{transfer_id}")
    def download_file(transfer_id: str) -> Response:
        found = transfers.load_transfer(ctx.db.path.parent, transfer_id, "viewer")
        if found is None:
            return JSONResponse({"detail": "not found"}, status_code=404)
        meta, path = found
        return FileResponse(path, filename=meta.get("name", "file"),
                            media_type=meta.get("content_type", "application/octet-stream"))

    @app.get("/api/stats")
    def stats() -> Response:
        """Runtime counters for debugging and monitoring (fps, viewers, link state)."""
        data: dict[str, object] = {
            "viewers": link.viewer_count(),
            "host_online": link.host_online(),
            "sessions": len(ctx.sessions.list_all()),
        }
        engine = ctx.engine
        if engine is not None and hasattr(engine, "stats"):
            data["capture"] = engine.stats()
        return JSONResponse(data)

    @app.post("/api/sessions/{jti}/approve")
    async def approve_session(jti: str) -> Response:
        """D10: the host approves a pending viewer and decides whether it may control."""
        session = ctx.sessions.get(jti)
        if session is None:
            return JSONResponse({"detail": "no such session"}, status_code=404)
        if session.approved:
            return JSONResponse({"ok": True, "already": True})
        user = auth.get_user(ctx.db, session.username)
        can_control = bool(user and user.can_control)
        ctx.sessions.approve(jti, controller=can_control)
        ctx.db.audit("session_approved", actor=session.username, detail=jti)
        return JSONResponse({"ok": True, "controller": can_control})

    @app.post("/api/sessions/{jti}/revoke")
    async def revoke_session(jti: str) -> Response:
        session = ctx.sessions.get(jti)
        if session is None:
            return JSONResponse({"detail": "no such session"}, status_code=404)
        ctx.sessions.revoke(jti)
        if ctx.hub is not None:
            await ctx.hub.close_jti(jti, reason="revoked by host")
        ctx.db.audit("session_revoked", actor=session.username, detail=jti)
        return JSONResponse({"ok": True})

    @app.post("/api/sessions/disconnect_all")
    async def disconnect_all() -> Response:
        count = 0
        for session in ctx.sessions.list_all():
            ctx.sessions.revoke(session.jti)
            if ctx.hub is not None:
                await ctx.hub.close_jti(session.jti, reason="disconnected by host")
            count += 1
        ctx.db.audit("disconnect_all", detail=str(count))
        return JSONResponse({"ok": True, "revoked": count})

    # --- audit log (D21) --------------------------------------------------
    @app.get("/api/audit")
    def audit_log(limit: int = 100, event: str = "", before_id: int = 0) -> Response:
        limit = max(1, min(limit, 500))
        sql = "SELECT id, ts, event, actor, detail FROM audit_log"
        params: list[object] = []
        where = []
        if event:
            where.append("event = ?")
            params.append(event)
        if before_id:
            where.append("id < ?")
            params.append(before_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = ctx.db.query(sql, tuple(params))
        return JSONResponse({"entries": [dict(r) for r in rows]})

    @app.get("/api/audit/export.csv")
    def audit_export() -> Response:
        rows = ctx.db.query("SELECT id, ts, event, actor, detail FROM audit_log ORDER BY id")
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["id", "time", "event", "actor", "detail"])
        for row in rows:
            writer.writerow([
                row["id"],
                datetime.fromtimestamp(row["ts"], tz=timezone.utc).isoformat(timespec="seconds"),
                row["event"],
                row["actor"],
                row["detail"],
            ])
        return Response(
            buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="lumadesk-audit.csv"'},
        )

    @app.post("/api/audit/prune")
    def audit_prune() -> Response:
        removed = ctx.db.prune_audit(int(ctx.db.get_setting("log_retention_days")))
        ctx.db.audit("audit_pruned", detail=str(removed))
        return JSONResponse({"removed": removed})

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
