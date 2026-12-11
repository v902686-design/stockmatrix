import numpy as np
import pandas as pd

from stockmatrix import structure as hh
from stockmatrix.cache import Cache


def staircase(steps=6, rise=0.10, pull=0.04, seg=50, pre=240, upvol=1.8, dnvol=1.0, end_dip=0.004, breakout=False, lower_low=False):
    """A long gentle rise, then `steps` up-legs each followed by a pullback shallower than the leg, ending in a shallow dip (or a breakout)."""
    c, v, p = [], [], 100.0
    for _ in range(pre):
        p *= 1.0012; c.append(p); v.append(1.0)
    for s in range(steps):
        up, dn = int(seg * .6), seg - int(seg * .6)
        for _ in range(up):
            p *= 1 + rise / up; c.append(p); v.append(upvol)
        d = pull * (2.2 if (lower_low and s == steps - 1) else 1.0)     # the last pullback breaks the previous higher bottom
        for _ in range(dn):
            p *= 1 - d / dn; c.append(p); v.append(dnvol)
    if breakout:                                                          # straight out of the last pullback, through the previous high, on 3x volume
        for k in range(3):
            p *= 1.015; c.append(p); v.append(upvol * 3.0)
    else:
        for _ in range(30):
            p *= 1 + 0.07 / 30; c.append(p); v.append(upvol)
        for _ in range(6):
            p *= 1 - end_dip / 6; c.append(p); v.append(dnvol)
    c = np.array(c) * (1 + 0.003 * np.sin(np.arange(len(c)) * 1.3))
    idx = pd.bdate_range(end="2026-11-19", periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.006, "low": c * 0.994, "close": c, "volume": np.array(v) * 1e6}, index=idx)


def test_swings_alternate_and_step_up_in_a_staircase():
    sw = hh.swings(staircase())
    kinds = [k for _, k, _ in sw]
    assert all(a != b for a, b in zip(kinds, kinds[1:]))
    highs = [p for _, k, p in sw if k == "H"]
    lows = [p for _, k, p in sw if k == "L"]
    assert highs == sorted(highs) and lows == sorted(lows)


def test_small_wiggles_are_not_swings():
    n = 300
    c = 100 + np.cumsum(np.full(n, 0.2)) + 0.05 * np.sin(np.arange(n))          # a steady climb with tiny noise
    df = pd.DataFrame({"open": c, "high": c + .05, "low": c - .05, "close": c, "volume": 1e6}, index=pd.bdate_range(end="2026-11-19", periods=n))
    assert len(hh.swings(df)) <= 4


def test_a_clean_staircase_with_volume_qualifies():
    m = hh.analyze_df(staircase())
    assert m, "expected the staircase to qualify"
    assert m["h2"] > m["h1"] and m["l2"] > m["l1"] and m["l3"] >= m["l2"]
    assert m["vol_ratio"] > 1 and m["adx"] >= hh.ADX_MIN and m["rsi_min"] >= hh.RSI_FLOOR
    assert 0 < m["risk"] <= hh.MAX_RISK and m["stop"] < m["l2"]
    assert m["stage"] in ("Near H2", "Pullback", "Above H2")
    assert m["weekly"] is True


def test_a_breakout_above_h2_on_volume_is_labelled_and_scores_higher():
    brk = hh.analyze_df(staircase(breakout=True, rise=0.07, pull=0.012))
    base = hh.analyze_df(staircase(rise=0.07, pull=0.012))
    assert brk and brk["stage"] == "Breakout" and brk["brk_since"] is not None and brk["vol_x"] >= hh.VOL_BRK
    assert hh.score(brk) > hh.score(base)


def test_breaking_the_last_higher_bottom_disqualifies():
    assert hh.analyze_df(staircase(lower_low=True)) is None


def test_heavier_volume_on_pullbacks_than_on_rises_disqualifies():
    assert hh.analyze_df(staircase(upvol=1.0, dnvol=1.8)) is None


def test_a_downtrend_or_short_history_is_excluded():
    n = 300
    c = np.linspace(200, 100, n)
    down = pd.DataFrame({"open": c, "high": c * 1.006, "low": c * .994, "close": c, "volume": 1e6}, index=pd.bdate_range(end="2026-11-19", periods=n))
    assert hh.analyze_df(down) is None
    assert hh.analyze_df(staircase().iloc[-100:]) is None


def test_score_is_0_to_100_and_flags_explain_gaps():
    m = hh.analyze_df(staircase())
    assert 0 <= hh.score(m) <= 100
    waiting = {**m, "stage": "Pullback", "brk_since": None}
    assert "no breakout above H2 yet" in hh.flags(waiting)
    assert "wide stop" in hh.flags({**m, "risk": 9.5})


def meta(sym, mcap):
    return {"symbol": sym, "name": sym, "sector": "IT", "mcap": mcap}


def test_tiers_rank_by_conviction_and_apply_the_liquidity_floor():
    base = hh.analyze_df(staircase())
    brk = hh.analyze_df(staircase(breakout=True, rise=0.07, pull=0.012))
    universe = [meta("A", 900_000), meta("B", 800_000), meta("C", 700_000)]
    thin = {**base, "adv_cr": 0.1}
    tiers = hh.build_tiers({"A": base, "B": brk, "C": thin}, universe)
    syms = [r["symbol"] for r in tiers["large"]]
    assert syms == ["B", "A"]                                           # breakout ranks first; the thin stock is excluded
    assert tiers["large"][0]["invalidation"] == brk["stop"] and tiers["large"][0]["risk_pct"] == brk["risk"]


def test_a_fundamental_score_blends_into_conviction():
    base = hh.analyze_df(staircase())
    r = hh.row_for(base, meta("A", 5), "large", fund_pct=100)
    assert r["conviction"] == round(0.7 * hh.score(base) + 30)


def test_publish_reads_the_scan_records(monkeypatch):
    from stockmatrix import sectorindex
    c = Cache(":memory:")
    monkeypatch.setattr(sectorindex, "load_index", lambda cache: {"sectors": {"IT": [meta("AAA", 900_000), meta("BBB", 100)]}})
    c.set("gcrec:AAA", {"v": 2, "hh": hh.analyze_df(staircase())}, 3600)
    c.set("gcrec:BBB", {"v": 2, "hh": None}, 3600)
    out = hh.publish(c)
    assert out["scanned"] == 2 and [r["symbol"] for r in out["tiers"]["large"]] == ["AAA"]
    assert c.get("hh:index")["tiers"]["large"][0]["symbol"] == "AAA"
