"""Tests for auth core: async hashing, throttling, timing safety (T10)."""

import asyncio
import time as _time

import pytest
from lumadesk import auth
from lumadesk.db import open_db

GOOD_PASS = "correct-horse-battery"


@pytest.fixture()
def db(tmp_path):
    database = open_db(tmp_path / "data")
    yield database
    database.close()


def test_authenticate_success_and_failure(db):
    auth.create_user(db, "alice", GOOD_PASS)

    user = asyncio.run(auth.authenticate(db, "alice", GOOD_PASS))
    assert user is not None and user.username == "alice"

    assert asyncio.run(auth.authenticate(db, "alice", "wrong-password-1")) is None
    assert asyncio.run(auth.authenticate(db, "nobody", GOOD_PASS)) is None


def test_dummy_hash_costs_similar_time(db):
    auth.create_user(db, "alice", GOOD_PASS)

    def elapsed(username):
        t = _time.perf_counter()
        asyncio.run(auth.authenticate(db, username, "wrong-password-1"))
        return _time.perf_counter() - t

    real = elapsed("alice")
    unknown = elapsed("ghost-user")
    # user enumeration must not show a timing gap (allow 3x + 20ms slack)
    assert unknown < real * 3 + 0.02
    assert unknown > 0.005  # a dummy hash really ran


def test_progressive_delay_values():
    t = auth.LoginThrottle(cap=60)
    key = ("bob", "1.2.3.4")
    assert t.delay_for(key) == 0
    expected = []
    for _ in range(8):
        t.record_failure(key)
        expected.append(t.delay_for(key))
    assert expected == [1, 2, 4, 8, 16, 32, 60, 60]


def test_success_clears_delay():
    t = auth.LoginThrottle()
    key = ("bob", "1.2.3.4")
    t.record_failure(key)
    t.record_failure(key)
    assert t.delay_for(key) == 2
    t.record_success(key)
    assert t.delay_for(key) == 0


def test_global_cap():
    t = auth.LoginThrottle(max_per_minute=3, window=60)
    assert all(t.allow(0.0) for _ in range(3))
    assert t.allow(0.0) is False
    assert t.allow(61.0) is True  # window slid


def test_delay_is_awaited_not_blocking(db):
    auth.create_user(db, "alice", GOOD_PASS)
    throttle = auth.LoginThrottle()
    key = ("alice", "9.9.9.9")
    throttle.record_failure(key)
    throttle.record_failure(key)

    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)

    asyncio.run(auth.authenticate(db, "alice", GOOD_PASS, ip="9.9.9.9",
                                  throttle=throttle, sleep=fake_sleep))
    assert slept == [2.0]


def test_50_parallel_logins_do_not_freeze_event_loop(db):
    auth.create_user(db, "alice", GOOD_PASS)

    async def scenario():
        async def one():
            return await auth.authenticate(db, "alice", "wrong-password-1")

        async def heartbeat():
            gaps = []
            last = _time.perf_counter()
            while not done.is_set():
                await asyncio.sleep(0.01)
                now = _time.perf_counter()
                gaps.append(now - last)
                last = now
            return gaps

        done = asyncio.Event()
        hb = asyncio.create_task(heartbeat())
        t0 = _time.perf_counter()
        results = await asyncio.gather(*(one() for _ in range(50)))
        wall = _time.perf_counter() - t0
        done.set()
        gaps = await hb
        return results, wall, gaps

    results, wall, gaps = asyncio.run(scenario())
    assert all(r is None for r in results)
    max_gap = max(gaps)
    print(f"\n50 parallel logins: wall={wall:.2f}s, heartbeat max gap={max_gap * 1000:.1f}ms")
    # a blocked loop would show a gap near the full wall time
    assert max_gap < 0.25, f"event loop was blocked for {max_gap:.3f}s"
