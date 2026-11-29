"""Chat + WebRTC signalling relay and host console static files (T23)."""

import json

import pytest
from lumadesk import auth, server
from lumadesk.capture import Frame
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ADMIN = 19002
ADMIN_BASE = f"http://127.0.0.1:{ADMIN}"
ADMIN_WS = f"ws://127.0.0.1:{ADMIN}/ws/host"


class FakeEngine:
    def __init__(self):
        self.frame = Frame(jpeg=b"\xff\xd8\xff\xd9", width=100, height=50,
                           monitor=(0, 0, 100, 50), cursor=(0, 0), seq=1, ts=1.0)

    def latest(self):
        return self.frame

    def set_viewers(self, count):
        pass


@pytest.fixture()
def apps(tmp_path):
    db = open_db(tmp_path / "data")
    ctx = server.AppContext(
        db=db,
        sessions=SessionManager(db, load_or_create_secret(tmp_path / "data")),
        throttle=auth.LoginThrottle(),
        public_port=8765,
        admin_port=ADMIN,
        hub=server.SessionHub(),
        engine=FakeEngine(),
    )
    public = TestClient(server.create_public_app(ctx), base_url="http://testserver")
    admin = TestClient(server.create_admin_app(ctx), base_url=ADMIN_BASE)
    yield ctx, public, admin
    db.close()


def _next_json(ws, want, tries=60):
    """Skip binary frames and unrelated JSON until `want` arrives."""
    for _ in range(tries):
        message = ws.receive()
        if "text" not in message:
            continue
        data = json.loads(message["text"])
        if data.get("type") == want:
            return data
    raise AssertionError(f"no {want} message")


def _viewer_cookie(ctx):
    token, _ = ctx.sessions.create("alice", approved=True, controller=True)
    return f"rl_session={token}"


def _host_headers():
    return {"origin": ADMIN_BASE}


def test_chat_and_offers_reach_the_host_console(apps):
    ctx, public, admin = apps
    cookie = _viewer_cookie(ctx)
    with admin.websocket_connect(ADMIN_WS, headers=_host_headers()) as host:
        host.receive_json()  # hello
        _next_json(host, "peer")
        with public.websocket_connect(
            "/ws", headers={"origin": "http://testserver", "cookie": cookie}
        ) as viewer:
            _next_json(viewer, "hello")
            peer = _next_json(host, "peer")
            assert peer["viewers"] == 1
            viewer.send_text(json.dumps({"type": "chat", "text": " hello host "}))
            chat = _next_json(host, "chat")
            assert chat == {"type": "chat", "from": "viewer", "actor": "alice",
                            "text": "hello host"}
            assert _next_json(viewer, "chat")["text"] == "hello host"

            viewer.send_text(json.dumps({"type": "rtc", "kind": "offer", "sdp": "v=0 offer"}))
            offer = _next_json(host, "rtc")
            assert offer["kind"] == "offer" and offer["sdp"] == "v=0 offer"

            host.send_text(json.dumps({"type": "rtc", "kind": "answer", "sdp": "v=0 answer"}))
            answer = _next_json(viewer, "rtc")
            assert answer["kind"] == "answer" and answer["sdp"] == "v=0 answer"

            host.send_text(json.dumps({"type": "chat", "text": "hi viewer"}))
            assert _next_json(viewer, "chat")["from"] == "host"
        _next_json(host, "peer")


def test_invalid_chat_and_rtc_are_rejected(apps):
    ctx, public, admin = apps
    cookie = _viewer_cookie(ctx)
    with public.websocket_connect(
        "/ws", headers={"origin": "http://testserver", "cookie": cookie}
    ) as viewer:
        _next_json(viewer, "hello")
        viewer.send_text(json.dumps({"type": "chat", "text": "   "}))
        assert _next_json(viewer, "rejected")["reason"] == "chat"
        viewer.send_text(json.dumps({"type": "chat", "text": "x" * 2001}))
        assert _next_json(viewer, "rejected")["reason"] == "chat"
        viewer.send_text(json.dumps({"type": "rtc", "kind": "candidate",
                                     "candidate": {"v": "x" * 5000}}))
        assert _next_json(viewer, "rejected")["reason"] == "rtc"
        viewer.send_text(json.dumps({"type": "rtc", "kind": "hack"}))
        assert _next_json(viewer, "rejected")["reason"] == "rtc"


def test_admin_static_files_are_served(apps):
    _, _, admin = apps
    css = admin.get("/static/style.css")
    js = admin.get("/static/admin.js")
    link = admin.get("/static/link.js")
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert link.status_code == 200


def test_host_socket_rejects_foreign_origin(apps):
    _, _, admin = apps
    with pytest.raises(WebSocketDisconnect):
        with admin.websocket_connect(ADMIN_WS, headers={"origin": "http://evil.test"}) as ws:
            ws.receive_json()


def test_host_socket_rejects_foreign_host_header(apps):
    _, _, admin = apps
    with pytest.raises(WebSocketDisconnect):
        with admin.websocket_connect(
            ADMIN_WS, headers={**_host_headers(), "host": "evil:19002"}
        ) as ws:
            ws.receive_json()
