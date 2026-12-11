from datetime import datetime

import numpy as np

from stockmatrix import core, rsrank, strategy_engine as E
from tests.helpers import candles
from tests.synth import FakeMD, daily_from_closes, fund_bundle, trend_closes


class Cache:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v, ttl=None):
        self.d[k] = v


def test_returns_need_a_year_and_skip_the_last_month_for_the_long_window():
    assert rsrank.returns(daily_from_closes(trend_closes(200))) is None
    c = np.full(300, 100.0)
    c[-1] = 130.0
    r = rsrank.returns(daily_from_closes(c))
    assert r["r3"] == 30.0 and r["r6"] == 30.0 and r["r12"] == 0.0        # the jump on the last day is inside 3M/6M but excluded from 12M-ex-1M


def test_ratings_rank_strongest_highest_and_need_enough_stocks():
    rets = {f"S{i}": {"r3": i, "r6": i, "r12": i} for i in range(100)}
    out = rsrank.ratings(rets)
    assert out["S99"]["rating"] > out["S50"]["rating"] > out["S0"]["rating"] >= 1 and out["S99"]["rating"] <= 99 and out["S0"]["n"] == 100
    assert rsrank.ratings({k: rets[k] for k in list(rets)[:10]}) == {}       # too few stocks: a rank would mean nothing
    assert rsrank.ratings({**rets, "BAD": {"r3": None, "r6": 1, "r12": 1}})["S99"]["n"] == 100


def test_publish_and_lookup_use_the_saved_scan_records(monkeypatch):
    c = Cache()
    syms = [f"S{i}" for i in range(60)]
    monkeypatch.setattr("stockmatrix.sectorindex.load_index", lambda cache: {"sectors": {"X": [{"symbol": s} for s in syms]}})
    for i, s in enumerate(syms):
        c.set(f"gcrec:{s}", {"v": 2, "rs": {"r3": i, "r6": i, "r12": i}})
    assert rsrank.publish(c)["S59"]["rating"] > rsrank.publish(c)["S1"]["rating"]
    assert rsrank.lookup(c, "s59")["rating"] >= 90 and rsrank.lookup(c, "NOPE") is None


def tech(monkeypatch, rating=None):
    d, nif = candles(300, 0.0006), candles(300, 0.0003, 20000, seed=2)
    monkeypatch.setattr(core, "RS_HOOK", (lambda s: {"rating": rating, "n": 500}) if rating else None)
    return core.technical_from_candles("TEST", "NSE", d, d[-1]["c"], nif, nif[-1]["c"], now=datetime(2026, 11, 15, 12))


def test_technical_score_gains_the_rank_check_only_when_a_rank_exists(monkeypatch):
    names = lambda t: [c["name"] for c in t["checks"]]
    assert "Rank among all scanned stocks" not in names(tech(monkeypatch))
    hi, lo = tech(monkeypatch, 95), tech(monkeypatch, 10)
    row = lambda t: [c for c in t["checks"] if c["name"] == "Rank among all scanned stocks"][0]
    assert row(hi)["got"] == 1.0 and row(lo)["got"] == 0.0 and "95" in row(hi)["value"]
    assert hi["pct"] > lo["pct"]


def test_technical_score_has_a_trend_strength_check(monkeypatch):
    t = tech(monkeypatch)
    adx = [c for c in t["checks"] if c["name"] == "Trend strength (ADX)"]
    assert adx and adx[0]["pillar"] == "Trend" and "ADX" in adx[0]["value"]


def test_cross_note_names_a_recent_golden_cross():
    down_then_up = np.r_[np.linspace(150, 90, 200), np.linspace(90, 170, 100)]
    note = core._cross_note([float(x) for x in down_then_up], 200)
    assert "golden cross" in note and "sessions ago" in note
    assert core._cross_note([float(x) for x in np.linspace(100, 200, 300)], 200) == ""     # no cross in the last 120 sessions


def _run(closes, **kw):
    class MD(FakeMD):
        def daily(self, sym, years):
            return daily_from_closes(closes, seed=3)
    return E.run("T", "swing", "Moderate", MD(), fund_bundle(), **kw)


def test_mean_reversion_appears_only_after_an_oversold_dip_in_an_uptrend():
    flat = _run(np.linspace(100, 300, 300))
    assert "Mean reversion (dip in an uptrend)" not in [s["name"] for s in flat["strategies"]]
    dip = _run(np.r_[np.linspace(100, 300, 295), 288, 276, 266, 258, 264])
    names = [s["name"] for s in dip["strategies"]]
    assert "Mean reversion (dip in an uptrend)" in names
    mr = [s for s in dip["strategies"] if s["name"].startswith("Mean reversion")][0]
    assert {"Dip inside an uptrend", "Oversold", "Recovery candle"} <= {g["name"] for g in mr["signals"]}


def test_downtrend_never_triggers_mean_reversion():
    out = _run(np.linspace(160, 80, 300))
    assert all(not s["name"].startswith("Mean reversion") for s in out["strategies"])


def test_vcp_has_a_squeeze_signal():
    v = [s for s in _run(trend_closes(300, seed=4))["strategies"] if s["name"].startswith("Volatility")][0]
    assert any(g["name"] == "Bollinger squeeze" for g in v["signals"])


def test_breakout_gets_adx_and_rank_signals():
    class MD(FakeMD):
        def daily(self, sym, years):
            return daily_from_closes(trend_closes(400, seed=5), seed=3)
    out = E.run("T", "positional", "Moderate", MD(), fund_bundle(), rs_rank={"rating": 90, "n": 400})
    b = [s for s in out["strategies"] if s["name"] == "52-week-high breakout"][0]
    names = {g["name"]: g for g in b["signals"]}
    assert names["Strength rank among all stocks"]["status"] == "PASS" and "Trend strength (ADX)" in names
    out2 = E.run("T", "positional", "Moderate", MD(), fund_bundle())
    assert "Strength rank among all stocks" not in {g["name"] for s in out2["strategies"] for g in s["signals"]}


from tests.test_api import P, client, env, sign_in  # noqa: E402,F401
from stockmatrix import service  # noqa: E402


def test_screen_rows_and_watchlist_carry_the_rating_for_those_who_see_scores(client):
    c = service.cache()
    c.set("rs:index", {"built": 1, "n": 80, "ratings": {"ABB": {"rating": 91, "n": 80}, "NTPC": {"rating": 42, "n": 80}}}, 3600)
    c.set("gc:index", {"built": 1700000000, "scanned": 100, "tiers": {"large": [{"symbol": "ABB"}, {"symbol": "ZZZ"}], "mid": [], "small": []}}, 3600)
    h = sign_in(client, "boss")
    rows = client.get(f"{P}/screens/golden_cross", headers=h).json()["data"]["tiers"]["large"]
    assert [r["rs"] for r in rows] == [91, None]
    lid = client.get(f"{P}/watchlists", headers=h).json()["lists"][0]["id"]
    client.post(f"{P}/watchlists/{lid}/stocks", json={"symbol": "NTPC"}, headers=h)
    assert client.get(f"{P}/watchlists/{lid}/stocks", headers=h).json()["stocks"][0]["rs"] == 42
    assert client.put(f"{P}/admin/features", json={"id": "market.golden_cross", "role": "standard", "visible": True}, headers=h).status_code == 200
    std = sign_in(client, "asha")
    got = client.get(f"{P}/screens/golden_cross", headers=std)
    assert got.status_code == 200 and all(r.get("rs") is None for r in got.json()["data"]["tiers"]["large"])           # Standard sees no ranking cue
