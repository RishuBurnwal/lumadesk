"""Capture/encode pipeline tests (T17): platform guards, scaling, threading, idle CPU."""

import io
import os
import time

import pytest
from lumadesk import capture
from PIL import Image


def _solid(width, height, b=30, g=60, r=90):
    return bytes([b, g, r, 255]) * (width * height)


def test_detect_platform_matrix():
    assert capture.detect_platform(os_name="nt").capture is True
    mac = capture.detect_platform(os_name="darwin")
    assert mac.capture is True and "Screen Recording" in mac.message
    x11 = capture.detect_platform(os_name="posix", env={"DISPLAY": ":0"})
    assert x11.capture is True and x11.backend == "x11"
    wayland = capture.detect_platform(os_name="posix", env={"DISPLAY": ":0",
                                                           "XDG_SESSION_TYPE": "wayland"})
    assert wayland.capture is False and wayland.backend == "wayland"
    headless = capture.detect_platform(os_name="posix", env={})
    assert headless.capture is False and headless.backend == "headless"
    assert capture.detect_platform(os_name="java").capture is False


def test_platform_notice_explains_and_keeps_terminal():
    off = capture.detect_platform(os_name="posix", env={})
    lines = capture.platform_notice(off)
    text = "\n".join(lines)
    assert "DISABLED" in text and "terminal" in text
    assert capture.platform_notice(capture.detect_platform(os_name="nt")) == []


def test_fit_size_keeps_aspect_and_never_upscales():
    assert capture.fit_size(1920, 1080, 1600) == (1600, 900)
    assert capture.fit_size(1280, 720, 1600) == (1280, 720)
    assert capture.fit_size(3840, 2160, 800) == (800, 450)


def test_frame_header_uses_monitor_relative_cursor():
    frame = capture.Frame(jpeg=b"x", width=800, height=450, monitor=(100, 50, 1600, 900),
                          cursor=(300, 150), seq=4, ts=1.5)
    header = frame.header()
    assert header["cursor"] == [200, 100]
    assert header["monitor"] == [100, 50, 1600, 900]
    assert header["type"] == "frame"


class FakeGrabber:
    def __init__(self, width=640, height=360):
        self.width, self.height = width, height
        self.calls = 0
        self.color = 0

    def __call__(self, index):
        self.calls += 1
        self.color += 1  # every frame differs -> nothing is skipped
        return _solid(self.width, self.height, self.color % 250), self.width, self.height, (
            0, 0, self.width, self.height)


def make_engine(settings, grabber, cursor=lambda: (10, 20)):
    return capture.CaptureEngine(
        lambda: settings,
        grabber_factory=lambda: grabber,
        cursor=cursor,
    )


def test_engine_captures_only_with_viewers():
    settings = {"fps": 30, "jpeg_quality": 50, "max_width": 320, "monitor_index": 0}
    grabber = FakeGrabber(640, 360)
    frames = []
    engine = make_engine(settings, grabber)
    engine._on_frame = frames.append
    engine.start()
    try:
        time.sleep(0.3)
        assert engine.stats()["frames"] == 0 and grabber.calls == 0  # idle: no grabs at all
        engine.set_viewers(1)
        time.sleep(0.5)
        stats = engine.stats()
        assert stats["frames"] >= 3
        assert stats["fps"] > 0 and stats["encode_ms"] > 0
        assert frames and frames[-1].jpeg[:2] == b"\xff\xd8"  # JPEG SOI
        assert (frames[-1].width, frames[-1].height) == (320, 180)  # downscaled
        image = Image.open(io.BytesIO(frames[-1].jpeg))
        assert image.size == (320, 180)
        engine.set_viewers(0)
        time.sleep(0.15)  # let the in-flight frame finish
        before = engine.stats()["frames"]
        time.sleep(0.25)
        assert engine.stats()["frames"] == before  # back to idle
    finally:
        engine.stop()


def test_engine_skips_identical_frames():
    settings = {"fps": 30, "jpeg_quality": 40, "max_width": 1600, "monitor_index": 0}
    def same(index):
        return _solid(320, 180), 320, 180, (0, 0, 320, 180)

    engine = make_engine(settings, same)
    engine.start()
    try:
        engine.set_viewers(1)
        time.sleep(0.5)
        stats = engine.stats()
        assert stats["frames"] == 1
        assert stats["skipped"] >= 2
    finally:
        engine.stop()


def test_adapt_drops_fps_then_quality_and_recovers():
    engine = make_engine({"fps": 12, "jpeg_quality": 60, "max_width": 1600},
                         FakeGrabber())
    engine._adapt(1.0, 0.1)  # over budget
    assert engine._scale < 1.0
    engine._scale = capture.MIN_SCALE
    engine._adapt(1.0, 0.1)
    assert engine._quality < 1.0
    for _ in range(200):
        engine._adapt(0.0, 0.1)  # way under budget: climb back
    assert engine._quality == 1.0 and engine._scale == 1.0


def test_note_send_is_a_backpressure_signal():
    engine = make_engine({"fps": 12, "jpeg_quality": 60, "max_width": 1600},
                         FakeGrabber())
    engine.note_send(40.0)
    assert engine.stats()["send_ms"] > 0
    engine.note_send(400.0)
    assert engine.stats()["send_ms"] > 40.0


def test_quality_scale_lowers_the_jpeg_quality():
    engine = make_engine({"fps": 12, "jpeg_quality": 60, "max_width": 1600},
                         FakeGrabber())
    engine._quality = 0.5
    frame = engine._encode(_solid(320, 180), 320, 180, (0, 0, 320, 180),
                           {"jpeg_quality": 60, "max_width": 1600})
    assert frame.quality == 30


@pytest.mark.skipif(os.name != "nt", reason="real screen capture only on Windows")
def test_real_capture_one_second():
    settings = {"fps": 10, "jpeg_quality": 40, "max_width": 800, "monitor_index": 0}
    engine = capture.CaptureEngine(lambda: settings)
    engine.start()
    try:
        engine.set_viewers(1)
        time.sleep(1.2)
        stats = engine.stats()
        latest = engine.latest()
        assert stats["last_error"] == ""
        assert stats["frames"] >= 2 and latest is not None
        assert latest.width <= 800 and latest.jpeg[:2] == b"\xff\xd8"
        assert stats["cpu"] >= 0
    finally:
        engine.stop()
