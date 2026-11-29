"""Repo update: URL parsing, hash comparison, path safety and the y/N gate."""

import io
import zipfile

import pytest
from lumadesk import updater


def _zip(files: dict[str, bytes], top: str = "lumadesk-main") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, data in files.items():
            zf.writestr(f"{top}/{name}", data)
    return buffer.getvalue()


@pytest.mark.parametrize("url", [
    "https://github.com/owner/repo",
    "https://github.com/owner/repo.git",
    "https://github.com/owner/repo/",
    "git@github.com:owner/repo.git",
])
def test_parse_repo_variants(url):
    assert updater.parse_repo(url) == ("owner", "repo", "main")


def test_parse_repo_branch():
    assert updater.parse_repo("https://github.com/o/r/tree/dev") == ("o", "r", "dev")


@pytest.mark.parametrize("url", ["", "not a url", "https://gitlab.com/o/r"])
def test_parse_repo_rejects(url):
    with pytest.raises(ValueError):
        updater.parse_repo(url)


def test_product_files_keeps_only_product_paths():
    archive = _zip({
        "main.py": b"print(1)",
        "lumadesk/x.py": b"X = 1",
        "web/index.html": b"<html>",
        "docs/mindmap.md": b"# map",
        "README.md": b"readme",
        "tests/test_x.py": b"skip",
        "memory/evidence/a.txt": b"skip",
        ".venv/pyvenv.cfg": b"skip",
        "lumadesk/__pycache__/x.pyc": b"skip",
    })
    files = updater.product_files(archive)
    assert set(files) == {"main.py", "lumadesk/x.py", "web/index.html",
                          "docs/mindmap.md", "README.md"}


def test_compare_detects_added_same_and_changed(tmp_path):
    (tmp_path / "main.py").write_bytes(b"same")
    (tmp_path / "lumadesk").mkdir()
    (tmp_path / "lumadesk" / "old.py").write_bytes(b"local")
    files = {"main.py": b"same", "lumadesk/old.py": b"remote", "web/new.js": b"new"}
    result = updater.compare(tmp_path, files)
    assert result.added == ["web/new.js"]
    assert result.changed == ["lumadesk/old.py"]
    assert result.unchanged == 1
    assert result.total_changes == 2


def test_compare_ignores_crlf_checkout_differences(tmp_path):
    (tmp_path / "main.py").write_bytes(b"line one\r\nline two\r\n")
    result = updater.compare(tmp_path, {"main.py": b"line one\nline two\n"})
    assert result.total_changes == 0
    assert result.unchanged == 1


def test_compare_still_sees_real_binary_changes(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "shot.png").write_bytes(b"\x89PNG\r\n\x00local")
    result = updater.compare(tmp_path, {"docs/shot.png": b"\x89PNG\r\n\x00remote"})
    assert result.changed == ["docs/shot.png"]


def test_apply_writes_selected_files_and_refuses_escape(tmp_path):
    files = {"main.py": b"new", "lumadesk/x.py": b"x"}
    written = updater.apply(tmp_path, files, ["main.py", "../evil.txt"])
    assert written == ["main.py"]
    assert (tmp_path / "main.py").read_bytes() == b"new"
    assert not (tmp_path.parent / "evil.txt").exists()


def test_check_and_update_cancelled_writes_nothing(tmp_path):
    archive = _zip({"main.py": b"remote"})
    ok, detail = updater.check_and_update(tmp_path, "https://github.com/o/r",
                                         confirm=lambda result: False,
                                         fetch=lambda *a, **k: archive)
    assert ok is False and "cancelled" in detail
    assert not (tmp_path / "main.py").exists()


def test_check_and_update_applies_after_yes(tmp_path):
    archive = _zip({"main.py": b"remote", "lumadesk/x.py": b"x"})
    seen = {}

    def confirm(result):
        seen["added"] = result.added
        return True

    ok, detail = updater.check_and_update(tmp_path, "https://github.com/o/r", confirm=confirm,
                                         fetch=lambda *a, **k: archive)
    assert ok is True and "updated 2 file" in detail
    assert seen["added"] == ["lumadesk/x.py", "main.py"] or set(seen["added"]) == {
        "lumadesk/x.py", "main.py"}
    assert (tmp_path / "main.py").read_bytes() == b"remote"


def test_check_and_update_up_to_date(tmp_path):
    (tmp_path / "main.py").write_bytes(b"remote")
    archive = _zip({"main.py": b"remote"})
    ok, detail = updater.check_and_update(tmp_path, "https://github.com/o/r",
                                         confirm=lambda result: pytest.fail("asked"),
                                         fetch=lambda *a, **k: archive)
    assert ok is True and "already up to date" in detail