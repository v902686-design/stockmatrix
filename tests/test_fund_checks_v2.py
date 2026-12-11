"""Sector-aware working capital, earnings quality, operating leverage, recent cash conversion and ROE-adjusted P/B."""
from datetime import date

from stockmatrix import core, fund_score
from tests.helpers import SCREENER_DATA
from tests.test_topup import U, sx

TODAY = date(2026, 11, 18)


def score(**over):
    D = {**SCREENER_DATA, **over}
    return core.score_fundamental(D, today=TODAY)


def get(res, key):
    return next((c for c in res["checks"] if c["key"] == key), None)


def with_ratios(cls, ccc, inv=None):
    r = dict(SCREENER_DATA["ratios"], **{"Cash Conversion Cycle": ccc})
    if inv:
        r["Inventory Days"] = inv
    return score(ratios=r, cls_text=cls)


def test_cash_conversion_cycle_is_judged_against_the_industry():
    days = [200] * 6
    capgoods, fmcg = with_ratios("Capital Goods | Defence", days), with_ratios("FMCG | Personal Care", days)
    assert get(capgoods, "ccc")["got"] == 0.5 and get(fmcg, "ccc")["got"] == 0.0
    assert "Capital goods" in get(capgoods, "ccc")["rule"]


def test_no_ratio_row_means_no_working_capital_check():
    res = score()
    assert get(res, "ccc") is None and get(res, "inv_trend") is None


def test_inventory_days_trend_ignores_tiny_bases():
    assert get(with_ratios("Capital Goods", [100] * 6, [100, 100, 100, 150, 150, 150]), "inv_trend")["got"] == 0.0
    assert get(with_ratios("IT - Software", [70] * 6, [5, 5, 5, 9, 9, 9]), "inv_trend") is None


def test_banks_skip_the_industrial_checks():
    pl = dict(SCREENER_DATA["pl"], **{"Financing Profit": [1] * 7, "Other Income": [900] * 7})
    res = score(pl=pl, cls_text="Banks | Private Bank", ratios=dict(SCREENER_DATA["ratios"], **{"Cash Conversion Cycle": [400] * 6}))
    assert not {"ccc", "other_inc", "op_lev", "cfo_recent"} & {c["key"] for c in res["checks"]}


def test_other_income_share_of_pbt():
    pl = dict(SCREENER_DATA["pl"], **{"Other Income": [50] * 6 + [-300]})
    c = get(score(pl=pl), "other_inc")
    assert c["got"] == 0.0 and "one-off" in c["value"]
    assert get(score(pl=dict(SCREENER_DATA["pl"], **{"Other Income": [30] * 7})), "other_inc")["got"] == 1.0


def test_operating_leverage_catches_growth_that_does_not_reach_profit():
    q = dict(SCREENER_DATA["q"], **{"Sales": [100] * 4 + [140] * 4, "Operating Profit": [20] * 4 + [21] * 4})
    c = get(score(q=q), "op_lev")
    assert c["got"] == 0.0 and "-35.0 pts" in c["value"]
    q2 = dict(q, **{"Operating Profit": [20] * 4 + [30] * 4})
    assert get(score(q=q2), "op_lev")["got"] == 1.0


def test_recent_cash_conversion_is_checked_on_its_own():
    cf = dict(SCREENER_DATA["cf"], **{"Cash from Operating Activity": [300, 330, 900, 900, 100, 100]})
    res = score(cf=cf)
    assert get(res, "cfo")["got"] == 1.0 or get(res, "cfo")["got"] == 0.5
    assert get(res, "cfo_recent")["got"] == 0.0


def test_specialty_chemicals_are_not_scored_as_cyclicals():
    assert core.pick_profile("Chemicals | Specialty Chemicals", False) == "specialty"
    assert core.pick_profile("Chemicals | Commodity Chemicals", False) == "cyclical"


def test_pb_per_point_of_roe_against_the_sector():
    assert fund_score._pb_per_roe(6.0, 5.0, 9.0, 11.0)[0] == 0.0            # cheap on raw P/B, expensive for its ROE
    assert fund_score._pb_per_roe(3.0, 20.0, 9.0, 11.0)[0] == 1.0
    assert fund_score._pb_per_roe(3.0, -2.0, 9.0, 11.0)[0] == 0.0
    assert fund_score._pb_per_roe(None, 10.0, 9.0, 11.0) is None


def test_raw_pb_is_capped_when_roe_does_not_justify_it():
    D = U()
    sr = dict(D["sector_ratios"])
    sr["P/B"] = {"company": 5.0, "sector": 9.0}
    sr["ROE"] = {"company": 5.0, "sector": 12.0}
    res = fund_score.score(dict(D, sector_ratios=sr), today=TODAY)
    assert get(res, "pb_sector")["got"] == 0.5 and "capped" in get(res, "pb_sector")["value"]
    assert get(res, "pb_roe_sector")["got"] == 0.0


def test_new_checks_reach_the_upstox_scorecard_through_the_second_source():
    s = sx()
    s["ratios"] = dict(s["ratios"], **{"Cash Conversion Cycle": [100] * 10, "Inventory Days": [60] * 10})
    s["pl"] = dict(s["pl"], **{"Other Income": [5] * 10})
    full = fund_score.score(dict(U(), sx=s), today=TODAY)
    keys = {c["key"] for c in full["checks"]}
    assert {"ccc", "inv_trend", "other_inc"} <= keys


def test_results_older_than_the_limit_give_no_verdict():
    D = U()
    old = fund_score.score(dict(D, qh=["Dec 2003", "Mar 2004"]), today=TODAY)
    assert old["level"] == "insufficient" and any("too old to judge" in n for n in old["notes"])
    res = core.score_fundamental(dict(SCREENER_DATA, qh=["Dec 2003", "Mar 2004"]), today=TODAY)
    assert res["level"] == "insufficient"


def test_implausible_sector_averages_are_ignored():
    D = U()
    sr = dict(D["sector_ratios"])
    sr["ROE"] = {"company": 70.0, "sector": -7568.0}
    sr["P/B"] = {"company": 31.6, "sector": 363.5}
    res = fund_score.score(dict(D, sector_ratios=sr), today=TODAY)
    assert get(res, "pb_sector")["got"] is None and get(res, "roe_sector")["got"] is None
    assert next(r for r in res["sector_compare"] if r["metric"] == "ROE")["sector"] is None


def test_media_companies_get_their_own_profile():
    assert core.pick_profile("Media & Entertainment | Film Production", False) == "media"
    assert core.pick_profile("Entertainment | Music", False) == "media"


def test_stale_main_source_falls_back_to_fresher_second_source(monkeypatch):
    stale = dict(U(), qh=["Dec 2003", "Mar 2004"])
    fresh = ({"available": True, "data_age_days": 56, "level": "mixed", "checks": [1]}, {"x": 1})
    monkeypatch.setattr(core, "FUNDAMENTALS_HOOK", lambda s, b: stale)
    monkeypatch.setattr(core, "TOPUP_HOOK", None)
    monkeypatch.setattr(core, "SCREENER_FALLBACK", True)
    monkeypatch.setattr(core, "BeautifulSoup", object)
    monkeypatch.setattr(core, "_screener_result", lambda s: fresh)
    assert core.analyze_fundamental_full("TIPSMUSIC") == fresh


def test_banks_are_not_scored_on_industrial_balance_sheet_or_cash_checks():
    D = U()
    D = dict(D, cls_text="Banks", pl=dict(D["pl"], **{"Financing Profit": D["pl"].get("Profit before tax") or [1] * len(D["ph"])}))
    keys = {c["key"] for c in fund_score.score(D, today=TODAY)["checks"]}
    assert not keys & {"lte", "cfo", "cfo_pos", "cover", "quick", "fscore", "ev_sector", "roce_sector"}
