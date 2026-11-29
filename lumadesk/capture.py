"""Screen capture + JPEG encode pipeline (D12-D14, D18).

One worker thread owns the mss instance (created inside the thread). While no viewer is
attached the thread idles, so CPU stays near zero.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import hashlib
import io
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PIL import Image

DEFAULT_MAX_WIDTH = 1600
DEFAULT_QUALITY = 60
DEFAULT_FPS = 12
MIN_SCALE = 0.25
MIN_QUALITY_SCALE = 0.5


@dataclass(frozen=True)
class Platform:
    capture: bool
    backend: str
    message: str = ""  # why capture is off (or a warning when on)


def detect_platform(
    *,
    os_name: str | None = None,
    env: dict[str, str] | None = None,
) -> Platform:
    """Decide whether screen capture/input can work here (D18). Pure and testable."""
    name = (os_name if os_name is not None else os.name).lower()
    env = dict(os.environ if env is None else env)
    if name == "nt":
        return Platform(True, "windows")
    if name == "darwin":
        return Platform(
            True,
            "darwin",
            "macOS needs Screen Recording and Accessibility permission for this app.",
        )
    if name == "posix":
        session = env.get("XDG_SESSION_TYPE", "").lower()
        if session == "wayland":
            return Platform(False, "wayland", "Wayland does not allow screen capture here")
        if not env.get("DISPLAY"):
            return Platform(False, "headless", "no X display found (DISPLAY is unset)")
        return Platform(True, "x11")
    return Platform(False, name or "unknown", "unsupported operating system")


def platform_notice(platform: Platform) -> list[str]:
    """Console lines for the startup banner."""
    if platform.capture and not platform.message:
        return []
    if not platform.capture:
        return [
            "Screen sharing and input are DISABLED on this platform:",
            f"  {platform.message}",
            "  The terminal feature still works. Log in to an X11 session (or Windows) "
            "for full control.",
        ]
    return [f"Note: {platform.message}"]


def fit_size(width: int, height: int, max_width: int) -> tuple[int, int]:
    """Downscale to max_width keeping the aspect ratio; never upscale."""
    if width <= max_width or width <= 0:
        return width, height
    return max_width, max(1, round(height * max_width / width))


def _make_dpi_aware() -> None:
    """D14: call before any capture/input on Windows."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001 - older Windows lacks shcore
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        # DPI awareness is a best effort; older Windows may not expose it.
        except Exception:  # noqa: BLE001  # nosec B110
            pass


@dataclass(frozen=True)
class Frame:
    jpeg: bytes
    width: int
    height: int
    monitor: tuple[int, int, int, int]  # left, top, width, height (physical pixels)
    cursor: tuple[int, int]  # physical screen coordinates
    seq: int
    ts: float
    quality: int = DEFAULT_QUALITY

    def header(self) -> dict[str, Any]:
        left, top, mw, mh = self.monitor
        return {
            "type": "frame",
            "seq": self.seq,
            "w": self.width,
            "h": self.height,
            "mw": mw,
            "mh": mh,
            "monitor": [left, top, mw, mh],
            "cursor": [self.cursor[0] - left, self.cursor[1] - top],
            "q": self.quality,
            "kb": round(len(self.jpeg) / 1024, 1),
            "ts": round(self.ts, 3),
        }


@dataclass
class CaptureStats:
    frames: int = 0
    skipped: int = 0
    grab_ms: float = 0.0
    encode_ms: float = 0.0
    total_ms: float = 0.0
    fps: float = 0.0
    cpu: float = 0.0
    last_error: str = ""


GrabResult = tuple[bytes, int, int, tuple[int, int, int, int]]


def _quick_hash(raw: bytes | bytearray, length: int) -> bytes:
    """Cheap change detector: hash every 32nd byte instead of the full 8 MB frame."""
    return hashlib.blake2b(raw[:length:32], digest_size=16).digest()


def _ema(previous: float, value: float) -> float:
    return value if previous == 0 else previous * 0.8 + value * 0.2


def _default_grabber_factory() -> Callable[[int], GrabResult]:
    import mss

    sct = mss.MSS()

    def grab(index: int) -> GrabResult:
        monitors = sct.monitors
        mon = monitors[min(index + 1, len(monitors) - 1)]
        shot = sct.grab(mon)
        rect = (mon["left"], mon["top"], mon["width"], mon["height"])
        return bytes(shot.raw), shot.width, shot.height, rect

    return grab


def _default_cursor() -> tuple[int, int]:
    try:
        point = ctypes.wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
            return point.x, point.y
    # No cursor position available: report 0,0 instead of failing.
    except Exception:  # noqa: BLE001  # nosec B110
        pass
    return 0, 0


class CaptureEngine:
    """Single capture thread; publishes into a one-slot 'latest frame wins' buffer."""

    def __init__(
        self,
        settings: Callable[[], dict[str, Any]],
        on_frame: Callable[[Frame], None] | None = None,
        *,
        grabber_factory: Callable[[], Callable[..., Any]] | None = None,
        cursor: Callable[[], tuple[int, int]] | None = None,
    ) -> None:
        self._settings = settings
        self._on_frame = on_frame
        self._grabber_factory = grabber_factory or _default_grabber_factory
        self._cursor = cursor or _default_cursor
        self._lock = threading.Lock()
        self._viewers = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._latest: Frame | None = None
        self._last_hash: bytes | None = None
        self._seq = 0
        self._scale = 1.0
        self._quality = 1.0  # <1 lowers the JPEG quality when the link is the bottleneck
        self._send_ms = 0.0
        self._last_encode_ms = 0.0
        self._stats = CaptureStats()

    # --- lifecycle --------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="lumadesk-capture", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        thread = self._thread
        self._thread = None
        if thread is not None:
            thread.join(timeout)

    @property
    def running(self) -> bool:
        return self._thread is not None

    def set_viewers(self, count: int) -> None:
        """0 -> the thread sleeps instead of grabbing (D12)."""
        with self._lock:
            self._viewers = max(0, count)

    def note_send(self, ms: float) -> None:
        """The sender reports how long one frame took to reach a viewer (backpressure signal)."""
        with self._lock:
            self._send_ms = _ema(self._send_ms, ms)

    @property
    def viewers(self) -> int:
        with self._lock:
            return self._viewers

    def latest(self) -> Frame | None:
        with self._lock:
            return self._latest

    def stats(self) -> dict[str, Any]:
        with self._lock:
            s = self._stats
            return {
                "frames": s.frames,
                "skipped": s.skipped,
                "grab_ms": round(s.grab_ms, 2),
                "encode_ms": round(s.encode_ms, 2),
                "total_ms": round(s.total_ms, 2),
                "fps": round(s.fps, 2),
                "cpu": round(s.cpu, 2),
                "scale": round(self._scale, 2),
                "quality_scale": round(self._quality, 2),
                "send_ms": round(self._send_ms, 2),
                "last_error": s.last_error,
            }

    # --- worker -----------------------------------------------------------
    def _run(self) -> None:
        if os.name == "nt":
            _make_dpi_aware()
        try:
            grab = self._grabber_factory()
        except Exception as exc:  # noqa: BLE001 - surfaced in stats
            with self._lock:
                self._stats.last_error = f"capture unavailable: {exc}"
            return

        import psutil

        process = psutil.Process()
        last_ts = 0.0
        fps_ema = 0.0
        last_cpu = 0.0

        while not self._stop.is_set():
            with self._lock:
                viewers = self._viewers
            if viewers <= 0:
                time.sleep(0.05)
                continue

            settings = self._settings()
            started = time.perf_counter()
            try:
                raw, width, height, rect = grab(int(settings.get("monitor_index", 0)))
                grabbed = time.perf_counter()
                digest = _quick_hash(raw, width * height * 4)
                if digest == self._last_hash:
                    with self._lock:
                        self._stats.skipped += 1
                else:
                    self._last_hash = digest
                    frame = self._encode(raw, width, height, rect, settings)
                    with self._lock:
                        self._latest = frame
                        self._stats.frames += 1
                    if self._on_frame is not None:
                        self._on_frame(frame)
            except Exception as exc:  # noqa: BLE001 - keep the thread alive
                with self._lock:
                    self._stats.last_error = f"{type(exc).__name__}: {exc}"
                time.sleep(0.2)
                continue

            elapsed = time.perf_counter() - started
            encode_ms = self._last_encode_ms
            grab_ms = (grabbed - started) * 1000
            budget = 1.0 / max(1.0, float(settings.get("fps", DEFAULT_FPS)) * self._scale)
            # slowest of "produce a frame" and "ship a frame to the viewer"
            with self._lock:
                send_s = self._send_ms / 1000.0
            self._adapt(max(elapsed, send_s), budget)

            now = time.monotonic()
            if last_ts:
                instant = 1.0 / max(1e-6, now - last_ts)
                fps_ema = instant if fps_ema == 0 else fps_ema * 0.9 + instant * 0.1
            last_ts = now
            if now - last_cpu >= 1.0:
                try:
                    last_cpu = process.cpu_percent(interval=None)
                except Exception:  # noqa: BLE001
                    last_cpu = 0.0
            with self._lock:
                self._stats.fps = fps_ema
                self._stats.cpu = last_cpu
                self._stats.total_ms = elapsed * 1000
                self._stats.grab_ms = _ema(self._stats.grab_ms, grab_ms)
                self._stats.encode_ms = _ema(self._stats.encode_ms, encode_ms)
            # re-read the cap: the adaptive scale may have changed it
            target = 1.0 / max(1.0, float(settings.get("fps", DEFAULT_FPS)) * self._scale)
            sleep_for = target - elapsed
            if sleep_for > 0:
                time.sleep(sleep_for)

    def _adapt(self, elapsed: float, budget: float) -> None:
        """Step fps down first, then JPEG quality, when frames miss the budget (D12)."""
        if elapsed > budget:
            if self._scale > MIN_SCALE:
                self._scale = max(MIN_SCALE, self._scale * 0.75)
            elif self._quality > MIN_QUALITY_SCALE:
                self._quality = max(MIN_QUALITY_SCALE, self._quality - 0.1)
        elif elapsed < budget * 0.4:
            if self._quality < 1.0:
                self._quality = min(1.0, self._quality + 0.05)
            else:
                self._scale = min(1.0, self._scale + 0.05)

    def _encode(
        self,
        raw: bytes,
        width: int,
        height: int,
        rect: tuple[int, int, int, int],
        settings: dict[str, Any],
    ) -> Frame:
        started = time.perf_counter()
        image = Image.frombuffer("RGB", (width, height), raw, "raw", "BGRX", 0, 1)
        new_w, new_h = fit_size(width, height, int(settings.get("max_width", DEFAULT_MAX_WIDTH)))
        if (new_w, new_h) != (width, height):
            image = image.resize((new_w, new_h), Image.Resampling.BILINEAR)
        buffer = io.BytesIO()
        base_quality = int(settings.get("jpeg_quality", DEFAULT_QUALITY))
        quality = max(20, round(base_quality * self._quality))
        image.save(buffer, format="JPEG", quality=quality, optimize=False)
        self._seq += 1
        frame = Frame(
            jpeg=buffer.getvalue(),
            width=new_w,
            height=new_h,
            monitor=rect,
            cursor=self._cursor(),
            seq=self._seq,
            ts=time.time(),
            quality=quality,
        )
        self._last_encode_ms = (time.perf_counter() - started) * 1000
        return frame
