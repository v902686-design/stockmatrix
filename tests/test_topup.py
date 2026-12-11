import json
import os
from datetime import date

from stockmatrix import core, fund_score, fundamentals as F, service

FX = os.path.join(os.path.dirname(__file__), "fixtures", "beml")


def U():
    names = {"profile": "profile", "income_y": "income_y", "income_q": "income_q", "balance": "balance",
             "cashflow": "cashflow", "holdings": "holdings", "ratios": "ratios", "actions": "actions"}
    return F.to_screener_layout(F.normalize({k: json.load(open(os.path.join(FX, v + ".json"))) for k, v in names.items()}))


def sx(cls="Capital Goods"):
    yrs = [f"Mar {y}" for y in range(2016, 2026)]
    return {"basis": "consolidated", "top": {"Stock P/E": [30.0], "ROE": [16.0], "ROCE": [20.0], "Market Cap": [9000.0]}, "rng": {},
            "qh": [], "q": {}, "ph": yrs, "bh": yrs, "ch": yrs, "rh": yrs, "cls_text": cls, "analysis": [],
            "pe_hist": {"median": 28.0, "n": 1200},
            "pl": {"Sales": [1000 + 100 * i for i in range(10)], "Operating Profit": [100 + 15 * i for i in range(10)],
                   "OPM %": [10, 11, 12, 12, 13, 14, 15, 16, 16, 17], "Interest": [20] * 10, "Profit before tax": [90 + 12 * i for i in range(10)],
                   "Net Profit": [70 + 10 * i for i in range(10)], "EPS": [7 + i for i in range(10)]},
            "bs": {"Equity Capital": [40] * 10, "Reserves": [400 + 50 * i for i in range(10)], "Borrowings": [100] * 10},
            "cf": {"Cash from Operating Activity": [80 + 10 * i for i in range(10)], "Free Cash Flow": [30 + 5 * i for i in range(10)]},
            "ratios": {"ROCE %": [14, 15, 16, 16, 17, 18, 19, 19, 20, 20], "Debtor Days": [60] * 10}, "sh": {"Promoters": [50.0] * 8}}


def test_extra_checks_are_added_when_the_second_source_is_present():
    base = fund_score.score(U(), today=date(2026, 11, 18))
    full = fund_score.score(dict(U(), sx=sx()), today=date(2026, 11, 18))
    new = {c["key"] for c in full["checks"]} - {c["key"] for c in base["checks"]}
    assert {"de", "icr", "fcf", "roce_trend", "opm"} <= new
    assert not new & {"roe", "roce", "pe_sector"}                       # nothing the main source already scores is replaced
    assert any("supplementary public filings" in n for n in full["notes"])
    assert not any("longer history or borrowings/capex are not scored" in n for n in full["notes"])
    shown = json.dumps([full["notes"], full["info"], [(c["name"], c["rule"], c["value"]) for c in full["checks"]]]).lower()
    assert "screener" not in shown and "upstox" not in shown


def test_without_the_second_source_nothing_changes():
    base = fund_score.score(U(), today=date(2026, 11, 18))
    assert any("not scored" in n for n in base["notes"])
    assert fund_score.score(dict(U(), sx=None), today=date(2026, 11, 18))["checks"] == base["checks"]


def test_a_broken_extra_table_is_ignored():
    bad = sx()
    bad["pl"] = {}
    res = fund_score.score(dict(U(), sx=bad), today=date(2026, 11, 18))
    assert res["checks"] and res["available"]


def test_service_hook_uses_cache_and_requires_same_basis(monkeypatch):
    from stockmatrix.cache import Cache
    monkeypatch.setattr(service, "_cache", Cache(":memory:"))
    service._topup_failed.clear()
    calls = []

    class Soup:
        pass
    monkeypatch.setattr(core, "fetch_screener", lambda s, b=None: calls.append((s, b)) or (Soup(), "consolidated"))
    monkeypatch.setattr(core, "parse_screener", lambda soup, b: {"basis": b, "qh": ["Sep 2025"], "q": {"Net Profit": [5.0]}})
    monkeypatch.setattr(core, "fetch_pe_history", lambda soup, b: None)
    assert service._screener_full("X", "consolidated")["basis"] == "consolidated"
    assert service._screener_full("X", "standalone") is None            # different basis: not mixed in
    assert service._screener_quarters("X", "consolidated") == {"Sep 2025": 5.0}
    assert calls == [("X", "consolidated"), ("X", "standalone")]       # one fetch per basis; quarters reuse the first
    monkeypatch.setenv("STOCKMATRIX_FUND_TOPUP", "off")
    assert service._screener_full("X", "consolidated") is None


def test_page_basis_survives_wording_changes():
    from bs4 import BeautifulSoup
    mk = lambda h: BeautifulSoup(h, "html.parser")
    assert core.page_basis(mk("<p>Consolidated\n   Figures in Rs. Crores</p>"), "") == "consolidated"
    assert core.page_basis(mk("<p>Standalone Figures</p>"), "consolidated/") == "standalone"
    assert core.page_basis(mk('<a href="/company/X/">View  Standalone</a>'), "") == "consolidated"
    assert core.page_basis(mk('<a href="/company/X/consolidated/">View Consolidated</a>'), "consolidated/") == "standalone"
    assert core.page_basis(mk("<p>nothing useful</p>"), "consolidated/") == "consolidated"      # falls back to the address asked for
    assert core.page_basis(mk("<p>nothing useful</p>"), "") == "standalone"


def test_bank_npa_rows_come_from_the_standalone_page(monkeypatch):
    from stockmatrix.cache import Cache
    monkeypatch.setattr(service, "_cache", Cache(":memory:"))
    service._topup_failed.clear()
    pages = {"consolidated": {"basis": "consolidated", "pl": {"Financing Profit": [1.0]}, "q": {"Sales": [1.0]}, "qh": ["Sep 2025"]},
             "standalone": {"basis": "standalone", "pl": {"Financing Profit": [1.0]}, "q": {"Gross NPA %": [1.2], "Sales": [9.0]}, "qh": ["Sep 2025"]}}
    monkeypatch.setattr(service, "_screener_page", lambda sym, basis=None: pages.get(basis, {}))
    p = service._screener_full("BANK", "consolidated")
    assert p["q"]["Gross NPA %"] == [1.2] and p["q"]["Sales"] == [1.0]               # only the NPA rows are borrowed


def test_history_based_checks_and_fair_value_read_the_longer_history(monkeypatch):
    monkeypatch.setenv("STOCKMATRIX_FAIR_VALUE", "1")
    s = sx()
    s["pl"]["EPS in Rs"] = s["pl"].pop("EPS")
    base = fund_score.score(U(), today=date(2026, 11, 18))
    full = fund_score.score(dict(U(), sx=s), today=date(2026, 11, 18))
    assert len(full["financials"]["years"]) == 10 > len(base["financials"]["years"])
    assert full["fair_value"]["inputs"]["eps_years"] == 10 and full["fair_value"]["inputs"]["history_source"] == "extended"
    assert "screener" not in json.dumps(full["fair_value"]).lower()


def test_old_results_give_no_fair_value(monkeypatch):
    monkeypatch.setenv("STOCKMATRIX_FAIR_VALUE", "1")
    r = fund_score.score(U(), today=date(2031, 1, 1))
    assert "base" not in r["fair_value"] and "too old" in r["fair_value"]["reason"]


def test_fair_value_is_not_calculated_while_switched_off(monkeypatch):
    monkeypatch.delenv("STOCKMATRIX_FAIR_VALUE", raising=False)
    assert fund_score.score(dict(U(), sx=sx()), today=date(2026, 11, 18))["fair_value"] is None


def sx12():
    yrs = [f"Mar {y}" for y in range(2014, 2026)] + ["TTM"]
    s = sx()
    n = 12
    s.update(ph=yrs, bh=yrs[:-1], ch=yrs[:-1], rh=yrs[:-1])
    s["pe_hist"] = {"median": 28.0, "p25": 22.0, "p75": 33.0, "low": 12.0, "high": 50.0, "pctile": 40, "n": 2500, "years": 10.0}
    s["pl"] = {"Sales": [1000 + 120 * i for i in range(n)] + [3000], "Operating Profit": [100 + 15 * i for i in range(n)] + [400],
               "Net Profit": [70 + 12 * i for i in range(n)] + [999], "EPS in Rs": [7 + 1.2 * i for i in range(n)] + [99.0],
               "Profit before tax": [90 + 12 * i for i in range(n)] + [999], "Interest": [20] * n + [20]}
    s["bs"] = {"Equity Capital": [40] * n, "Reserves": [400 + 60 * i for i in range(n)], "Borrowings": [100] * n}
    s["cf"] = {"Cash from Operating Activity": [80 + 10 * i for i in range(n)], "Free Cash Flow": [30 + 5 * i for i in range(n)]}
    return s


def test_ten_years_feed_the_growth_quality_cash_and_valuation_checks(monkeypatch):
    base = fund_score.score(U(), today=date(2026, 11, 18))
    full = fund_score.score(dict(U(), sx=sx12()), today=date(2026, 11, 18))
    by = {c["key"]: c for c in full["checks"]}
    assert {"sales_cagr5", "profit_cagr5", "sales_cagr10", "profit_cagr10", "roe_hist"} <= set(by) and not {"profit_cagr5", "roe_hist"} & {c["key"] for c in base["checks"]}
    assert by["consistency"]["name"] == "Profit consistency (10 yrs)" and by["margin"]["name"] == "Net margin trend (5 yrs)"
    assert by["pe_hist"]["name"] == "P/E vs own 10-yr median"                   # the longer history is used over the 3-4 years derived from candles
    assert len(full["financials"]["years"]) == 12 and "TTM" not in full["financials"]["years"]        # full years only
    assert "11-" not in by["profit_cagr10"]["value"] and by["roe_hist"]["name"].startswith("ROE, 10-yr median")


def test_four_years_of_data_still_score_as_before():
    names = {c["name"] for c in fund_score.score(U(), today=date(2026, 11, 18))["checks"]}
    assert "Profit consistency (4 yrs)" in names and "Net margin trend (3 yrs)" in names
    assert not any("5-yr CAGR" in n or "10-yr" in n for n in names)


def test_a_turnaround_is_not_called_loss_making_when_the_last_four_quarters_are_profitable():
    D = U()
    D["pl"] = dict(D["pl"], **{"Net Profit": [*D["pl"]["Net Profit"][:-1], -50.0]})                  # the last full year was a loss
    D["q"] = dict(D["q"], **{"Net Profit": [*D["q"]["Net Profit"][:-4], 40.0, 50.0, 60.0, 70.0]})    # the last four quarters earned 220
    D["sector_ratios"] = dict(D.get("sector_ratios") or {}, **{"P/E": {"company": -5.0, "sector": 20.0}})
    r = fund_score.score(D, today=date(2026, 11, 18))
    assert r["loss_making"] is False
    vals = " ".join(str(c["value"]) for c in r["checks"])
    assert "loss-making" not in vals
    assert any("Turnaround" in n for n in r["notes"]) and r["info"].get("Profit, last 4 quarters") == "Rs 220 Cr"


def test_four_loss_quarters_stay_loss_making():
    D = U()
    D["q"] = dict(D["q"], **{"Net Profit": [*D["q"]["Net Profit"][:-4], -10.0, -20.0, 5.0, -5.0]})
    assert fund_score.score(D, today=date(2026, 11, 18))["loss_making"] is True
