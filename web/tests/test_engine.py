import json

import numpy as np
import pytest

from stockmatrix import strategy_engine as E
from stockmatrix.marketdata import DataUnavailable
from tests.synth import FakeMD, daily_from_closes, fund_bundle, minute_sessions, trend_closes


@pytest.mark.parametrize("h", list(E.HORIZONS))
@pytest.mark.parametrize("risk", list(E.RISK_PROFILES))
def test_every_horizon_and_risk_profile_runs_and_is_json_safe(h, risk):
    r = E.run("TEST", h, risk, FakeMD(), fund_bundle(), sip_amount=10000)
    json.dumps(r)
    assert r["horizon"] == h and r["risk_profile"] == risk and r["strategies"] and r["zones"]["entries"]
    assert r["verdict"] in ("BUY / ENTER", "ACCUMULATE", "WATCH / WAIT", "AVOID", "INSUFFICIENT DATA")
    assert r["score_pct"] is None or 0 <= r["score_pct"] <= 100
    assert (r["sip"] is not None) == (h == "longterm")
    assert r["chart"] and r["as_of"]


def test_unknown_inputs_rejected():
    with pytest.raises(ValueError):
        E.run("X", "yearly", "Moderate", FakeMD())
    with pytest.raises(ValueError):
        E.run("X", "swing", "YOLO", FakeMD())


def test_strong_uptrend_scores_above_downtrend_and_risk_changes_verdict():
    up = FakeMD(daily=daily_from_closes(trend_closes(1500, 0.0012, 0.006, seed=1), seed=1))
    dn = FakeMD(daily=daily_from_closes(trend_closes(1500, -0.0012, 0.006, seed=1), seed=1))
    fb = fund_bundle()
    ru, rd = E.run("T", "positional", "Moderate", up, fb), E.run("T", "positional", "Moderate", dn, fb)
    assert ru["score_pct"] > rd["score_pct"] + 30 and rd["verdict"] == "AVOID"
    aggressive, conservative = (E.run("T", "positional", r, up, fb) for r in ("Aggressive", "Conservative"))
    assert aggressive["suggested_max_position_pct"] >= conservative["suggested_max_position_pct"]


def test_position_size_scales_with_profile_and_horizon_and_only_when_buying():
    md, fb = FakeMD(daily=daily_from_closes(trend_closes(2000, 0.0012, 0.006, seed=1), seed=1)), fund_bundle()
    a, c = E.run("T", "positional", "Aggressive", md, fb), E.run("T", "positional", "Conservative", md, fb)
    if a["verdict"] == "BUY / ENTER":
        assert a["suggested_max_position_pct"] == E.RISK_PROFILES["Aggressive"]["base_position_pct"] * E.HORIZONS["positional"]["size"]
    avoid = E.run("T", "positional", "Moderate", FakeMD(daily=daily_from_closes(trend_closes(1500, -0.0012, 0.006, seed=1), seed=1)), fb)
    assert avoid["suggested_max_position_pct"] == 0.0


def test_conservative_warned_off_minute_trading_and_missing_fundamentals_flagged():
    r = E.run("T", "scalping", "Conservative", FakeMD())
    assert any("Conservative" in w for w in r["warnings"])
    r2 = E.run("T", "longterm", "Conservative", FakeMD(), None)
    assert any("Fundamental data was unavailable" in w for w in r2["warnings"])


def test_insufficient_history_never_fakes_a_verdict():
    short = FakeMD(daily=daily_from_closes(trend_closes(120)))
    r = E.run("T", "swing", "Moderate", short, fund_bundle())
    assert r["verdict"] == "INSUFFICIENT DATA" and r["zones"]["entries"]


def test_minute_horizons_report_missing_upstox_clearly():
    class NoMinutes(FakeMD):
        def intraday(self, *a, **k):
            raise DataUnavailable("Scalping and intraday strategies need minute candles, which come from Upstox only.")
    with pytest.raises(DataUnavailable, match="minute candles"):
        E.run("T", "scalping", "Moderate", NoMinutes())


def test_yahoo_fallback_flag_surfaces_a_warning():
    d = daily_from_closes(trend_closes(1500))
    d.attrs["open_is_approximate"] = True
    w = E.run("T", "swing", "Moderate", FakeMD(daily=d), fund_bundle())["warnings"]
    assert any("opening prices are approximated" in x for x in w) and not any("Yahoo" in x or "Upstox" in x for x in w)


def test_quarterly_uses_sector_when_available():
    from stockmatrix.marketdata import sector_for
    assert sector_for("Software | IT - Software") == "IT" and sector_for("Private Sector Bank") == "Banks" and sector_for("Gibberish Co") is None
    D = dict(__import__("tests.helpers", fromlist=["SCREENER_DATA"]).SCREENER_DATA, cls_text="Computers - Software")
    hot = daily_from_closes(np.linspace(100, 130, 800))
    r = E.run("T", "quarterly", "Moderate", FakeMD(sector=hot), {"res": fund_bundle()["res"], "D": D})
    assert r["sector"] == "IT"
    names = {s["name"]: s for st in r["strategies"] for s in st["signals"]}
    assert names["Sector strength"]["status"] in ("PASS", "PART", "FAIL")
