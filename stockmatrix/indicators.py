"""Technical indicators and fundamental snapshot.

Implemented directly in pandas/numpy (no pandas-ta dependency: it needs a recent Python and has had packaging problems).
The formulas follow the standard definitions pandas-ta uses; tests/test_indicators.py cross-checks them against pandas-ta
whenever it is installed.  All functions take/return pandas objects and never mutate their input.

Candle frames: columns open, high, low, close, volume; DatetimeIndex (IST wall-clock), oldest first.
"""
import numpy as np
import pandas as pd

from . import core


# --------------------------------------------------------------------------- trend / momentum
def sma(s, n):
    return s.rolling(n, min_periods=n).mean()


def ema(s, n):
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close, n=14):
    """Wilder's RSI.  A flat window (no gains, no losses) reads 50; only losses -> 0; only gains -> 100."""
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    out = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    out[(dn == 0) & (up > 0)] = 100.0
    out[(dn == 0) & (up == 0)] = 50.0
    return out


def macd(close, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


# --------------------------------------------------------------------------- volatility
def true_range(df):
    pc = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df, n=14):
    """Wilder's average true range."""
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def adx(df, n=14):
    """Wilder's ADX (trend strength, 0-100; above about 20-25 is a trending market)."""
    up, dn = df["high"].diff(), -df["low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    a = atr(df, n)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / a
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def bollinger(close, n=20, k=2.0):
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    up, lo = mid + k * sd, mid - k * sd
    return pd.DataFrame({"mid": mid, "upper": up, "lower": lo, "pct_b": (close - lo) / (up - lo).replace(0, np.nan),
                         "bandwidth": (up - lo) / mid})


# --------------------------------------------------------------------------- volume
def vwap(df):
    """Session-anchored VWAP: resets every trading day.  Only meaningful on intraday candles."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df.index.normalize()
    pv = (tp * df["volume"]).groupby(day).cumsum()
    v = df["volume"].groupby(day).cumsum()
    return (pv / v.replace(0, np.nan)).rename("vwap")


# --------------------------------------------------------------------------- structure
def pivots(series, left=3, right=3, kind="high"):
    """Positions (integer) of confirmed swing highs/lows: strictly the extreme of the surrounding `left+right+1` bars.
    The last `right` bars cannot be confirmed yet and are never returned."""
    v = series.to_numpy(float)
    out = []
    for i in range(left, len(v) - right):
        w = v[i - left:i + right + 1]
        if np.isnan(w).any():
            continue
        if (kind == "high" and v[i] == w.max() and (w == v[i]).sum() == 1) or (kind == "low" and v[i] == w.min() and (w == v[i]).sum() == 1):
            out.append(i)
    return out


def resample(df, rule):
    """OHLCV resample.  rule: '3min', '15min', 'W-FRI' (Indian trading week), 'ME' (month end).  Empty bins are dropped."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    try:
        out = df.resample(rule).agg(agg)
    except ValueError:                                   # older pandas spells month-end 'M'
        out = df.resample("M" if rule == "ME" else rule).agg(agg)
    return out.dropna(subset=["close"])


def add_indicators(df, intraday=False):
    """Adds ema_9/21/20/50, sma_50/200, rsi_14, macd columns, bollinger, atr_14 (+ vwap when intraday)."""
    o = df.copy()
    c = o["close"]
    for n in (9, 20, 21, 50):
        o[f"ema_{n}"] = ema(c, n)
    for n in (50, 200):
        o[f"sma_{n}"] = sma(c, n)
    o["rsi_14"] = rsi(c)
    o = o.join(macd(c))
    o = o.join(bollinger(c).add_prefix("bb_"))
    o["atr_14"] = atr(o)
    if intraday:
        o["vwap"] = vwap(o)
    return o


# --------------------------------------------------------------------------- fundamentals
def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and np.isfinite(x) else None


def fundamentals_snapshot(D, fund=None):
    """Headline numbers from screener.in data D (core.parse_screener) for the strategies and the AI summary.
    Keys (None when unavailable): pe, roe, roce, debt_to_equity, eps_cagr_3y, eps_cagr_5y, profit_cagr_3y, peg, fund_pct, fund_label."""
    snap = {k: None for k in ("pe", "roe", "roce", "debt_to_equity", "eps_cagr_3y", "eps_cagr_5y", "profit_cagr_3y", "peg", "fund_pct", "fund_label",
                              "growth_pct", "growth_years", "growth_state")}
    if fund and fund.get("available"):
        snap["fund_pct"], snap["fund_label"] = fund.get("pct"), fund.get("label")
    if not D:
        return snap
    top = D.get("top", {})
    first = lambda name: _num((top.get(name) or [None])[0])
    snap["pe"], snap["roe"], snap["roce"] = first("Stock P/E"), first("ROE"), first("ROCE")
    bs = D.get("bs", {})
    debt, eq, res = core.last(core.row(bs, "Borrowing")), core.last(core.row(bs, "Equity Capital")), core.last(core.row(bs, "Reserves"))
    if debt is not None and eq is not None and res is not None and (eq + res) > 0:
        snap["debt_to_equity"] = round(debt / (eq + res), 2)
    heads = D.get("ph", [])
    eps = [v for h, v in zip(heads, core.row(D.get("pl", {}), "EPS")) if str(h).upper() != "TTM"]
    for yrs, key in ((3, "eps_cagr_3y"), (5, "eps_cagr_5y")):
        if len(eps) > yrs and eps[-yrs - 1] and eps[-1] and eps[-yrs - 1] > 0 and eps[-1] > 0:
            snap[key] = round(((eps[-1] / eps[-yrs - 1]) ** (1 / yrs) - 1) * 100, 1)
    pg = D.get("rng", {}).get("Compounded Profit Growth", {})
    snap["profit_cagr_3y"] = _num(pg.get("3 Years"))
    g = snap["eps_cagr_3y"] if snap["eps_cagr_3y"] is not None else snap["profit_cagr_3y"]
    if g is not None:
        snap["growth_pct"], snap["growth_years"], snap["growth_state"] = g, 3, "growing" if g > 0 else "declining"
    else:
        # fall back to the yearly results we do have: EPS, then net profit, over the longest span available (3, 2 or 1 year)
        pl = D.get("pl", {})
        for rowname in ("EPS", "Net Profit"):
            ser = [v for h, v in zip(heads, core.row(pl, rowname)) if str(h).upper() != "TTM" and _num(v) is not None]
            for yrs in (3, 2, 1):
                if len(ser) > yrs:
                    a, b = ser[-yrs - 1], ser[-1]
                    if a > 0 and b > 0:
                        snap["growth_pct"], snap["growth_years"] = round(((b / a) ** (1 / yrs) - 1) * 100, 1), yrs
                        snap["growth_state"] = "growing" if b > a else "declining"
                    elif b <= 0:
                        snap["growth_state"] = "loss"
                    else:
                        snap["growth_state"] = "recovering"   # was loss-making, now profitable: growth % is meaningless
                    break
            if snap["growth_state"]:
                break
        g = snap["growth_pct"]
    if snap["pe"] and snap["pe"] > 0 and g and g > 0:
        snap["peg"] = round(snap["pe"] / g, 2)
    return snap
