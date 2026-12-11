"""Synthetic candle generators and a fake MarketData, so every strategy can be tested offline and deterministically."""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from stockmatrix import indicators as ind
from tests.helpers import SCREENER_DATA


def weekdays(n, end=None):
    if end is None:                                   # the most recent Monday up to yesterday: the weekly grouping the tests were tuned on never depends on the day they run
        end = date.today() - timedelta(days=1)
        end -= timedelta(days=end.weekday())
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return list(reversed(out))


def daily_from_closes(closes, vol=1e6, seed=0, spread=0.01, vols=None):
    rnd = np.random.default_rng(seed)
    days = weekdays(len(closes))
    c = np.asarray(closes, float)
    o = np.r_[c[0], c[:-1]]
    hi = np.maximum(o, c) * (1 + spread * rnd.uniform(.2, 1, len(c)))
    lo = np.minimum(o, c) * (1 - spread * rnd.uniform(.2, 1, len(c)))
    v = np.asarray(vols if vols is not None else vol * rnd.uniform(.7, 1.3, len(c)), float)
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": v}, index=pd.DatetimeIndex([pd.Timestamp(d) for d in days]))


def trend_closes(n, drift=0.0008, vol=0.012, start=100.0, seed=1):
    r = np.random.default_rng(seed).normal(drift, vol, n)
    return start * np.exp(np.cumsum(r))


def minute_sessions(days=3, drift=0.0, vol=0.0007, seed=2, start=500.0, last_path=None, base_vol=20000):
    """Full 09:15-15:29 sessions for the last `days` weekdays.  last_path (len 375 array of multipliers) overrides the final session's closes."""
    rnd = np.random.default_rng(seed)
    frames, p = [], start
    for k, d in enumerate(weekdays(days)):
        idx = pd.date_range(f"{d} 09:15", periods=375, freq="min")
        if last_path is not None and k == days - 1:
            c = p * np.asarray(last_path)
        else:
            c = p * np.exp(np.cumsum(rnd.normal(drift, vol, 375)))
        o = np.r_[p, c[:-1]]
        hi, lo = np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997
        v = base_vol * rnd.uniform(.5, 1.5, 375)
        frames.append(pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": v}, index=idx))
        p = c[-1]
    return pd.concat(frames)


class FakeMD:
    """Same interface as marketdata.MarketData."""
    client = None

    def __init__(self, daily=None, minute=None, nifty=None, sector=None):
        self._d = daily if daily is not None else daily_from_closes(trend_closes(2200))
        self._m = minute if minute is not None else minute_sessions()
        self._nifty = nifty if nifty is not None else daily_from_closes(trend_closes(800, 0.0004, 0.008, 20000, seed=9), seed=9)
        self._sector = sector

    def daily(self, symbol, years=5, exch="NSE"):
        return self._d.iloc[-int(years * 250):]

    def intraday(self, symbol, minutes=1, days=3, exch="NSE"):
        return self._m if minutes == 1 else ind.resample(self._m, f"{minutes}min")

    def index_daily(self, key, years=2):
        if "Nifty 50" in key or key == "^NSEI":
            return self._nifty.iloc[-int(years * 250):]
        return self._sector

    def name(self, symbol):
        return "Test Co"


def fund_bundle():
    from stockmatrix import core
    from datetime import date as _d
    res = core.score_fundamental(SCREENER_DATA, today=_d(2026, 11, 15))
    return {"res": res, "D": SCREENER_DATA}
