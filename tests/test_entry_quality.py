"""Entry quality (is today a good place to buy?) and sector-relative strength, on hand-built price paths."""
from datetime import date, datetime, timedelta

from stockmatrix import core
from tests.helpers import candles

END = date(2026, 11, 13)
NOW = datetime(2026, 11, 15, 12)


def path(points, end=END, vol=1e6, vols=None, spread=0.01):
    """Daily bars through piecewise-linear (bar index, price) points; optional per-bar volume overrides {index: volume}."""
    n = points[-1][0] + 1
    closes = []
    for (i0, p0), (i1, p1) in zip(points, points[1:]):
        for i in range(i0, i1):
            closes.append(p0 + (p1 - p0) * (i - i0) / (i1 - i0))
    closes.append(points[-1][1])
    days, d = [], end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()
    vols = vols or {}
    return [{"d": dy, "h": c * (1 + spread), "l": c * (1 - spread), "c": c, "v": vols.get(i, vol)} for i, (dy, c) in enumerate(zip(days, closes))]


def run(daily, **kw):
    nif = candles(len(daily), drift=0.0002, seed=9, end=END)
    return core.technical_from_candles("TEST", "NSE", daily, daily[-1]["c"], nif, nif[-1]["c"], now=NOW, **kw)


def chk(t, name):
    return next(c for c in t["entry"]["checks"] if c["name"] == name)


def test_strong_trend_under_a_twice_tested_ceiling_is_a_poor_entry():
    # rises from 100 to 200, then tags ~200 twice and turns back each time, now mid-range at 188
    d = path([(0, 100), (250, 200), (275, 180), (300, 200), (325, 180), (350, 200), (380, 188)])
    t = run(d)
    e = t["entry"]
    assert e is not None and e["pct"] is not None
    assert chk(t, "Earlier tests of the 52-wk high")["got"] == 0.0              # three visits that turned back
    assert chk(t, "Entry location")["got"] <= 0.5                                # mid-range below the ceiling (here: just under the 200-DMA)
    assert e["level"] == "poor"
    assert e["plan"]["breakout_above"] >= 200


def test_pullback_to_the_50_dma_in_an_uptrend_is_a_good_location():
    d = path([(0, 100), (372, 220), (380, 214)])                    # steady rise, then a short dip that stops just above the 50-DMA
    t = run(d)
    s50 = core.sma([c["c"] for c in d], 50)
    assert s50 < d[-1]["c"] <= s50 + 1.5 * core.atr(d)
    loc = chk(t, "Entry location")
    assert loc["got"] == 1.0 and "50-DMA" in loc["value"]
    assert t["entry"]["plan"]["pullback_zone"][0] == round(s50, 2)
    assert chk(t, "Downside to the exit line (200-DMA)")["got"] is not None


def test_breakout_needs_volume_for_full_credit():
    pts = [(0, 100), (300, 150), (340, 140), (379, 158)]
    quiet = run(path(pts))
    loud = run(path(pts, vols={375: 4e6}))
    assert chk(quiet, "Entry location")["got"] == 0.5 and "not confirmed" in chk(quiet, "Entry location")["value"]
    assert chk(loud, "Entry location")["got"] == 1.0 and "breakout" in chk(loud, "Entry location")["value"]
    assert chk(loud, "Earlier tests of the 52-wk high")["value"] == "cleared"


def test_entry_is_separate_from_the_trend_score():
    d = path([(0, 100), (250, 200), (275, 180), (300, 200), (325, 180), (350, 200), (380, 188)])
    base = run(d)
    assert "entry" in base and base["pct"] == round(sum(p["points"] for p in base["pillars"]) / sum(p["max"] for p in base["pillars"]) * 100)
    assert not any(c["pillar"] == "Entry" for c in base["checks"])               # trend checks are unchanged


def test_poor_entry_changes_the_strong_trend_advice():
    d = path([(0, 100), (250, 200), (275, 180), (300, 200), (325, 180), (350, 200), (380, 188)])
    t = run(d)
    if t["level"] == "strong" and t["entry"]["level"] == "poor":
        assert "poor entry point" in t["advice"] and "Confirm valuation" in t["advice"]


def test_short_history_has_no_entry_score():
    d = path([(0, 100), (80, 120)])
    assert run(d)["entry"] is None


def test_sector_relative_strength_is_scored_when_the_sector_index_is_given():
    d = path([(0, 100), (380, 200)])
    weak_sector = path([(0, 100), (380, 110)])
    t = run(d, sector=weak_sector, sector_name="Nifty India Defence")
    c = next(c for c in t["checks"] if c["name"] == "6M vs Nifty India Defence")
    assert c["pillar"] == "Relative strength" and c["got"] == 1.0
    assert not any("Nifty India Defence" in c["name"] for c in run(d)["checks"])


def test_sector_hook_feeds_analyze_technical(monkeypatch):
    seen = {}

    def hook(ind):
        seen["ind"] = ind
        return None

    monkeypatch.setattr(core, "SECTOR_HOOK", hook)
    monkeypatch.setattr(core, "fetch_yahoo", lambda t: (path([(0, 100), (380, 150)]), {"regularMarketPrice": 150}))
    core.analyze_technical("TEST", "NSE", None, industry="Aerospace & Defence")
    assert seen["ind"] == "Aerospace & Defence"


def test_entry_reaches_the_ui_the_ai_payload_and_the_warnings():
    from stockmatrix import investor, ui
    d = path([(0, 100), (250, 200), (275, 180), (300, 200), (325, 180), (350, 200), (380, 188)])
    t = run(d)
    html = ui.entry_card(t["entry"])
    assert "Entry quality" in html and "Earlier tests of the 52-wk high" in html
    assert "ENTRY" not in ui.entry_card(t["entry"], advisory=False)            # standard accounts: score only, no verdict words
    assert ui.entry_card(None) == ""
    res = {"technical": t, "fundamental": {"available": False}, "conclusion": {}, "name": "Test"}
    assert core.ai_payload(res)["technical"]["entry"]["score_pct"] == t["entry"]["pct"]
    con = investor.conclude(t, {"available": False})
    assert not any(w.startswith("poor entry point today") for w in con["warnings"])   # the decision carries timing; no second, separate verdict


def test_long_way_down_to_the_exit_line_is_never_a_good_entry():
    d = path([(0, 100), (300, 170), (380, 240)])                    # steep run: price far above its 200-DMA
    e = run(d)["entry"]
    assert chk({"entry": e}, "Downside to the exit line (200-DMA)")["got"] == 0.0 and e["level"] != "good"


def test_below_the_exit_line_is_a_poor_time_to_start():
    d = path([(0, 100), (250, 200), (380, 150)])
    e = run(d)["entry"]
    assert e["level"] == "poor" and "trend is broken" in e["advice"]
    assert chk({"entry": e}, "Entry location")["got"] == 0.0


def test_entry_uses_weekly_signals_for_a_long_horizon():
    names = {c["name"] for c in run(path([(0, 100), (380, 200)]))["entry"]["checks"]}
    assert {"Weekly trend (30-week average)", "Weekly RSI", "Downside to the exit line (200-DMA)"} <= names
    assert not any("20-DMA" in n or n == "RSI daily" for n in names)


def test_standard_wording_has_no_entry_advice():
    from stockmatrix import wording
    d = path([(0, 100), (250, 200), (275, 180), (300, 200), (325, 180), (350, 200), (380, 188)])
    out = wording.neutral(run(d))
    text = (out["advice"] + " " + (out["entry"]["advice"] or "")).lower()
    assert "wait for" not in text and "buy in stages" not in text
