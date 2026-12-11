import threading
import time

import pytest

from stockmatrix.cache import Cache


def test_ttl_and_stale():
    c = Cache(":memory:")
    c.set("a", {"x": 1}, ttl=0.2)
    assert c.get("a") == {"x": 1}
    time.sleep(0.3)
    assert c.get("a") is None
    v, age = c.get_stale("a")
    assert v == {"x": 1} and age >= 0.3


def test_single_flight_runs_once():
    c, calls = Cache(":memory:"), []

    def slow():
        calls.append(1)
        time.sleep(0.3)
        return {"v": 42}
    out = []
    ts = [threading.Thread(target=lambda: out.append(c.get_or_compute("k", 60, slow)[0])) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(calls) == 1 and out == [{"v": 42}] * 20


def test_error_not_cached_and_stale_served():
    c = Cache(":memory:")

    def boom():
        raise RuntimeError("source down")
    with pytest.raises(RuntimeError):
        c.get_or_compute("k", 60, boom)
    assert c.get("k") is None                                  # failure was not cached
    c.set("k", {"old": True}, ttl=0.01)
    time.sleep(0.05)
    v, meta = c.get_or_compute("k", 60, boom)                  # expired + refresh fails -> last good value
    assert v == {"old": True} and meta["stale_age"] is not None


def test_systemexit_propagates_to_all_waiters():
    c = Cache(":memory:")

    def bad():
        time.sleep(0.2)
        raise SystemExit("No price data")
    res = []

    def run():
        try:
            c.get_or_compute("k", 60, bad)
        except BaseException as e:
            res.append(type(e).__name__)
    ts = [threading.Thread(target=run) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(res) == 5
