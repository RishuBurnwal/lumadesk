"""Terminal (PTY) support for the remote session (D17).

A viewer with the `can_shell` permission, while the host has enabled terminal access, can open
ONE shell on the host. Only whitelisted shells are allowed: the viewer sends a name, never a
command line, so nothing here can be turned into arbitrary process execution.

Everything is killed as a process tree on close so no orphan shell survives a session (D6/D17).
"""

from __future__ import annotations

import base64
import os
import shutil

# Launches only the fixed shell whitelist, never a built command.
import subprocess  # nosec B404
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass

import psutil

IS_WINDOWS = os.name == "nt"

# name -> argv. A viewer may only pick a key from this map.
SHELLS: dict[str, list[str]] = {
    "powershell": ["powershell.exe", "-NoLogo", "-NoProfile"],
    "cmd": ["cmd.exe"],
    "bash": ["/bin/bash", "-i"],
    "sh": ["/bin/sh", "-i"],
}

DEFAULT_SIZE = (30, 100)  # rows, cols


def available_shells() -> list[str]:
    """Shells that exist on this machine, in preference order."""
    names = []
    for name, argv in SHELLS.items():
        exe = argv[0]
        if os.path.isabs(exe):
            if os.path.exists(exe):
                names.append(name)
        elif shutil.which(exe):
            names.append(name)
    return names


def default_shell() -> str | None:
    shells = available_shells()
    return shells[0] if shells else None


def argv_for(name: str) -> list[str]:
    if name not in SHELLS:
        raise ValueError("shell not allowed")
    if name not in available_shells():
        raise ValueError("shell not available on this host")
    return list(SHELLS[name])


def encode_output(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


@dataclass
class _WinPty:
    proc: object  # winpty.PtyProcess

    def read(self, size: int) -> bytes:
        text = self.proc.read(size)
        return text.encode("utf-8", "replace")

    def write(self, data: bytes) -> None:
        self.proc.write(data.decode("utf-8", "replace"))

    def resize(self, rows: int, cols: int) -> None:
        self.proc.setwinsize(rows, cols)

    @property
    def pid(self) -> int:
        return int(self.proc.pid)

    def isalive(self) -> bool:
        return bool(self.proc.isalive())

    def terminate(self) -> None:
        self.proc.terminate(force=True)


class TerminalSession:
    """One PTY + its reader thread. Output is handed to `on_output` as bytes."""

    def __init__(self, name: str, on_output: Callable[[bytes], None],
                 on_exit: Callable[[], None] | None = None,
                 size: tuple[int, int] | None = None) -> None:
        self.argv = argv_for(name)
        self.name = name
        self.on_output = on_output
        self.on_exit = on_exit
        rows, cols = size or DEFAULT_SIZE
        self.rows, self.cols = rows, cols
        self.pid = 0
        self._closed = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._master_fd: int | None = None
        self._proc: subprocess.Popen | None = None
        self._win: _WinPty | None = None

    # --- lifecycle --------------------------------------------------------
    def start(self) -> None:
        if IS_WINDOWS:
            from winpty import PtyProcess  # platform-specific import

            proc = PtyProcess.spawn(self.argv, dimensions=(self.rows, self.cols))
            self._win = _WinPty(proc)
            self.pid = self._win.pid
        else:
            import fcntl
            import pty
            import struct
            import termios

            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ,
                        struct.pack("HHHH", self.rows, self.cols, 0, 0))
            # Argv is a whitelisted shell.
            self._proc = subprocess.Popen(  # nosec B603
                self.argv, stdin=slave, stdout=slave, stderr=slave,
                start_new_session=True, close_fds=True,
            )
            os.close(slave)
            self._master_fd = master
            self.pid = self._proc.pid
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read(self, size: int = 4096) -> bytes:
        if self._win is not None:
            return self._win.read(size)
        if self._master_fd is None:  # pragma: no cover - start() sets it on POSIX
            raise EOFError("no pty")
        return os.read(self._master_fd, size)

    def _read_loop(self) -> None:
        while not self._closed:
            try:
                data = self._read()
            except (EOFError, OSError):
                break
            # A dead pty is not fatal.
            except Exception:  # noqa: BLE001
                break
            if not data:
                break
            if not self._closed:
                try:
                    self.on_output(data)
                # A slow socket must not kill us.
                except Exception:  # noqa: BLE001
                    break
        if not self._closed and self.on_exit is not None:
            try:
                self.on_exit()
            except Exception:  # noqa: BLE001  # nosec B110
                pass

    # --- io ---------------------------------------------------------------
    def write(self, data: bytes) -> None:
        if self._closed:
            return
        if self._win is not None:
            self._win.write(data)
        elif self._master_fd is not None:
            os.write(self._master_fd, data)

    def write_b64(self, text: str) -> None:
        try:
            self.write(base64.b64decode(text, validate=True))
        # Ignore malformed input.
        except Exception:  # noqa: BLE001  # nosec B110
            pass

    def resize(self, rows: int, cols: int) -> None:
        rows = max(2, min(200, int(rows)))
        cols = max(2, min(500, int(cols)))
        self.rows, self.cols = rows, cols
        if self._closed:
            return
        try:
            if self._win is not None:
                self._win.resize(rows, cols)
            elif self._master_fd is not None:
                import fcntl
                import struct
                import termios

                fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ,
                            struct.pack("HHHH", rows, cols, 0, 0))
        # Resize is best effort.
        except Exception:  # noqa: BLE001  # nosec B110
            pass

    def alive(self) -> bool:
        if self._closed:
            return False
        if self._win is not None:
            return self._win.isalive()
        return self._proc is not None and self._proc.poll() is None

    # --- shutdown ---------------------------------------------------------
    def _children(self) -> list[psutil.Process]:
        try:
            parent = psutil.Process(self.pid)
        except psutil.Error:
            return []
        try:
            return parent.children(recursive=True)
        except psutil.Error:
            return []

    def close(self) -> list[int]:
        """Kill the shell and every child process; return the pids that were killed."""
        with self._lock:
            if self._closed:
                return []
            self._closed = True
        children = self._children()
        killed = [p.pid for p in children]
        for proc in reversed(children):
            with suppress(Exception):
                proc.terminate()
        with suppress(Exception):
            if self._win is not None:
                self._win.terminate()
            elif self._proc is not None:
                self._proc.terminate()
        # give them a moment, then force
        gone, alive = psutil.wait_procs(children, timeout=2)
        for proc in alive:
            with suppress(Exception):
                proc.kill()
        if self._proc is not None and self._proc.poll() is None:
            with suppress(Exception):
                self._proc.kill()
        if self._master_fd is not None:
            with suppress(Exception):
                os.close(self._master_fd)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1)
        return killed


def shell_platform_note() -> str:
    if IS_WINDOWS:
        return "ConPTY via pywinpty"
    if sys.platform == "darwin":
        return "pty on macOS"
    return "pty on Linux"
