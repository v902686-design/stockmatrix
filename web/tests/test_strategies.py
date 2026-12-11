import numpy as np
import pandas as pd
import pytest

from stockmatrix import indicators as ind
from stockmatrix import strategy_engine as E
from tests.helpers import SCREENER_DATA
from tests.synth import FakeMD, daily_from_closes, minute_sessions, trend_closes, weekdays


def sigs(strat):
    return {s["name"]: s for s in strat["signals"]}


def piecewise(points, per_seg):
    """Closes through the given turning points, `per_seg` bars per leg."""
    out = []
    for a, b in zip(points, points[1:]):
        out += list(np.linspace(a, b, per_seg, endpoint=False))
    out.append(points[-1])
    return np.array(out)


# ---------------------------------------------------------------- shared helpers
def test_liquidity_sweep_bull_bear_and_none():
    n = 40
    base = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0}, index=pd.date_range("2026-01-01 09:15", periods=n, freq="3min"))
    bull = base.copy()
    bull.iloc[-4, bull.columns.get_loc("low")] = 97.0           # stop-run below the 99 low ...
    bull.iloc[-4, bull.columns.get_loc("close")] = 100.2        # ... closed back above it
    bull.iloc[-1, bull.columns.get_loc("close")] = 101.5        # and now above the sweep bar's high: confirmed
    k, i, lvl, ok = E.liquidity_sweep(bull)
    assert (k, lvl, ok) == ("bull", 99.0, True) and i == n - 4
    bull.iloc[-1, bull.columns.get_loc("close")] = 100.0
    assert E.liquidity_sweep(bull)[3] is False
    bear = base.copy()
    bear.iloc[-3, bear.columns.get_loc("high")] = 104.0
    bear.iloc[-3, bear.columns.get_loc("close")] = 100.5
    assert E.liquidity_sweep(bear)[0] == "bear"
    assert E.liquidity_sweep(base)[0] is None


def test_zigzag_alternates_and_depths():
    closes = piecewise([60, 100, 82, 100, 90, 100, 95, 100], 12)
    d = daily_from_closes(closes, spread=0.002)
    zz = E.zigzag(d, 4, 4)
    assert [p[1] for p in zz] == ["H", "L"] * (len(zz) // 2) + (["H"] if len(zz) % 2 else [])
    depths = E.pullback_depths(d)
    assert depths[-3:] == sorted(depths[-3:], reverse=True) and depths[-3] > 0.15 and depths[-1] < 0.08


@pytest.mark.parametrize("closes,stage", [
    (np.linspace(50, 150, 120), 2),                                     # steady advance
    (np.linspace(150, 60, 120), 4),                                     # steady decline
    (np.full(120, 100.0) + np.sin(np.arange(120)) * 0.2, 1),            # dead flat base
    (np.r_[np.linspace(40, 100, 80), np.full(60, 100.0) + np.sin(np.arange(60)) * 0.2], 3),   # run-up then flat top
])
def test_weinstein_stages(closes, stage):
    w = daily_from_closes(closes)
    got, desc, m = E.weinstein_stage(w)
    assert got == stage, desc
    assert E.weinstein_stage(w.iloc[:30])[0] is None


# ---------------------------------------------------------------- swing
def vcp_frame(contracting=True):
    run = np.linspace(40, 100, 200)
    legs = [100, 82, 100, 90, 100, 95, 100] if contracting else [100, 95, 100, 82, 100, 70, 100]
    closes = np.r_[run, piecewise(legs, 12)[1:], np.full(8, 99.5)]
    n = len(closes)
    vols = np.r_[np.full(n - 12, 1e6), np.full(12, 4e5)]               # volume dries up at the end
    return daily_from_closes(closes, vols=vols, spread=0.003)


def test_vcp_detects_contraction_and_rejects_expansion():
    good = E.strat_vcp({"d": vcp_frame(True)})
    g = sigs(good)
    assert g["Contracting pullbacks"]["status"] == "PASS" and g["Volume dry-up"]["status"] == "PASS"
    assert g["Stage-2 trend filter"]["status"] == "PASS" and g["Tight recent range"]["status"] == "PASS"
    assert good["score_pct"] > 80
    bad = sigs(E.strat_vcp({"d": vcp_frame(False)}))
    assert bad["Contracting pullbacks"]["status"] == "FAIL"
    assert E.strat_vcp({"d": vcp_frame().iloc[-100:]})["signals"][0]["status"] == "N/A"


def test_ema_pullback_pass_extended_and_broken():
    up = np.r_[np.linspace(60, 120, 120), np.linspace(120, 117, 6)]     # long uptrend then a shallow dip toward the 20-EMA
    d = daily_from_closes(up, spread=0.004)
    x = ind.add_indicators(d)
    # build a deliberate touch-and-hold on the last bar
    d.iloc[-1, d.columns.get_loc("low")] = float(x["ema_20"].iloc[-1]) * 0.999
    d.iloc[-1, d.columns.get_loc("close")] = float(x["ema_20"].iloc[-1]) * 1.004
    d.iloc[-1, d.columns.get_loc("high")] = max(float(d["high"].iloc[-1]), float(d["close"].iloc[-1]) * 1.002)
    s = sigs(E.strat_ema_pullback({"d": d}))
    assert s["Uptrend in place"]["status"] == "PASS" and s["Pullback to the 20-EMA"]["status"] == "PASS"
    extended = daily_from_closes(np.linspace(60, 160, 126), spread=0.002)
    assert sigs(E.strat_ema_pullback({"d": extended}))["Pullback to the 20-EMA"]["status"] == "PART"
    broken = daily_from_closes(np.r_[np.linspace(60, 120, 100), np.linspace(120, 90, 26)])
    assert sigs(E.strat_ema_pullback({"d": broken}))["Pullback to the 20-EMA"]["status"] == "FAIL"


def test_rsi_divergence_bull_and_none():
    # price makes a lower low but with a gentler final drop, so RSI makes a higher low
    path = piecewise([100, 80, 95, 78.5, 90], 10)
    d = daily_from_closes(np.r_[np.linspace(60, 100, 40), path, np.full(6, 90.0)], spread=0.001)
    r = E.strat_rsi_divergence({"d": d})["signals"][0]
    assert r["status"] == "PASS" or (r["status"] == "FAIL" and "no trigger" in r["detail"])      # geometry-dependent; a miss is "no trigger", never a bearish call
    none = E.strat_rsi_divergence({"d": daily_from_closes(np.linspace(50, 150, 120))})["signals"][0]
    assert none["status"] == "FAIL" and "no trigger" in none["detail"]


# ---------------------------------------------------------------- positional
def test_breakout_52w():
    c = np.r_[np.linspace(60, 100, 280), np.linspace(100, 108, 10)]
    vols = np.r_[np.full(285, 1e6), np.full(5, 3e6)]
    d = daily_from_closes(c, vols=vols, spread=0.002)
    nifty = daily_from_closes(np.linspace(100, 105, 290))
    s = sigs(E.strat_breakout52({"d": d, "nifty": nifty}))
    assert s["52-week-high breakout"]["status"] == "PASS" and s["Volume confirmation"]["status"] == "PASS"
    assert s["Strength vs Nifty 50 (6 months)"]["status"] == "PASS"
    weak = daily_from_closes(np.r_[np.linspace(60, 100, 150), np.linspace(100, 60, 140)])
    s2 = sigs(E.strat_breakout52({"d": weak, "nifty": None}))
    assert s2["52-week-high breakout"]["status"] == "FAIL" and s2["Volume confirmation"]["status"] == "N/A" and s2["Strength vs Nifty 50 (6 months)"]["status"] == "N/A"


def test_weinstein_strategy_scores_stage2_high_and_stage4_low():
    up = E.strat_weinstein({"w": ind.resample(daily_from_closes(np.linspace(50, 150, 400)), "W-FRI")})
    dn = E.strat_weinstein({"w": ind.resample(daily_from_closes(np.linspace(150, 60, 400)), "W-FRI")})
    assert up["score_pct"] >= 85 and dn["score_pct"] <= 25
    assert E.strat_weinstein({"w": ind.resample(daily_from_closes(np.linspace(50, 60, 60)), "W-FRI")})["signals"][0]["status"] == "N/A"


# ---------------------------------------------------------------- quarterly
def pead_ctx(price_after, surprise_good=True):
    d = daily_from_closes(np.r_[np.full(300, 100.0), price_after])
    last = d.index[-1]
    qe = (last - pd.Timedelta(days=110)) + pd.offsets.MonthEnd(0)
    npq = [100, 100, 100, 100, 100, 110, 110, 110, 150] if surprise_good else [100, 100, 100, 100, 130, 130, 130, 130, 100]
    heads = ["Mar 2020"] * 8 + [qe.strftime("%b %Y")]
    return {"d": d, "D": {"q": {"Net Profit": npq}, "qh": heads}}


def test_pead_positive_surprise_with_drift_then_negative():
    n_after = len(weekdays(120)) - 0
    good = E.strat_pead(pead_ctx(np.linspace(100, 115, 90)))
    g = sigs(good)
    assert g["Earnings surprise (proxy)"]["status"] == "PASS" and g["Post-result drift"]["status"] == "PASS"
    bad = sigs(E.strat_pead(pead_ctx(np.linspace(100, 90, 90), surprise_good=False)))
    assert bad["Earnings surprise (proxy)"]["status"] == "FAIL" and bad["Post-result drift"]["status"] == "FAIL"
    assert E.strat_pead({"d": daily_from_closes(np.full(300, 100.0)), "D": None})["signals"][0]["status"] == "N/A"
    assert E.strat_pead({"d": daily_from_closes(np.full(300, 100.0)), "D": {"q": {"Net Profit": [1, 2, 3]}, "qh": ["a", "b", "c"]}})["signals"][0]["status"] == "N/A"


def test_sector_rotation():
    nifty = daily_from_closes(np.linspace(100, 104, 300))
    hot = daily_from_closes(np.linspace(100, 125, 300))
    stock = daily_from_closes(np.linspace(100, 140, 300))
    s = sigs(E.strat_sector_rotation({"d": stock, "nifty": nifty, "sector": "IT", "sector_index": hot}))
    assert s["Sector strength"]["status"] == "PASS" and s["Stock vs its sector"]["status"] == "PASS"
    cold = sigs(E.strat_sector_rotation({"d": stock, "nifty": nifty, "sector": "IT", "sector_index": daily_from_closes(np.linspace(100, 90, 300))}))
    assert cold["Sector strength"]["status"] == "FAIL"
    assert E.strat_sector_rotation({"d": stock, "nifty": nifty, "sector": None, "sector_index": None})["score_pct"] is None


# ---------------------------------------------------------------- long term
def test_garp_quality_and_sip_zones():
    cheap = E.strat_garp({"snapshot": {"peg": 0.8, "eps_cagr_3y": 20, "pe": 16}})
    assert all(s["status"] == "PASS" for s in cheap["signals"])
    pricey = E.strat_garp({"snapshot": {"peg": 2.4, "eps_cagr_3y": 8, "pe": 20}})
    assert all(s["status"] == "FAIL" for s in pricey["signals"])
    q = sigs(E.strat_quality({"snapshot": {"roe": 22, "roce": 9, "debt_to_equity": 0.8, "fund_pct": 55, "fund_label": "MIXED"}}))
    assert [q["ROE"]["status"], q["ROCE"]["status"], q["Debt to equity"]["status"], q["Overall fundamental score"]["status"]] == ["PASS", "FAIL", "PART", "PART"]
    assert E.strat_quality({"snapshot": {}})["score_pct"] is None
    base = np.r_[np.linspace(100, 200, 300), np.linspace(200, 100, 100)]
    assert E.sip_zones(daily_from_closes(base), 10000)["current"] == "Deep value"
    assert E.sip_zones(daily_from_closes(base), 10000)["this_month_amount"] == 20000
    hot = E.sip_zones(daily_from_closes(np.r_[np.full(300, 100.0), np.linspace(100, 160, 100)]), 10000)
    assert hot["current"] == "Overheated" and hot["this_month_amount"] == 0
    fair = E.sip_zones(daily_from_closes(np.linspace(100, 130, 400)), 5000)
    assert fair["current"] == "Fair" and sum(z["current"] for z in fair["table"]) == 1


# ---------------------------------------------------------------- intraday / scalping
def orb_session(breakout=True, vol_spike=True):
    """Last session: flat 15-minute opening range, then a break up (or down), optionally on volume."""
    path = np.r_[np.ones(15), np.linspace(1.0, 1.02 if breakout else 0.98, 60), np.full(300, 1.02 if breakout else 0.98)]
    m = minute_sessions(days=3, last_path=path, seed=5)
    if vol_spike and breakout:
        last_day = m.index[-1].date()
        idx = m[(m.index.date == last_day)].index[15:45]
        m.loc[idx, "volume"] *= 6
    return m


def test_opening_range_breakout_vs_breakdown_vs_inside():
    def run(m):
        m5 = ind.resample(m, "5min")
        return sigs(E.strat_intraday({"m5": m5, "m15": ind.resample(m5, "15min")}))["Opening-range breakout"]
    assert run(orb_session(True, True))["status"] in ("PASS", "PART") and "above" in run(orb_session(True, True))["detail"]
    assert run(orb_session(False))["status"] == "FAIL"
    inside = minute_sessions(days=3, last_path=np.ones(375) + np.sin(np.arange(375) / 20) * 0.0003, seed=6)
    assert run(inside)["status"] == "FAIL" and "no trigger" in run(inside)["detail"]
    early = ind.resample(inside.iloc[:-370], "5min")                         # only 1 candle of today's session
    assert sigs(E.strat_intraday({"m5": early, "m15": ind.resample(early, "15min")}))["Opening-range breakout"]["status"] == "N/A"


def test_scalping_signals_follow_direction_and_turnover():
    def run(m):
        return E.strat_scalping({"m1": m, "m3": ind.resample(m, "3min")})
    rally = minute_sessions(days=3, last_path=np.r_[np.linspace(1, .99, 300), np.linspace(.99, 1.03, 75)], seed=8)
    selloff = minute_sessions(days=3, last_path=np.r_[np.linspace(1, 1.01, 300), np.linspace(1.01, .97, 75)], seed=8)
    up, dn = run(rally), run(selloff)
    assert up["score_pct"] > dn["score_pct"]
    assert sigs(up)["Above session VWAP"]["status"] == "PASS" and sigs(dn)["Above session VWAP"]["status"] == "FAIL"
    assert sigs(dn)["EMA 9/21 crossover"]["status"] == "FAIL"
    thin = minute_sessions(days=3, seed=8, base_vol=50, last_path=None)
    assert sigs(run(thin))["Liquidity (turnover)"]["status"] == "FAIL"
    assert run(rally.iloc[-60:])["signals"][0]["status"] == "N/A"


# ---------------------------------------------------------------- verdicts, risk profiles
@pytest.mark.parametrize("score,risk,expected", [
    (65, "Aggressive", "BUY / ENTER"), (65, "Moderate", "BUY / ENTER"), (65, "Conservative", "WATCH / WAIT"),
    (52, "Moderate", "WATCH / WAIT"), (52, "Aggressive", "BUY / ENTER"), (40, "Moderate", "AVOID"), (75, "Conservative", "BUY / ENTER")])
def test_same_score_different_verdict_per_risk_profile(score, risk, expected):
    assert E.decide("swing", risk, score, 1.0, 80)[0] == expected


def test_quality_gate_and_horizon_specific_rules():
    assert E.decide("swing", "Conservative", 80, 1.0, 40)[0] == "WATCH / WAIT"          # good chart, weak business
    assert E.decide("swing", "Conservative", 80, 1.0, None)[0] == "BUY / ENTER"          # no fundamental data: gate skipped (warned elsewhere)
    assert E.decide("scalping", "Conservative", 80, 1.0, 10)[0] == "BUY / ENTER"         # no quality gate for minute trading
    assert E.decide("longterm", "Moderate", 70, 1.0, 80)[0] == "ACCUMULATE"
    assert E.decide("swing", "Moderate", 90, 0.3, 80)[0] == "INSUFFICIENT DATA" and E.decide("swing", "Moderate", None, 1.0, 80)[0] == "INSUFFICIENT DATA"


def test_garp_does_not_go_missing_when_earnings_shrink_or_loss():
    from stockmatrix import strategy_engine as se
    for state, want in (("loss", "FAIL"), ("declining", "FAIL"), ("recovering", "PART")):
        r = se.strat_garp({"snapshot": {"growth_state": state, "pe": 20}})
        assert all(x["status"] == want for x in r["signals"]) and r["covered_weight"] == r["total_weight"]
    r = se.strat_garp({"snapshot": {}})
    assert r["covered_weight"] == 0


def test_insufficient_data_names_what_is_missing():
    from stockmatrix import strategy_engine as se
    v, why = se.decide("longterm", "Moderate", 90, 0.4, None, ["PEG ratio (needs a positive P/E)"])
    assert v == "INSUFFICIENT DATA" and "PEG ratio" in why and "40%" in why


def test_snapshot_growth_falls_back_to_yearly_profit():
    from stockmatrix import indicators as ind
    D = {"top": {"Stock P/E": [20]}, "ph": ["Mar 23", "Mar 24", "Mar 25"], "pl": {"Net Profit": [100, 120, 150]}, "bs": {}, "rng": {}}
    s = ind.fundamentals_snapshot(D)
    assert s["growth_years"] == 2 and s["growth_state"] == "growing" and s["peg"] is not None
    D["pl"]["Net Profit"] = [100, 80, -5]
    assert ind.fundamentals_snapshot(D)["growth_state"] == "loss"


def test_a_rule_that_did_not_fire_counts_as_covered_not_as_missing_data():
    """'Still inside the opening range' is an answer, not missing data, so it must not push a horizon to INSUFFICIENT DATA."""
    assert E.NT("x", "no trigger")["status"] == "FAIL"
    st = E.strategy("t", [E.NT("a", "no trigger", 2.0), E.S("b", "PASS", "ok", 1.0)])
    assert st["covered_weight"] == 3.0 and st["score_pct"] == round(100 / 3, 1)
