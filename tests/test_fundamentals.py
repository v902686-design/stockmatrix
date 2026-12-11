import json
import os

from stockmatrix import core, fund_score, fundamentals as F

FX = os.path.join(os.path.dirname(__file__), "fixtures", "beml")


def raw():
    names = {"profile": "profile", "income_y": "income_y", "income_q": "income_q", "balance": "balance",
             "cashflow": "cashflow", "holdings": "holdings", "ratios": "ratios", "actions": "actions"}
    return {k: json.load(open(os.path.join(FX, v + ".json"))) for k, v in names.items()}


class FakeClient:
    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []
        r = raw()
        self.by = {"profile": r["profile"], "key-ratios": r["ratios"], "share-holdings": r["holdings"], "corporate-actions": r["actions"],
                   "balance-sheet": r["balance"], "cash-flow": r["cashflow"]}
        self.inc = {"yearly": r["income_y"], "quarterly": r["income_q"]}

    def isin_for(self, s):
        return "INE258A01024" if s.upper() == "BEML" else None

    def fundamentals(self, isin, ep, **p):
        self.calls.append((ep, p))
        if ep in self.fail:
            from stockmatrix.upstox_client import UpstoxError
            raise UpstoxError("boom")
        return self.inc[p["time_period"]] if ep == "income-statement" else self.by[ep]


def test_normalize_orders_oldest_first_and_parses_strings():
    rec = F.normalize(raw())
    assert rec["sector"] == "Aerospace & Defence"
    assert rec["income_y"]["periods"] == ["Mar 2023", "Mar 2024", "Mar 2025", "Mar 2026"]
    assert rec["income_y"]["lines"]["Profit After Tax"] == [157.89, 281.77, 292.52, 141.36]
    assert rec["ratios"]["ROE"] == {"company": 5.69, "sector": 11.19}
    assert rec["holdings"]["promoters"]["values"] == [54.03] * 4
    assert rec["holdings"]["mutual_funds"]["periods"][-1] == "Sep 2026"


def test_derived_numbers_never_invent_missing_lines():
    d = F.derived(F.normalize(raw()))
    assert d["debt_to_equity"] is None and d["free_cash_flow"] is None
    assert d["net_margin_pct"] == 3.2
    assert d["cfo_to_profit"] == 0.84
    assert d["effective_tax_pct"] == 29.2
    assert d["liabilities_to_equity"] == 1.39
    assert d["profit_cagr_3y"] == -3.6          # 157.89 -> 141.36 over 3 years


def test_adapter_layout_feeds_the_existing_scorer():
    D = F.to_screener_layout(F.normalize(raw()))
    assert core.last(core.row(D["q"], "Net Profit")) == 32.93
    assert D["qh"][-1] == "Sep 2026" and D["ph"][-1] == "Mar 2026"
    assert core.row(D["pl"], "Profit before tax")[-1] == 199.56
    assert "OPM %" not in D["pl"] and "Borrowing" not in D["bs"]       # no EBITDA / debt line is faked
    res = fund_score.score(D)
    assert res["checks"], "scorer produced no checks from Upstox data"
    assert res["profile"].lower().startswith("capital goods")
    keys = {c["key"] for c in res["checks"]}
    assert not keys & {"de", "icr", "fcf", "opm", "debtor"}, "no check may depend on data Upstox does not provide"


def test_load_uses_one_call_per_endpoint_and_standalone_param():
    c = FakeClient()
    D = F.load(c, "BEML", "standalone")
    assert D and D["isin"] == "INE258A01024" and D["source"] == "upstox"
    assert len(c.calls) == 8
    assert all(p.get("type") == "standalone" for ep, p in c.calls if ep in ("balance-sheet", "cash-flow", "income-statement"))


def test_partial_failure_still_returns_data_and_lists_errors():
    D = F.load(FakeClient(fail=("share-holdings",)), "BEML")
    assert D and "holdings" in D["errors"] and D["sh"] == {}


def test_unknown_symbol_and_empty_income_return_none():
    assert F.load(FakeClient(), "NOPE") is None
    assert F.load(FakeClient(fail=("income-statement",)), "BEML") is None


def test_hook_is_used_then_falls_back(monkeypatch):
    D = F.to_screener_layout(F.normalize(raw()))
    monkeypatch.setattr(core, "FUNDAMENTALS_HOOK", lambda s, b: D)
    res, got = core.analyze_fundamental_full("BEML")
    assert got is D and res["source"] == "upstox"
    monkeypatch.setattr(core, "FUNDAMENTALS_HOOK", lambda s, b: None)
    monkeypatch.setattr(core, "SCREENER_FALLBACK", False)
    res, got = core.analyze_fundamental_full("BEML")
    assert got is None and res["available"] is False


def test_price_to_book_comes_straight_from_upstox_ratio():
    res = fund_score.score(F.to_screener_layout(F.normalize(raw())))
    pb = next(c for c in res["checks"] if c["key"] == "pb_sector")
    assert pb["got"] is not None and pb["value"].startswith("5.98")


def test_upstox_scorecard_gives_a_verdict_on_four_years_of_data():
    res = fund_score.score(F.to_screener_layout(F.normalize(raw())), today=__import__("datetime").date(2026, 11, 18))
    assert res["source"] == "upstox" and res["level"] != "insufficient"
    assert res["evaluated"] >= 14 and res["applicable"] >= 18
    got = {c["key"]: c for c in res["checks"]}
    assert got["pe_sector"]["got"] == 0.0                        # 105 vs sector 54 -> ~1.95x
    assert got["cfo"]["got"] == 1.0                              # 0.94x
    assert got["consistency"]["got"] == 0.5                      # one >20% drop (FY26)
    assert got["lte"]["value"] == "1.39x"
    assert got["promo"]["got"] == 1.0
    assert res["label"] in ("WEAK QUALITY", "WEAK", "MIXED") and res["pct"] < 70


def test_scorecard_loss_maker_fails_valuation_and_caps():
    r = raw()
    for line in r["income_y"]["data"]["full_statement"]:
        if line["particular"] == "Profit After Tax":
            for h in line["history"]:
                h["value"] = -abs(h["value"])
    for line in r["income_q"]["data"]["income_statement"]:                 # and losses in the last four quarters too (profitable quarters would make it a turnaround)
        if line["category"] == "net_profit":
            for h in line["history"]:
                h["value"] = -abs(h["value"])
    res = fund_score.score(F.to_screener_layout(F.normalize(r)))
    assert res["loss_making"] and res["level"] in ("weak", "mixed", "insufficient")


def test_scorecard_never_scores_missing_inputs():
    D = F.to_screener_layout(F.normalize(raw()))
    D["sector_ratios"] = {}
    res = fund_score.score(D)
    assert all(c["got"] is None for c in res["checks"] if c["key"] in ("pe_sector", "pb_sector", "ev_sector", "roe_sector", "roce", "quick"))


def test_market_cap_is_read_from_the_profile_and_reaches_the_scorer_input():
    from stockmatrix import fundamentals as F
    raw = {"profile": {"data": {"sector": "IT - Software", "market_cap": {"value": 850000, "unit": "crore"}}},
           "ratios": {"data": []}, "income_y": {}, "income_q": {}, "balance": {}, "cashflow": {}, "holdings": {}, "actions": {}}
    rec = F.normalize(raw)
    assert rec["mcap_cr"] == 850000.0


def test_own_pe_history_adds_a_valuation_check_and_drops_the_not_available_note():
    D = F.to_screener_layout(F.normalize(raw()))
    base = fund_score.score(dict(D))
    assert not any(c["key"] == "pe_hist" for c in base["checks"]) and "P/E history" in base["info"]["Not available"]
    pe = D["top"]["Stock P/E"][0]
    D["pe_hist"] = {"median": pe / 0.9, "years": 3.4, "pctile": 30, "n": 800}                 # trades at 0.9x its own median: good
    res = fund_score.score(dict(D))
    c = next(c for c in res["checks"] if c["key"] == "pe_hist")
    assert c["group"] == "Valuation" and c["passed"] and "3.4-yr median" in c["name"] and "cheaper than 70% of days" in c["value"]
    assert "P/E history" not in res["info"].get("Not available", "")
    D["pe_hist"] = {"median": pe / 2.0, "years": 3.4, "pctile": 95, "n": 800}                 # twice its own median: fails
    assert next(c for c in fund_score.score(dict(D))["checks"] if c["key"] == "pe_hist")["got"] == 0.0
