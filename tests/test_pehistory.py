from datetime import date, timedelta

import numpy as np
import pytest

from stockmatrix import pehistory as ph

FY = [date(2022, 3, 31), date(2023, 3, 31), date(2024, 3, 31), date(2025, 3, 31)]


def prices(start, end, f):
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append((d, f(d)))
        d += timedelta(days=1)
    return out


def test_pe_is_close_over_the_eps_that_was_public_on_the_day():
    # EPS 10 for FY22, 20 for FY23 ... price fixed at 200: P/E 20 until the FY23 results are public (31 Mar 2023 + 60 days), then 10.
    p = prices(date(2022, 6, 1), date(2025, 11, 14), lambda d: 200.0)
    h = ph.derive(p, list(zip(FY, [10, 20, 40, 50])), current_pe=4.0)
    assert h and h["high"] == 20.0 and h["low"] == 4.0 and h["median"] == 10.0 and h["pctile"] == 13
    assert h["years"] > 3 and h["n"] > 700 and h["series"][0][0] >= "2022-05-30"


def test_results_are_not_used_before_they_were_public():
    d0 = date(2023, 5, 30)                                      # FY23 year end + 60 days = 29 May 2023
    p = [(d0 - timedelta(days=1), 100.0), (d0, 100.0)] + prices(date(2023, 6, 1), date(2024, 6, 1), lambda d: 100.0)
    h = ph.derive(prices(date(2022, 6, 1), date(2023, 5, 29), lambda d: 100.0) + p[1:], list(zip(FY, [10, 20, 25, 30])), current_pe=3.3)
    assert h is not None
    first_fy23 = [v for dt, v in h["series"] if dt >= "2023-05-30"][:1]
    assert first_fy23 and first_fy23[0] <= 5.1                 # 100 / 20, not 100 / 10


def test_loss_years_are_skipped_and_too_few_profits_give_nothing():
    p = prices(date(2022, 6, 1), date(2025, 11, 14), lambda d: 100.0)
    assert ph.derive(p, list(zip(FY, [-5, -2, 8, 9])), 11.0) is None                    # only 2 profitable years
    h = ph.derive(p, list(zip(FY, [-5, 8, 9, 10])), 10.0)
    assert h and all(v > 0 for _, v in h["series"])


def test_a_split_that_breaks_price_against_eps_is_refused():
    # price adjusted for a 5:1 split but EPS not: the newest derived P/E is 5x below what the data source reports today
    p = prices(date(2022, 6, 1), date(2025, 11, 14), lambda d: 40.0)
    assert ph.derive(p, list(zip(FY, [10, 10, 10, 10])), current_pe=20.0) is None
    assert ph.derive(p, list(zip(FY, [10, 10, 10, 10])), current_pe=4.0) is not None


def test_noise_and_missing_inputs():
    p = prices(date(2022, 6, 1), date(2025, 11, 14), lambda d: 100.0)
    assert ph.derive(p, list(zip(FY, [10] * 4)), current_pe=None) is None
    assert ph.derive([], list(zip(FY, [10] * 4)), current_pe=10) is None
    assert ph.derive(p[:100], list(zip(FY, [10] * 4)), current_pe=10) is None            # under a year of points
    assert ph.derive(p, list(zip(FY, [0.1] * 4)), current_pe=1000) is None               # P/E 1000 is dropped as noise


def test_percentile_and_quartiles():
    ramp = prices(date(2022, 6, 1), date(2025, 11, 14), lambda d: 100.0 + (d - date(2022, 6, 1)).days * 0.05)
    h = ph.derive(ramp, list(zip(FY, [10, 10, 10, 10])), current_pe=ramp[-1][1] / 10)
    assert h["p25"] <= h["median"] <= h["p75"] and h["pctile"] >= 99


class FakeClient:
    def __init__(self, df=None, boom=False):
        self.df, self.boom = df, boom

    def lookup(self, sym, exch="NSE"):
        return ("NSE_EQ|X", "X Ltd")

    def candles_df(self, key, unit, interval, start, end):
        if self.boom:
            raise RuntimeError("down")
        return self.df


def _layout(pe=4.0):
    return {"pl": {"EPS in Rs": [10, 20, 40, 50]}, "ph": ["Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025"], "top": {"Stock P/E": [pe]}, "pe_hist": None}


def _df():
    import pandas as pd
    p = prices(date(2022, 6, 1), date(2025, 11, 14), lambda d: 200.0)
    return pd.DataFrame({"close": [c for _, c in p]}, index=pd.DatetimeIndex([d for d, _ in p]))


def test_attach_fills_the_layout_and_never_raises():
    got = ph.attach(_layout(), FakeClient(_df()), "X", today=date(2025, 11, 14))
    assert got["pe_hist"] and got["pe_hist"]["median"] > 0
    assert ph.attach(_layout(), FakeClient(boom=True), "X")["pe_hist"] is None
    assert ph.attach(_layout(), None, "X")["pe_hist"] is None
    assert ph.attach({"pl": {}, "ph": [], "top": {}}, FakeClient(_df()), "X").get("pe_hist") is None
    keep = {**_layout(), "pe_hist": {"median": 9}}
    assert ph.attach(keep, FakeClient(boom=True), "X")["pe_hist"] == {"median": 9}
