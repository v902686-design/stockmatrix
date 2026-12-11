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
