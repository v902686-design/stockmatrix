import numpy as np

from stockmatrix import quarters as Q, service, strategy_engine as E
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from tests.synth import daily_from_closes

LABELS = ["Dec 2024", "Mar 2025", "Jun 2025", "Sep 2025", "Dec 2025", "Mar 2026", "Jun 2026", "Sep 2026"]


def series(labels, vals):
    return dict(zip(labels, vals))


def test_contiguous_tail_stops_at_a_gap():
    s = series(["Mar 2025", "Jun 2025", "Dec 2025", "Mar 2026", "Jun 2026"], [1, 2, 3, 4, 5])          # Sep 2025 missing
    assert Q.contiguous_tail(s) == (["Dec 2025", "Mar 2026", "Jun 2026"], [3, 4, 5])


def test_merge_only_when_sources_agree():
    base = series(LABELS[-4:], [100, 120, 90, 150])
    older = series(LABELS[:6], [50, 60, 70, 95, 101, 121])                   # agrees on Dec 2025 / Mar 2026 (within 5%)
    assert set(Q.merge(base, older)) == set(LABELS)
    other_basis = series(LABELS, [5, 6, 7, 8, 9, 10, 11, 12])                # standalone numbers: disagree -> ignored
    assert Q.merge(base, other_basis) == base
    assert Q.merge(base, series(["Dec 2025"], [100])) == base                 # one shared quarter is not enough proof


def test_saved_history_grows_and_enables_pead(monkeypatch):
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    monkeypatch.setenv("STOCKMATRIX_QUARTER_TOPUP", "off")
    a = service.analytics()
    a.qh_put("ABC", series(LABELS[:6], [80, 90, 95, 100, 100, 120]))             # saved on earlier visits
    D = {"basis": "consolidated", "qh": LABELS[-4:], "q": {"Net Profit": [100, 120, 90, 150]}}
    out = service.with_quarter_history("ABC", {"res": {}, "D": D})["D"]
    assert out["pead_qh"] == LABELS and len(out["pead_np"]) == 8 and "pead_qh" not in D       # original untouched
    assert a.qh_get("ABC")["Sep 2026"] == 150                                  # the new quarter is stored


def test_screener_topup_fills_to_nine_quarters_and_is_switchable(monkeypatch):
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    labels9 = ["Sep 2024"] + LABELS
    monkeypatch.setattr(service, "_screener_quarters", lambda sym, basis: series(labels9, [60, 50, 60, 70, 95, 101, 121, 91, 149]) if basis == "consolidated" else {})
    D = {"basis": "consolidated", "qh": LABELS[-4:], "q": {"Net Profit": [101, 120, 90, 150]}}
    monkeypatch.setenv("STOCKMATRIX_QUARTER_TOPUP", "screener")
    assert len(service.with_quarter_history("ABC", {"D": D})["D"]["pead_qh"]) == 9
    service._analytics = Analytics(":memory:")
    monkeypatch.setenv("STOCKMATRIX_QUARTER_TOPUP", "off")
    assert "pead_qh" not in service.with_quarter_history("XYZ", {"D": D})["D"] or len(service.with_quarter_history("XYZ", {"D": D})["D"]["pead_qh"]) == 4


def test_pead_uses_assembled_history_and_explains_shortfall():
    heads = ["Sep 2024"] + LABELS
    d = daily_from_closes(np.linspace(100, 110, 300))
    sig = E.strat_pead({"d": d, "D": {"q": {"Net Profit": [1, 2, 3, 4]}, "qh": LABELS[-4:], "pead_qh": heads, "pead_np": [60, 50, 60, 70, 95, 101, 125, 88, 149]}})
    assert sig["signals"][0]["status"] in ("PASS", "PART", "FAIL")
    short = E.strat_pead({"d": d, "D": {"q": {"Net Profit": [1, 2, 3, 4]}, "qh": LABELS[-4:]}})
    assert short["signals"][0]["status"] == "N/A" and "4 available" in short["signals"][0]["detail"]
