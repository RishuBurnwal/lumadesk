"""Viewer streaming tests (T18): frame protocol, viewer limit, no-capture notice."""

import time

import pytest
from lumadesk import auth, capture, server
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

WS_HEADERS = {"origin": "http://testserver"}
SETTINGS = {"fps": 20, "jpeg_quality": 50, "max_width": 320, "monitor_index": 0}


def _solid(width=640, height=360, shade=40):
    return bytes([shade, shade, 90, 255]) * (width * height)


class FakeGrabber:
    def __init__(self):
        self.n = 0

    def __call__(self, index):
        self.n += 1
        return _solid(shade=self.n % 200), 640, 360, (0, 0, 640, 360)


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


def _token(ctx):
    ctx.db.set_setting("unattended", True)
    token, _ = ctx.sessions.create("alice", approved=True)
    return token


def _client(ctx):
    return TestClient(server.create_public_app(ctx), base_url="http://testserver")


def _engine():
    return capture.CaptureEngine(
        lambda: SETTINGS, grabber_factory=lambda: FakeGrabber(), cursor=lambda: (0, 0)
    )


def test_frames_arrive_as_header_then_jpeg(ctx):
    engine = _engine()
    engine.start()
    ctx.engine = engine
    token = _token(ctx)
    try:
        with _client(ctx).websocket_connect(
            "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
        ) as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            header = ws.receive_json()
            while header["type"] != "frame":
                header = ws.receive_json()
            assert header["w"] == 320 and header["h"] == 180
            assert header["kb"] > 0 and header["cursor"] == [0, 0]
            jpeg = ws.receive_bytes()
            assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
            assert engine.viewers == 1
    finally:
        engine.stop()
    time.sleep(0.1)


def test_viewer_limit_closes_extra_viewer(ctx):
    ctx.db.set_setting("max_viewers", 1)
    engine = _engine()
    engine.start()
    ctx.engine = engine
    token = _token(ctx)
    client = _client(ctx)
    try:
        with client.websocket_connect(
            "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
        ) as first:
            first.receive_json()
            with pytest.raises(WebSocketDisconnect) as exc:
                with client.websocket_connect(
                    "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
                ) as second:
                    assert second.receive_json()["type"] == "full"
                    second.receive_json()
            assert exc.value.code == 1013
    finally:
        engine.stop()


def test_no_capture_notice_when_platform_cannot_stream(ctx):
    token = _token(ctx)
    with _client(ctx).websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        assert ws.receive_json()["type"] == "hello"
        msg = ws.receive_json()
        assert msg["type"] == "no_capture" and msg["message"]


def test_slow_client_drops_frames_and_keeps_one_buffer(ctx):
    """T22: a viewer that reads slowly must not build a queue - frames are dropped, not buffered."""
    import asyncio
    import contextlib

    engine = capture.CaptureEngine(
        lambda: {**SETTINGS, "fps": 30},
        grabber_factory=lambda: FakeGrabber(),
        cursor=lambda: (0, 0),
    )
    engine.start()
    engine.set_viewers(1)  # capture only runs while a viewer is attached
    ctx.engine = engine

    class SlowWS:
        def __init__(self):
            self.frames = 0

        async def send_json(self, data):
            pass

        async def send_bytes(self, data):
            self.frames += 1
            await asyncio.sleep(0.4)  # models a client that cannot keep up

    async def scenario():
        ws = SlowWS()
        pump = asyncio.create_task(server._pump_frames(ctx, ws))
        await asyncio.sleep(2.5)
        pump.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pump
        return ws, engine.stats()["frames"]

    try:
        ws, produced = asyncio.run(scenario())
        latest = engine.latest()
    finally:
        engine.stop()

    assert produced > 20
    # far more frames were encoded than sent: the slow client only ever received the latest one
    assert 0 < ws.frames < produced
    # the single-slot buffer holds the newest frame, so memory stays bounded at one frame
    assert latest is not None and latest.seq >= produced - 5


def test_viewer_count_returns_to_zero(ctx):
    engine = _engine()
    engine.start()
    ctx.engine = engine
    token = _token(ctx)
    try:
        with _client(ctx).websocket_connect(
            "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
        ) as ws:
            ws.receive_json()
            assert engine.viewers == 1
        for _ in range(50):
            if engine.viewers == 0:
                break
            time.sleep(0.02)
        assert engine.viewers == 0
    finally:
        engine.stop()
