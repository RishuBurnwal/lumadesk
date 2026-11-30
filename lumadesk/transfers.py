"""File transfers between the host console and a viewer (roadmap item).

Files are uploaded to the server over HTTP (not the WebSocket) and stored one directory per
transfer, so a slow or large file never blocks the live link. Each transfer records a SHA256 so
the receiver can verify integrity. The upload size is capped.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024  # 50 MB per file
CHUNK = 64 * 1024
TRANSFERS_DIR = "transfers"
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def transfers_root(data_dir: Path) -> Path:
    root = data_dir / TRANSFERS_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def new_id() -> str:
    return uuid.uuid4().hex


def is_valid_id(transfer_id: str) -> bool:
    return bool(_ID_RE.match(transfer_id or ""))


def safe_name(name: str) -> str:
    """Keep only a display name: no directories, no control characters, bounded length."""
    base = (name or "file").replace("\\", "/").split("/")[-1]
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*').strip()
    return (base or "file")[:200]


def transfer_dir(data_dir: Path, transfer_id: str) -> Path:
    if not is_valid_id(transfer_id):
        raise ValueError("bad transfer id")
    return transfers_root(data_dir) / transfer_id


def write_meta(folder: Path, meta: dict) -> None:
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def read_meta(folder: Path) -> dict | None:
    try:
        return json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def list_transfers(data_dir: Path, direction: str) -> list[dict]:
    """Newest first; only the direction this side is allowed to see."""
    rows = []
    for folder in transfers_root(data_dir).iterdir():
        if not folder.is_dir() or not is_valid_id(folder.name):
            continue
        meta = read_meta(folder)
        if meta is None or meta.get("direction") != direction:
            continue
        meta["id"] = folder.name
        rows.append(meta)
    rows.sort(key=lambda item: item.get("created", 0), reverse=True)
    return rows


def load_transfer(data_dir: Path, transfer_id: str, direction: str) -> tuple[dict, Path] | None:
    if not is_valid_id(transfer_id):
        return None
    folder = transfers_root(data_dir) / transfer_id
    meta = read_meta(folder)
    data = folder / "data"
    if meta is None or meta.get("direction") != direction or not data.is_file():
        return None
    return meta, data


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()