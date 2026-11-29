"""Clipboard relay and HTTP file transfers between the host console and a viewer."""

import hashlib
import json

import pytest
from lumadesk import server, transfers
from lumadesk.auth import LoginThrottle
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient

ADMIN = 19202
ADMIN_BASE = f"http://127.0.0.1:{ADMIN}"
ADMIN_WS = f"ws://127.0.0.1:{ADMIN}/ws/host"
WS_ORIGIN = "http://testserver"
ADMIN_HEADERS = {"X-RL-Admin": "1", "Origin": ADMIN_BASE}


class FakeEngine:
    def latest(self):
        return None

    def set_viewers(self, count):
        pass


@pytest.fixture()
def apps(tmp_path):
    db = open_db(tmp_path / "data")
    ctx = server.AppContext(
        db=db,
        sessions=SessionManager(db, load_or_create_secret(tmp_path / "data")),
        throttle=LoginThrottle(),
        public_port=8765,
        admin_port=ADMIN,
        hub=server.SessionHub(),
        engine=FakeEngine(),
    )
    public = TestClient(server.create_public_app(ctx), base_url="http://testserver")
    admin = TestClient(server.create_admin_app(ctx), base_url=ADMIN_BASE)
    ctx.db.set_setting("max_viewers", 5)
    yield ctx, public, admin
    db.close()


def _cookie(ctx, approved=True):
    token, _ = ctx.sessions.create("alice", approved=approved, controller=True)
    return f"rl_session={token}"


def _drain(ws, want, tries=40):
    for _ in range(tries):
        message = ws.receive()
        if "text" in message:
            data = json.loads(message["text"])
            if data.get("type") == want:
                return data
    raise AssertionError(f"no {want}")


def test_clipboard_relays_both_ways(apps):
    ctx, public, admin = apps
    with admin.websocket_connect(ADMIN_WS, headers={"origin": ADMIN_BASE}) as host:
        host.receive_json()
        with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                      "cookie": _cookie(ctx)}) as viewer:
            viewer.receive_json()
            viewer.send_text(json.dumps({"type": "clipboard", "text": "from viewer"}))
            assert _drain(host, "clipboard")["text"] == "from viewer"
            host.send_text(json.dumps({"type": "clipboard", "text": "from host"}))
            assert _drain(viewer, "clipboard")["text"] == "from host"


def test_clipboard_rejects_non_string(apps):
    ctx, public, _ = apps
    with public.websocket_connect("/ws", headers={"origin": WS_ORIGIN,
                                                  "cookie": _cookie(ctx)}) as viewer:
        viewer.receive_json()
        viewer.send_text(json.dumps({"type": "clipboard", "text": 123}))
        assert _drain(viewer, "rejected")["reason"] == "clipboard"


def _upload(client, name, data, headers=None):
    return client.post("/api/files", content=data,
                       headers={**(headers or {}), "X-File-Name": name,
                                "Content-Type": "application/octet-stream"})


def test_viewer_upload_then_host_download(apps):
    ctx, public, admin = apps
    data = b"hello from the viewer\n" * 10
    meta = _upload(public, "../secret.txt", data, {"cookie": _cookie(ctx)}).json()
    assert meta["name"] == "secret.txt"  # directory components stripped
    assert meta["size"] == len(data)
    assert meta["sha256"] == hashlib.sha256(data).hexdigest()

    listing = admin.get("/api/files").json()["files"]
    assert [row["id"] for row in listing] == [meta["id"]]

    download = admin.get(f"/api/files/{meta['id']}")
    assert download.status_code == 200 and download.content == data
    assert "secret.txt" in download.headers.get("content-disposition", "")

    # the viewer must not see its own outgoing transfer
    assert public.get("/api/files", headers={"cookie": _cookie(ctx)}).json()["files"] == []


def test_host_upload_then_viewer_download(apps):
    ctx, public, admin = apps
    data = b"a host-provided file\n"
    meta = _upload(admin, "notes.txt", data, ADMIN_HEADERS).json()

    cookie = {"cookie": _cookie(ctx)}
    listing = public.get("/api/files", headers=cookie).json()["files"]
    assert [row["id"] for row in listing] == [meta["id"]]
    download = public.get(f"/api/files/{meta['id']}", headers=cookie)
    assert download.content == data

    # the host must not list its own outgoing file either
    assert all(row["direction"] == "viewer" for row in admin.get("/api/files").json()["files"])


def test_transfer_endpoints_require_auth(apps):
    _, public, admin = apps
    assert public.post("/api/files", content=b"x", headers={"X-File-Name": "x"}).status_code == 401
    assert public.get("/api/files").status_code == 401
    assert public.get("/api/files/" + "a" * 32).status_code == 401
    # admin POST is stopped by the CSRF header check before anything else
    assert admin.post("/api/files", content=b"x").status_code == 403


def test_bad_transfer_id_is_404(apps):
    ctx, public, _ = apps
    for bad in ("not-an-id", "../../etc/passwd", "A" * 32):
        status = public.get(f"/api/files/{bad}", headers={"cookie": _cookie(ctx)}).status_code
        assert status == 404


def test_upload_over_cap_is_413(apps, monkeypatch):
    ctx, public, admin = apps
    monkeypatch.setattr(transfers, "MAX_BYTES", 16)
    resp = _upload(public, "big.bin", b"x" * 64, {"cookie": _cookie(ctx)})
    assert resp.status_code == 413
    # after a rejected upload nothing should have been stored
    assert admin.get("/api/files").json()["files"] == []


def test_meta_has_sha256_for_integrity(apps):
    ctx, public, _ = apps
    payload = b"integrity matters"
    meta = _upload(public, "x.bin", payload, {"cookie": _cookie(ctx)}).json()
    folder = transfers.transfer_dir(ctx.db.path.parent, meta["id"])
    assert transfers.read_meta(folder)["sha256"] == hashlib.sha256(payload).hexdigest()
    assert transfers.sha256_of(folder / "data") == meta["sha256"]