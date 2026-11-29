"""Fetch the latest project files from a GitHub repo and update the local tree.

The update is hash-verified: every upstream file is compared by SHA256 with the local one, the
menu shows exactly what differs, and nothing is written until the user says yes. Only product
paths are considered (tests, memory and data directories are deliberately ignored).
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
REPO_RE = re.compile(r"github\.com[/:](?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?"
                     r"(?:/tree/(?P<ref>[\w./-]+))?/?$")

# Only these ship as the product. tests/, memory/, .github/ and runtime data are excluded.
ALLOWED_PREFIXES = ("lumadesk/", "web/", "docs/")
ALLOWED_FILES = {
    "main.py", "requirements.txt", "requirements-dev.txt", "pyproject.toml",
    "README.md", "SECURITY.md", "CONTRIBUTING.md", "CHANGELOG.md",
    "CODE_OF_CONDUCT.md", "VENDOR.md", ".gitignore",
}
SKIP_DIRS = {"__pycache__", ".venv", "venv"}


@dataclass
class CompareResult:
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: int = 0

    @property
    def total_changes(self) -> int:
        return len(self.added) + len(self.changed)

    def lines(self) -> list[str]:
        out = [f"  new     : {name}" for name in self.added]
        out += [f"  changed : {name}" for name in self.changed]
        out.append(f"  unchanged: {self.unchanged} file(s)")
        return out


def parse_repo(url: str) -> tuple[str, str, str]:
    """Return (owner, repo, ref); ref defaults to the repo's default branch 'main'."""
    text = (url or "").strip()
    match = REPO_RE.search(text)
    if not match:
        raise ValueError("expected https://github.com/<owner>/<repo>")
    ref = (match.group("ref") or "main").strip("/")
    return match.group("owner"), match.group("repo"), ref


def archive_url(owner: str, repo: str, ref: str) -> str:
    return f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{ref}"


def fetch_archive(
    owner: str, repo: str, ref: str = "main", *, timeout: float = 20.0,
    opener=urllib.request.urlopen,
) -> bytes:
    url = archive_url(owner, repo, ref)
    # https URL built from the validated owner/repo/ref.
    with opener(url, timeout=timeout) as response:  # nosec B310
        chunks: list[bytes] = []
        size = 0
        while True:
            chunk = response.read(64 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_ARCHIVE_BYTES:
                raise ValueError("repository archive is too large")
            chunks.append(chunk)
    return b"".join(chunks)


def _safe_relative(name: str) -> str | None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        return None
    if any(part in SKIP_DIRS for part in path.parts):
        return None
    return path.as_posix()


def product_files(archive: bytes) -> dict[str, bytes]:
    """Read the product files out of a GitHub archive, dropping the top-level folder."""
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = PurePosixPath(info.filename).parts
            if len(parts) < 2:
                continue
            relative = _safe_relative(PurePosixPath(*parts[1:]).as_posix())
            if relative is None:
                continue
            if relative in ALLOWED_FILES or relative.startswith(ALLOWED_PREFIXES):
                files[relative] = zf.read(info)
    if not files:
        raise ValueError("no product files found in the archive")
    return files


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(data: bytes) -> bytes:
    """Text compares equal across LF/CRLF checkouts; binaries stay byte-exact."""
    if b"\x00" in data[:8192]:
        return data
    return data.replace(b"\r\n", b"\n")


def compare(root: Path | str, files: dict[str, bytes]) -> CompareResult:
    root = Path(root)
    result = CompareResult()
    for name, data in sorted(files.items()):
        local = root / name
        if not local.is_file():
            result.added.append(name)
            continue
        try:
            current = local.read_bytes()
        except OSError:
            result.changed.append(name)
            continue
        if _sha256(_canonical(current)) == _sha256(_canonical(data)):
            result.unchanged += 1
        else:
            result.changed.append(name)
    return result


def apply(root: Path | str, files: dict[str, bytes], names: list[str]) -> list[str]:
    """Write the selected files atomically; refuses any path outside the project root."""
    root = Path(root).resolve()
    written: list[str] = []
    for name in names:
        if name not in files:
            continue
        relative = _safe_relative(name)
        if relative is None:
            continue
        target = (root / relative).resolve()
        if root not in target.parents:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".update-tmp")
        tmp.write_bytes(files[relative])
        os.replace(tmp, target)
        written.append(relative)
    return written


def check_and_update(
    root: Path | str, url: str, *, confirm, fetch=fetch_archive,
) -> tuple[bool, str]:
    """Fetch, compare, ask `confirm(result)` and apply every difference when approved."""
    try:
        owner, repo, ref = parse_repo(url)
        archive = fetch(owner, repo, ref)
        files = product_files(archive)
    except (ValueError, OSError) as exc:
        return False, f"could not fetch: {exc}"
    result = compare(root, files)
    if result.total_changes == 0:
        return True, f"already up to date ({result.unchanged} files match {owner}/{repo}@{ref})"
    if not confirm(result):
        return False, "update cancelled; nothing was written"
    written = apply(root, files, result.added + result.changed)
    return True, f"updated {len(written)} file(s) from {owner}/{repo}@{ref}: " + \
        ", ".join(written[:8]) + ("..." if len(written) > 8 else "")