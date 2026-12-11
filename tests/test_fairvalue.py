import pytest

from stockmatrix import fairvalue as fv


def layout(**kw):
    """A profitable, growing company: 10 crore shares, five years of profit 100..300 (EPS 10..30), equity 600..1000 crore, trailing profit 300."""
    D = {"pl": {"Net Profit": [100.0, 150.0, 200.0, 250.0, 300.0], "EPS in Rs": [10.0, 15.0, 20.0, 25.0, 30.0], "Sales": [1000.0, 1200.0, 1400.0, 1600.0, 1800.0]},
         "q": {"Net Profit": [70.0, 75.0, 78.0, 77.0]}, "bs": {"Equity Capital": [600.0, 700.0, 800.0, 900.0, 1000.0]},
         "top": {"Stock P/E": [20.0], "ROE": [18.0]}, "sector_ratios": {"P/E": {"sector": 25.0}}, "derived": {},
         "pe_hist": {"median": 22.0, "p25": 18.0, "p75": 27.0, "years": 3.4, "pctile": 30}, "cls_text": "Software"}
    for k, v in kw.items():
        D[k] = v
    return D


def stable(**kw):
    """A steady earner: profit grows about 5% a year (EPS 20..24), equity 600..1000 crore."""
    pl = {"Net Profit": [200.0, 210.0, 220.0, 230.0, 240.0], "EPS in Rs": [20.0, 21.0, 22.0, 23.0, 24.0], "Sales": [2000.0, 2100.0, 2200.0, 2300.0, 2400.0]}
    return layout(pl=pl, q={"Net Profit": [60.0, 60.0, 60.0, 60.0]}, **kw)


def cyclical(**kw):
    """A refiner: profit swings 40 -> 300 -> 60 -> 280 -> 80 on a roughly flat 1000 crore of equity."""
    pl = {"Net Profit": [40.0, 300.0, 60.0, 280.0, 80.0], "EPS in Rs": [4.0, 30.0, 6.0, 28.0, 8.0], "Sales": [5000.0, 6000.0, 5500.0, 6500.0, 5200.0]}
    base = layout(pl=pl, q={"Net Profit": [20.0, 25.0, 15.0, 20.0]}, bs={"Equity Capital": [900.0, 1000.0, 1000.0, 1100.0, 1100.0]}, cls_text="Refineries - petro products",
                  pe_hist={"median": 15.0, "p25": 9.0, "p75": 20.0, "years": 3.4, "median_clean": 6.0, "p25_clean": 5.0, "p75_clean": 8.0, "n_clean": 400, "excluded_pct": 40})
    base.update(kw)
    return base


def test_roe_is_profit_over_average_equity():
    h = fv._roe_history(layout())
    assert h[0] == pytest.approx(100 / 600 * 100) and h[1] == pytest.approx(150 / 650 * 100) and h[4] == pytest.approx(300 / 950 * 100)


def test_per_share_anchors_and_normalisation_for_a_steady_grower():
    i = fv.inputs_from(layout())
    assert i["shares"] == 10.0 and i["bvps"] == 100.0 and i["eps_now"] == 30.0 and i["eps_basis"] == "last four quarters"
    assert i["cyclical"] is False and i["eps_years"] == 5 and i["roe_years"] == 5
    assert i["eps_norm"] <= i["eps_now"]                                           # a grower is never valued above what it earns now
    assert i["eps_norm"] > 20.0                                                    # the average (20) is brought forward at its own trend growth


def test_a_cyclical_company_uses_the_plain_average_and_the_clean_p_e():
    i = fv.inputs_from(cyclical())
    assert i["cyclical"] is True and i["eps_norm"] == pytest.approx((4 + 30 + 6 + 28 + 8) / 5)
    assert i["eps_low"] == pytest.approx((4 + 6 + 28 + 8) / 4)                     # without the best year
    assert i["pe"]["median"] == 6.0 and "without distortion years" in i["pe"]["basis"]
    assert i["peak_risk"] is False


def test_the_three_methods_use_the_stated_formulas_and_weights():
    i = fv.inputs_from(cyclical(pl=cyclical()["pl"], cls_text="Refineries"))
    i = {**i, "ev": {"ebitda": 500.0, "net_debt": 600.0, "multiple": 5.75}}
    v = fv.value(i)
    pb = i["bvps"] * (i["roe_norm"] / 100 - 0.05) / (0.125 - 0.05)
    pe = i["eps_norm"] * 6.0
    ev = (500 * 5.75 - 600) / i["shares"]
    by = {m["id"]: m for m in v["methods"]}
    assert by["book"]["value"] == pytest.approx(pb, abs=0.01) and by["pe"]["value"] == pytest.approx(pe, abs=0.01) and by["ev"]["value"] == pytest.approx(ev, abs=0.01)
    assert [by[k]["weight"] for k in ("book", "pe", "ev")] == [0.5, 0.35, 0.15]
    assert v["value"] == pytest.approx(0.5 * pb + 0.35 * pe + 0.15 * ev, abs=0.02)


def test_without_borrowings_and_ebitda_the_other_two_carry_the_weight():
    e = fv.estimate(stable())
    b = e["base"]
    assert b["kind"] == "stable" and [m["id"] for m in b["methods"]] == ["book", "pe"]
    assert [m["weight"] for m in b["methods"]] == [pytest.approx(0.471, abs=0.001), pytest.approx(0.529, abs=0.001)]
    assert any("EV/EBITDA cross-check was not run" in n for n in b["notes"])
    assert b["cautious"] <= b["value"] <= b["optimistic"]


def test_a_single_value_not_a_range():
    b = fv.estimate(layout())["base"]
    assert isinstance(b["value"], float) and "low" not in b and "mid" not in b and "high" not in b


def test_a_peak_year_does_not_inflate_a_cyclical_value():
    peak = cyclical(q={"Net Profit": [150.0, 160.0, 170.0, 150.0]})           # trailing profit far above the average
    v = fv.estimate(peak)["base"]["value"]
    flat = fv.estimate(cyclical())["base"]["value"]
    assert v == pytest.approx(flat, rel=0.001)                                     # the value ignores the latest quarters: it is built from the five-year averages


def test_banks_skip_ev_and_lean_on_book_value():
    pl = {**layout()["pl"], "Financing Profit": [1, 2, 3, 4, 5]}
    b = fv.estimate(layout(pl=pl, bs={"Equity Capital": [600.0, 700.0, 800.0, 900.0, 1000.0], "Borrowings": [1.0] * 5}))["base"]
    assert [m["id"] for m in b["methods"]] == ["book", "pe"] and [m["weight"] for m in b["methods"]] == [0.65, 0.35]


def test_losses_and_thin_data_give_no_estimate():
    assert "Loss-making" in fv.estimate(layout(q={"Net Profit": [-5.0, -4.0, -3.0, -2.0]}, pl={"Net Profit": [100.0, 90, 80, 70], "EPS in Rs": [10.0, 9, 8, 7], "Sales": [1, 1, 1, 1]}))["reason"]
    assert "reason" in fv.estimate({"pl": {}, "q": {}, "bs": {}})
    thin = layout(sector_ratios={}, pe_hist=None, bs={}, top={"Stock P/E": [20.0], "ROE": [None]})
    assert "Too little data" in fv.estimate(thin)["reason"]


def test_short_history_is_flagged_and_lowers_confidence():
    short = layout(pl={"Net Profit": [250.0, 300.0], "EPS in Rass": [], "EPS in Rs": [25.0, 30.0], "Sales": [1600.0, 1800.0]}, bs={"Equity Capital": [900.0, 1000.0]})
    b = fv.estimate(short)["base"]
    assert b["confidence"] in ("Medium", "Low") and any("years of history" in n for n in b["notes"])
    assert "reported" in " ".join(b["notes"])                                      # the ROE falls back to the reported figure


def test_the_what_if_changes_the_value():
    inp = fv.estimate(layout())["inputs"]
    base, harsh = fv.value(inp), fv.value(inp, rate=0.15, terminal=0.04, roe=10.0)
    assert harsh["value"] < base["value"] and harsh["rate"] == 0.15 and harsh["roe_used"] == 10.0
    assert next(m for m in harsh["methods"] if m["id"] == "book")["value"] < next(m for m in base["methods"] if m["id"] == "book")["value"]


def test_where_the_price_sits_against_the_value():
    e = fv.estimate(layout())
    v = e["base"]["value"]
    assert fv.view(e, v * 0.8)["position"] == "below" and fv.view(e, v * 1.05)["position"] == "near" and fv.view(e, v * 1.3)["position"] == "above"
    assert fv.view(e, v)["to_value_pct"] == 0.0
    assert fv.view({"reason": "x"}, 100) == {"reason": "x"} and fv.view(e, None) == e


def test_standard_accounts_get_the_multiples_only():
    f = fv.facts(fv.estimate(layout()))["facts"]
    assert f["pe"] == 20.0 and f["sector_pe"] == 25.0 and f["own_median_pe"] == 22.0 and "value" not in f


def test_view_drops_a_result_cached_in_the_old_range_shape():
    old = {"inputs": {}, "base": {"low": 1, "mid": 2, "high": 3}}
    assert fv.view(old, 100) is None


def test_a_cyclical_pe_is_capped_and_the_cautious_case_stays_sane():
    inp = fv.estimate(cyclical())["inputs"]
    inp = {**inp, "pe": {**inp["pe"], "median": 12.2, "p25": 9.0, "p75": 14.0}}
    r = fv.value(inp)
    pe = next(m for m in r["methods"] if m["id"] == "pe")
    assert pe["value"] == round(inp["eps_norm"] * fv.CYCLICAL_PE_CAP, 2) and "capped" in pe["note"]
    assert r["cautious"] >= 0.6 * r["value"]


def test_the_second_source_extends_history_and_unlocks_ev_ebitda():
    D = dict(layout(), basis="consolidated")
    yrs = [f"Mar {2015 + i}" for i in range(10)]
    sx = {"basis": D["basis"], "ph": yrs, "bh": yrs,
          "pl": {"Sales +": [1000] * 10, "Operating Profit": [300 + 10 * i for i in range(10)], "Net Profit +": [60 + 20 * i for i in range(10)], "EPS in Rs": [6 + 2 * i for i in range(10)]},
          "bs": {"Equity Capital": [100] * 10, "Reserves": [500 + 50 * i for i in range(10)], "Borrowings +": [200] * 10}}
    short = fv.estimate(D)["inputs"]
    long = fv.estimate(D, sx)
    assert long["inputs"]["eps_years"] == 10 > short["eps_years"] and long["inputs"]["history_source"] == "extended"
    assert any(m["id"] == "ev" for m in long["base"]["methods"]) and not any("EV/EBITDA cross-check was not run" in n for n in long["base"]["notes"])
    other = fv.estimate(D, dict(sx, basis="standalone"))
    assert other["inputs"]["eps_years"] == short["eps_years"]


def test_the_category_is_chosen_from_the_business():
    assert fv.estimate(layout())["inputs"]["kind"] == "growth"                       # EPS compounding at 30%+ with a good ROE
    assert fv.estimate(stable())["inputs"]["kind"] == "stable"
    assert fv.estimate(cyclical())["inputs"]["kind"] == "cyclical"
    assert fv.estimate(stable(cls_text="Power Generation"))["inputs"]["kind"] == "asset_heavy"
    bank = stable(cls_text="Private Sector Bank")
    bank["pl"] = dict(bank["pl"], **{"Financing Profit": [1, 2, 3, 4, 5]})
    assert fv.estimate(bank)["inputs"]["kind"] == "financial"


def test_a_growth_company_is_valued_on_earnings_three_years_out_discounted():
    e = fv.estimate(layout())
    i, b = e["inputs"], e["base"]
    assert b["kind"] == "growth" and [m["id"] for m in b["methods"]] == ["grow", "book"] and [m["weight"] for m in b["methods"]] == [0.85, 0.15]
    g, ke = i["growth"], fv.KE
    assert g == fv.GROWTH_CAP                                                         # 30%+ growth is capped at 18%
    grow = next(m for m in b["methods"] if m["id"] == "grow")["value"]
    assert grow == pytest.approx(i["eps_now"] * (1 + g) ** 3 * 22.0 * fv.EXIT_FACTOR / (1 + ke) ** 3, abs=0.02)
    assert b["cautious"] < b["value"] < b["optimistic"] and "Growth company" in " ".join(b["notes"])


def test_an_asset_heavy_company_leans_on_book_and_debt():
    i = stable(cls_text="Power Generation")
    i["pl"] = dict(i["pl"], **{"Operating Profit": [500.0, 520.0, 540.0, 560.0, 580.0]})
    i["bs"] = dict(i["bs"], **{"Borrowings": [3000.0] * 5})
    b = fv.estimate(i)["base"]
    assert b["kind"] == "asset_heavy" and [m["weight"] for m in b["methods"]] == [0.4, 0.3, 0.3]


def test_a_growth_exit_multiple_is_held_to_twice_the_growth_rate_and_confidence_is_capped():
    inp = fv.estimate(layout())["inputs"]
    hot = {**inp, "pe": {**inp["pe"], "median": 52.3, "p25": 40.0, "p75": 60.0}}
    r = fv.value(hot)
    grow = next(m for m in r["methods"] if m["id"] == "grow")
    assert grow["value"] == pytest.approx(inp["eps_now"] * 1.18 ** 3 * 36.0 / (1 + fv.KE) ** 3, abs=0.02) and "held to 2x" in grow["note"]
    assert r["confidence"] != "High"


def test_a_bonus_is_adjusted_so_old_eps_and_the_pe_history_are_not_inflated():
    from stockmatrix import fundamentals
    np_ = [100.0, 110.0, 120.0, 130.0, 140.0]
    eps = [20.0, 22.0, 12.0, 13.0, 14.0]                                # a 1:1 bonus after year 2: older EPS still unadjusted
    assert fundamentals.split_adjusted_eps(np_, eps) == pytest.approx([10.0, 11.0, 12.0, 13.0, 14.0])
    assert fundamentals.split_adjusted_eps(np_, [10.0, 11.0, 12.0, 13.0, 14.0]) == pytest.approx([10.0, 11.0, 12.0, 13.0, 14.0])      # already adjusted: unchanged
    assert fundamentals.split_adjusted_eps(np_, [10.0, 11.0, 8.6, 9.3, 10.0]) == pytest.approx([10.0, 11.0, 8.6, 9.3, 10.0])           # a 1.4x issue is not a bonus


def test_a_cyclical_uses_the_median_roe_not_the_boom_year_average():
    i = fv.inputs_from(cyclical())
    assert i["roe_source"].startswith("median") and i["roe_low"] <= i["roe_norm"]


def test_a_value_far_from_the_price_is_withheld_as_probably_bad_data():
    e = fv.estimate(stable())
    v = e["base"]["value"]
    assert "base" in fv.view(e, v * 1.5)
    out = fv.view(e, v * 99)                                           # e.g. results from 2015 against today's price
    assert "base" not in out and "out of date" in out["reason"]
    wide = fv.view(e, v * 3)                                           # a premium stock: shown, but never confident
    assert wide["base"]["confidence"] == "Low" and any("2x away" in n for n in wide["base"]["notes"])
    assert "base" not in fv.view(e, v / 6)


def test_cement_is_cyclical_but_not_held_to_the_commodity_multiples():
    from stockmatrix import core
    assert core.pick_profile("Construction Materials", False) == "cyclical"
    cem = cyclical(cls_text="Construction Materials", pe_hist={"median": 35.0, "p25": 28.0, "p75": 40.0, "years": 4, "median_clean": 30.0, "p25_clean": 25.0, "p75_clean": 36.0, "n_clean": 500})
    i = fv.estimate(cem)["inputs"]
    assert i["kind"] == "cyclical" and i["commodity"] is False
    pe = next(m for m in fv.value(i)["methods"] if m["id"] == "pe")
    assert pe["value"] == pytest.approx(i["eps_norm"] * fv.CYCLICAL_PE_CAP_OTHER, abs=0.02)
    assert fv.estimate(cyclical())["inputs"]["commodity"] is True                     # a refiner keeps the strict 10x


def test_a_bonus_is_found_even_when_the_implied_share_count_is_a_little_off():
    from stockmatrix import fundamentals
    np_ = [100.0, 110.0, 120.0, 130.0]
    eps = [20.0, 22.0, 24.0, 12.4]                                      # implied shares jump 2.1x (profit includes minorities, ESOP shares ...)
    adj = fundamentals.split_adjusted_eps(np_, eps)
    assert adj[:3] == pytest.approx([20.0 / 2, 22.0 / 2, 24.0 / 2]) and adj[3] == 12.4


def test_the_ttm_column_is_not_counted_as_a_year():
    from stockmatrix import fundamentals
    D = dict(layout(), basis="consolidated", ph=["Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025", "Mar 2026"], bh=["Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025", "Mar 2026"])
    yrs = [f"Mar {2016 + i}" for i in range(10)] + ["TTM"]
    sx = {"basis": "consolidated", "ph": yrs, "bh": yrs[:-1], "ch": yrs[:-1],
          "pl": {"Sales": list(range(11)), "Net Profit +": [60 + 20 * i for i in range(10)] + [9999], "EPS in Rs": [6.0 + 2 * i for i in range(10)] + [99.0]},
          "bs": {"Equity Capital": [100] * 10, "Reserves": [500] * 10}}
    out = fundamentals.extend_history(D, sx)
    assert out["ph"][-1] == "Mar 2025" and len(out["ph"]) == 10 and out["pl"]["Net Profit"][-1] == 240 and 9999 not in out["pl"]["Net Profit"]
