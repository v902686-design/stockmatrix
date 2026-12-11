import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


import pytest


@pytest.fixture(autouse=True)
def _isolate_global_state():
    """provider/core keep module-level state (installed Upstox client, price hook, counters). Reset it around every test."""
    from stockmatrix import core, provider
    before_hook, before_client, before_fh = core.PRICE_HOOK, provider._client, core.FUNDAMENTALS_HOOK
    yield
    core.PRICE_HOOK, provider._client, core.FUNDAMENTALS_HOOK = before_hook, before_client, before_fh
    provider.stats.update(upstox=0, fallback=0, last_error=None)


@pytest.fixture(autouse=True)
def _screener_politeness_off(tmp_path, monkeypatch):
    """No real waits between screener.in requests in tests, and pause / P/E-history files in a fresh folder for each test."""
    from stockmatrix import core
    monkeypatch.setattr(core, "SCREENER_GAP", 0.0)
    monkeypatch.setattr(core, "SCREENER_STATE_DIR", str(tmp_path / "screener_state"))
