"""Candle Outlook: reads the last six months of candles on the daily chart and the weekly chart and says which way the chart is leaning.

It is a reading of what price has been doing, not a forecast: nobody can predict a stock, and a lean can change with one close.
Each timeframe gets a score from -100 (clearly down) to +100 (clearly up) from four parts:
  trend structure  30  swing highs and lows (higher highs + higher lows = up), and price against its medium and long averages
  candle pressure  25  the recent candles: how many closed up, how strong the bodies were, where each closed inside its range, weighted by volume
  patterns         25  candlestick patterns (the 20 in candles.py) when the move into them fits, recent ones count more, plus the larger chart pattern
chart pattern        the overall shape from the swings: head and shoulders (and inverse), double top / bottom, ascending / descending / converging
                     triangle, breakout or breakdown of the window's range, trend, or sideways range.  Reversal shapes give targets by measured move.
  momentum         20  RSI and where the close sits in the six-month range
>= +25 leans up, <= -25 leans down, otherwise sideways.  Confidence is how many parts agree, and the daily and weekly views are compared.
Daily uses 126 sessions (6 months), weekly uses 52 weeks (1 year); averages are 50/200 days on the daily chart and 10/30 weeks on the weekly chart.

analyze(daily_df)   -> {'daily': view, 'weekly': view, 'alignment': ...}, or {'reason'}
plain(out)          what a Standard account may see: patterns and levels, with no lean, score, confidence or alignment

Technical research for education, not personal advice.
"""
import numpy as np

from . import candles as cd
from . import indicators as ix
from . import structure as st

WINDOWS = {"daily": 126, "weekly": 52}
AVGS = {"daily": (50, 200), "weekly": (10, 30)}
MIN_ROWS = {"daily": 140, "weekly": 60}                    # the window plus what the long average needs to start
LEAN = 25
PART_MAX = {"trend": 30, "pressure": 25, "patterns": 25, "momentum": 20}
LABEL = {"trend": "Trend structure", "pressure": "Candle pressure", "patterns": "Patterns", "momentum": "Momentum"}


def _r(x, d=2):
    return None if x is None else round(float(x), d)


def _clip(x, lim=1.0):
    return max(-lim, min(lim, x))


def _trend(df, tf, sw, a, b):
    """-1..+1 and the facts behind it."""
    c = df["close"].to_numpy(float)
    n = len(c)
    facts, pts = [], []
    recent = [s for s in sw if s[0] >= n - WINDOWS[tf]]
    hs, ls = [s[2] for s in recent if s[1] == "H"][-3:], [s[2] for s in recent if s[1] == "L"][-3:]
    if len(hs) >= 2 and len(ls) >= 2:
        up = int(hs[-1] > hs[-2]) + int(ls[-1] > ls[-2])
        dn = int(hs[-1] < hs[-2]) + int(ls[-1] < ls[-2])
        pts.append((up - dn) / 2)
        facts.append("Higher highs and higher lows" if up == 2 else "Lower highs and lower lows" if dn == 2 else "Swing highs and lows are mixed")
    sa, sb = ix.sma(df["close"], a).to_numpy(float), ix.sma(df["close"], b).to_numpy(float)
    if np.isfinite(sa[-1]):
        pts.append(1.0 if c[-1] > sa[-1] else -1.0)
        facts.append(f"Close {'above' if c[-1] > sa[-1] else 'below'} the {a}-{'day' if tf == 'daily' else 'week'} average")
    if np.isfinite(sb[-1]):
        slope = sb[-1] - sb[-11] if n > b + 11 and np.isfinite(sb[-11]) else 0.0
        pts.append(_clip((1.0 if c[-1] > sb[-1] else -1.0) * 0.6 + (0.4 if slope > 0 else -0.4 if slope < 0 else 0)))
        facts.append(f"Close {'above' if c[-1] > sb[-1] else 'below'} the {b}-{'day' if tf == 'daily' else 'week'} average, which is {'rising' if slope > 0 else 'falling' if slope < 0 else 'flat'}")
    return (float(np.mean(pts)) if pts else 0.0), facts


def _pressure(df, tf):
    k = 20 if tf == "daily" else 8
    d = df.iloc[-k:]
    o, h, l, c, v = (d[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume"))
    atr = float(ix.atr(df).iloc[-1])
    if not np.isfinite(atr) or atr <= 0:
        return 0.0, []
    rng = np.where(h - l > 0, h - l, np.nan)
    clv = np.nan_to_num(((c - l) - (h - c)) / rng)                      # +1 closed on the high, -1 closed on the low
    body = np.clip((c - o) / atr, -1.5, 1.5) / 1.5
    w = v / v.mean() if v.mean() > 0 else np.ones(len(v))
    score = float(np.average(0.5 * clv + 0.5 * body, weights=np.clip(w, 0.3, 3)))
    ups = int((c > o).sum())
    unit = "sessions" if tf == "daily" else "weeks"
    return _clip(score * 1.6), [f"{ups} of the last {k} {unit} closed up", "Closes are near the high of the range" if clv.mean() > 0.25 else "Closes are near the low of the range" if clv.mean() < -0.25 else "Closes sit mid-range"]


def _patterns(df, tf):
    """-> (score, list of the patterns that count).  A pattern counts when the move into it fits (down before a bullish reversal, up before a bearish one)."""
    o, h, l, c = (df[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    atr = ix.atr(df).to_numpy(float)
    sa = ix.sma(df["close"], AVGS[tf][0]).to_numpy(float)
    n, look = len(c), 10
    found, tot = [], 0.0
    for i in range(n - look, n):
        if not np.isfinite(atr[i]) or atr[i] <= 0 or i < 12:
            continue
        mv = (c[i] - c[i - 8]) / c[i - 8]
        for name, bias, bars, need in cd.shapes_at(o, h, l, c, i, atr[i]):
            ok = ((need == "down" and mv < -0.02) or (need == "up" and mv > 0.02)
                  or (need == "uptrend" and np.isfinite(sa[i]) and c[i] > sa[i]) or (need == "downtrend" and np.isfinite(sa[i]) and c[i] < sa[i]))
            if not ok:
                continue
            age = n - 1 - i
            wt = cd.BASE.get(name, 12) / 18 * 0.85 ** age
            tot += wt if bias == "bull" else -wt
            found.append({"name": name, "bias": bias, "age": age, "date": str(df.index[i])[:10], "candles": bars})
    found.sort(key=lambda f: f["age"])
    return _clip(tot / 1.5), found[:6]


def _momentum(df, tf):
    c = df["close"]
    r = float(ix.rsi(c).iloc[-1])
    w = df.iloc[-WINDOWS[tf]:]
    lo, hi = float(w["low"].min()), float(w["high"].max())
    pos = (float(c.iloc[-1]) - lo) / (hi - lo) if hi > lo else 0.5
    rs = _clip((r - 50) / 20) if np.isfinite(r) else 0.0
    return _clip(0.5 * rs + 0.5 * (pos - 0.5) * 2), [f"RSI {r:.0f}" if np.isfinite(r) else "RSI n/a", f"Close is at {pos * 100:.0f}% of the six-month range"]


def _chart_pattern(df, sw, tf):
    """The overall chart shape from the swing points, or None.  bias is 'bull', 'bear' or None; status is Forming or Confirmed."""
    n = len(df)
    c, h, l = (df[x].to_numpy(float) for x in ("close", "high", "low"))
    p, win = float(c[-1]), WINDOWS[tf]
    rec = [s for s in sw if s[0] >= n - win]
    H, L = [s for s in rec if s[1] == "H"], [s for s in rec if s[1] == "L"]
    sep = 10 if tf == "daily" else 4
    unit = "sessions" if tf == "daily" else "weeks"
    near = lambda a, b, t: abs(a - b) / max(a, b) <= t
    fresh = lambda i: i >= n - int(win * 0.7)

    def pat(name, bias, status, text, implication, level=None, target=None):
        return {"name": name, "bias": bias, "status": status, "text": text, "implication": implication, "level": _r(level), "target": _r(target)}

    if len(H) >= 3 and fresh(H[-1][0]):                                                      # head and shoulders
        a, b, d = H[-3:]
        lows = [x[2] for x in L if a[0] < x[0] < d[0]]
        if lows and b[2] > max(a[2], d[2]) * 1.03 and near(a[2], d[2], 0.06) and p < b[2]:
            neck = min(lows)
            return pat("Head and shoulders", "bear", "Confirmed" if p < neck else "Forming",
                       f"Three peaks, the middle one highest (about {b[2]:,.2f}), with a neckline near {neck:,.2f}.",
                       f"Usually read as a top forming; confirmed by a close below {neck:,.2f}.", neck, neck - (b[2] - neck))
    if len(L) >= 3 and fresh(L[-1][0]):                                                      # inverse head and shoulders
        a, b, d = L[-3:]
        highs = [x[2] for x in H if a[0] < x[0] < d[0]]
        if highs and b[2] < min(a[2], d[2]) * 0.97 and near(a[2], d[2], 0.06) and p > b[2]:
            neck = max(highs)
            return pat("Inverse head and shoulders", "bull", "Confirmed" if p > neck else "Forming",
                       f"Three troughs, the middle one lowest (about {b[2]:,.2f}), with a neckline near {neck:,.2f}.",
                       f"Usually read as a bottom forming; confirmed by a close above {neck:,.2f}.", neck, neck + (neck - b[2]))
    if len(H) >= 2 and len(L) >= 2 and len(H) + len(L) >= 5:                                  # triangles (five swings or more, so a double top / bottom is not mistaken for one)
        h1, h2, l1, l2 = H[-2][2], H[-1][2], L[-2][2], L[-1][2]
        flat_h, flat_l = near(h1, h2, 0.025), near(l1, l2, 0.025)
        if flat_h and l2 > l1 * 1.02 and l2 * 0.99 <= p <= h2 * 1.03:
            top = (h1 + h2) / 2
            return pat("Ascending triangle", "bull", "Confirmed" if p > top else "Forming", f"Highs level near {top:,.2f} while lows keep rising.",
                       f"Usually read as building pressure; confirmed by a close above {top:,.2f}.", top)
        if flat_l and h2 < h1 * 0.98 and l2 * 0.97 <= p <= h2 * 1.01:
            bot = (l1 + l2) / 2
            return pat("Descending triangle", "bear", "Confirmed" if p < bot else "Forming", f"Lows level near {bot:,.2f} while highs keep falling.",
                       f"Usually read as building pressure downward; confirmed by a close below {bot:,.2f}.", bot)
        if h2 < h1 * 0.98 and l2 > l1 * 1.02 and l2 < p < h2:
            return pat("Converging triangle", None, "Forming", f"Highs are falling and lows rising, squeezing price between {l2:,.2f} and {h2:,.2f}.",
                       "A squeeze like this usually ends in a move out of the range; the direction is not known in advance.", None)
    if len(H) >= 2 and fresh(H[-1][0]):                                                      # double top
        a, b = H[-2:]
        lows = [x[2] for x in L if a[0] < x[0] < b[0]]
        if lows and b[0] - a[0] >= sep and near(a[2], b[2], 0.03) and min(lows) < min(a[2], b[2]) * 0.96 and p < max(a[2], b[2]) * 1.01:
            neck = min(lows)
            return pat("Double top", "bear", "Confirmed" if p < neck else "Forming",
                       f"Two peaks near {(a[2] + b[2]) / 2:,.2f}, {b[0] - a[0]} {unit} apart, with a dip to {neck:,.2f} between them.",
                       f"Usually read as a top; confirmed by a close below {neck:,.2f}.", neck, neck - (max(a[2], b[2]) - neck))
    if len(L) >= 2 and fresh(L[-1][0]):                                                      # double bottom
        a, b = L[-2:]
        highs = [x[2] for x in H if a[0] < x[0] < b[0]]
        if highs and b[0] - a[0] >= sep and near(a[2], b[2], 0.03) and max(highs) > max(a[2], b[2]) * 1.04 and p > min(a[2], b[2]) * 0.99:
            neck = max(highs)
            return pat("Double bottom", "bull", "Confirmed" if p > neck else "Forming",
                       f"Two troughs near {(a[2] + b[2]) / 2:,.2f}, {b[0] - a[0]} {unit} apart, with a rally to {neck:,.2f} between them.",
                       f"Usually read as a bottom; confirmed by a close above {neck:,.2f}.", neck, neck + (neck - min(a[2], b[2])))
    if n > win + 1:                                                                          # breakout / breakdown of the window's range
        hi, lo = float(h[-win - 1:-1].max()), float(l[-win - 1:-1].min())
        if p > hi:
            return pat("Breakout to a new high", "bull", "Confirmed", f"The close is above the highest high of the last {win} {unit} ({hi:,.2f}).",
                       "Reads as strength while price holds above that level.", hi)
        if p < lo:
            return pat("Breakdown to a new low", "bear", "Confirmed", f"The close is below the lowest low of the last {win} {unit} ({lo:,.2f}).",
                       "Reads as weakness while price stays below that level.", lo)
    if len(H) >= 2 and len(L) >= 2:                                                          # trend or range
        up = int(H[-1][2] > H[-2][2]) + int(L[-1][2] > L[-2][2])
        dn = int(H[-1][2] < H[-2][2]) + int(L[-1][2] < L[-2][2])
        if up == 2:
            return pat("Uptrend", "bull", "Established", "Each swing high and swing low is higher than the one before.", "The trend holds while price stays above the last swing low.", L[-1][2])
        if dn == 2:
            return pat("Downtrend", "bear", "Established", "Each swing high and swing low is lower than the one before.", "The trend holds while price stays below the last swing high.", H[-1][2])
    w = df.iloc[-win:]
    top, bot = float(w["high"].max()), float(w["low"].min())
    if bot > 0 and (top - bot) / bot <= (0.22 if tf == "daily" else 0.35):
        return pat("Sideways range", None, "Established", f"Price has stayed between {bot:,.2f} and {top:,.2f}.", "A close outside the range would end it.", None)
    return None


def _levels(df, sw, tf):
    p = float(df["close"].iloc[-1])
    n = len(df)
    recent = [s for s in sw if s[0] >= n - WINDOWS[tf]]
    below = [s[2] for s in recent if s[1] == "L" and s[2] < p]
    above = [s[2] for s in recent if s[1] == "H" and s[2] > p]
    return _r(max(below)) if below else None, _r(min(above)) if above else None


def _series(df, tf, sw, pats):
    """Candles for the window, the two averages, the swing points and the candlestick-pattern markers, ready to draw."""
    win, n = WINDOWS[tf], len(df)
    d, off = df.iloc[-win:], n - win
    a, b = AVGS[tf]
    ma = lambda k: [None if not np.isfinite(x) else round(float(x), 2) for x in ix.sma(df["close"], k).to_numpy(float)[-win:]]
    dates = [str(x)[:10] for x in d.index]
    at = {x: i for i, x in enumerate(dates)}
    return {"dates": dates, **{k: [round(float(x), 2) for x in d[c].to_numpy(float)] for k, c in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))},
            "v": [int(x) for x in d["volume"].to_numpy(float)], "ma": [{"name": f"{a}-{'day' if tf == 'daily' else 'week'} average", "values": ma(a)},
                                                                      {"name": f"{b}-{'day' if tf == 'daily' else 'week'} average", "values": ma(b)}],
            "swings": [{"i": x[0] - off, "kind": x[1], "price": _r(x[2])} for x in sw if x[0] >= off],
            "markers": [{"i": at[p["date"]], "name": p["name"], "bias": p["bias"]} for p in pats if p["date"] in at]}


def view(df, tf):
    """One timeframe's reading, or {'reason'} when there is too little history."""
    if df is None or len(df) < MIN_ROWS[tf]:
        return {"reason": f"Not enough {'daily' if tf == 'daily' else 'weekly'} history for this reading."}
    a, b = AVGS[tf]
    sw = st.swings(df, 3, 3, 1.0)
    t, tf_ = _trend(df, tf, sw, a, b)
    pr, pf = _pressure(df, tf)
    pa, pats = _patterns(df, tf)
    mo, mf = _momentum(df, tf)
    cp = _chart_pattern(df, sw, tf)
    if cp and cp["bias"] and cp["status"] != "Established":                          # trends are already scored under trend structure
        pa = _clip(pa + (0.6 if cp["bias"] == "bull" else -0.6) * (1.0 if cp["status"] == "Confirmed" else 0.6))
    raw = {"trend": t, "pressure": pr, "patterns": pa, "momentum": mo}
    parts = [{"id": k, "name": LABEL[k], "score": round(v * PART_MAX[k]), "max": PART_MAX[k], "facts": f}
             for (k, v), f in zip(raw.items(), (tf_, pf, ([f"Chart pattern: {cp['name']} ({cp['status'].lower()})"] if cp else []) + [f"{x['name']} ({x['age']} {'sessions' if tf == 'daily' else 'weeks'} ago)" for x in pats] or ["No candlestick pattern in the last 10 candles"], mf))]
    score = int(sum(p["score"] for p in parts))
    direction = "Up" if score >= LEAN else "Down" if score <= -LEAN else "Sideways"
    signs = [np.sign(v) for v in raw.values() if abs(v) >= 0.15]
    agree = sum(1 for s in signs if s == np.sign(score)) if score else 0
    conf = "High" if direction != "Sideways" and agree >= 4 else "Medium" if direction != "Sideways" and agree >= 3 else "Low"
    sup, res = _levels(df, sw, tf)
    c = df["close"]
    w = df.iloc[-WINDOWS[tf]:]
    unit = "daily" if tf == "daily" else "weekly"
    lean = f"leans {direction.lower()} ({conf.lower()} confidence)" if direction != "Sideways" else f"has no clear lean yet (score {score:+d}; it takes {LEAN} or more to lean up, or {-LEAN} or less to lean down)"
    summary = (f"The {unit} chart {lean}" + (f" and shows {_a(cp['name'])}" if cp else "")
               + (f"; the latest candle signal is {pats[0]['name'].lower()}." if pats else "."))
    return {"direction": direction, "score": score, "confidence": conf, "summary": summary, "chart_pattern": cp, "parts": parts, "patterns": pats, "support": sup, "resistance": res,
            "price": _r(c.iloc[-1]), "change_pct": _r((c.iloc[-1] / w["close"].iloc[0] - 1) * 100, 1), "high": _r(w["high"].max()), "low": _r(w["low"].min()),
            "candles": len(w), "as_of": str(df.index[-1])[:10], "series": _series(df, tf, sw, pats),
            "change_view": (f"A close below {sup:,.2f} would weaken this reading." if direction == "Up" and sup else
                            f"A close above {res:,.2f} would weaken this reading." if direction == "Down" and res else
                            f"A close beyond {res:,.2f} or {sup:,.2f} would settle the sideways range." if direction == "Sideways" and sup and res else None)}


def _a(name):
    return f"{'an' if name[0] in 'AEIOUaeiou' else 'a'} {name.lower()}"


def _summary(o):
    """The closing summary for Admin and Premium: the lean on each chart, the pattern, the levels and what would change it."""
    out = [o["alignment_text"]] if o.get("alignment_text") else []
    for tf, name in (("weekly", "Weekly (1 year)"), ("daily", "Daily (6 months)")):
        v = o[tf]
        if "direction" not in v:
            continue
        cp = v["chart_pattern"]
        line = f"{name}: {v['summary']}"
        if cp and cp.get("implication"):
            line += f" {cp['text']} {cp['implication']}"
        if v.get("change_view"):
            line += f" {v['change_view']}"
        out.append(line)
    return out


def _summary_plain(o):
    """The same for a Standard account: what the chart shows, with no lean and no implication."""
    out = []
    for tf, name in (("weekly", "Weekly (1 year)"), ("daily", "Daily (6 months)")):
        v = o[tf]
        if "direction" not in v:
            continue
        cp, pats = v["chart_pattern"], v["patterns"]
        line = f"{name}: " + (f"shows {_a(cp['name'])} ({cp['status'].lower()}). {cp['text']}" if cp else "no clear chart pattern.")
        line += f" Nearest support {v['support']:,.2f}." if v["support"] is not None else ""
        line += f" Nearest resistance {v['resistance']:,.2f}." if v["resistance"] is not None else ""
        line += f" Latest candlestick pattern: {pats[0]['name']}." if pats else ""
        out.append(line)
    return out


def analyze(daily_df):
    """Daily and weekly readings from one daily frame (the weekly candles are built from it)."""
    if daily_df is None or len(daily_df) < MIN_ROWS["daily"]:
        return {"reason": "Not enough price history to read the chart."}
    d, w = view(daily_df, "daily"), view(ix.resample(daily_df, "W-FRI"), "weekly")
    if "direction" in d and "direction" in w:
        al = ("Aligned" if d["direction"] == w["direction"] else
              "Mixed" if "Sideways" in (d["direction"], w["direction"]) else "Opposed")
        txt = {"Aligned": f"Daily and weekly charts both lean {d['direction'].lower()}.",
               "Mixed": "One chart leans a direction and the other is sideways, so the lean is less settled.",
               "Opposed": "The daily and weekly charts point opposite ways: the shorter move is against the longer one."}[al]
    else:
        al, txt = None, None
    out = {"daily": d, "weekly": w, "alignment": al, "alignment_text": txt, "note": "A reading of recent candles, not a forecast. It can change with a single close."}
    out["summary"] = _summary(out)
    out["summary_plain"] = _summary_plain(out)
    return out


def plain(o):
    """The Standard account's version: what the candles show, with no lean, score, confidence or alignment."""
    if not o or "daily" not in o:
        return o

    def one(v):
        if "direction" not in v:
            return v
        cp = v.get("chart_pattern")
        return {"chart_pattern": {k: cp[k] for k in ("name", "status", "text", "level")} if cp else None,
                "patterns": [{k: p[k] for k in ("name", "age", "date", "candles")} for p in v["patterns"]], "support": v["support"], "resistance": v["resistance"],
                "price": v["price"], "change_pct": v["change_pct"], "high": v["high"], "low": v["low"], "candles": v["candles"], "as_of": v["as_of"],
                "series": ({**v["series"], "markers": [{k: m[k] for k in ("i", "name")} for m in v["series"]["markers"]]} if v.get("series") else None),
                "facts": [f for p in v["parts"] if p["id"] in ("trend", "momentum") for f in p["facts"]]}
    return {"daily": one(o["daily"]), "weekly": one(o["weekly"]), "summary": o.get("summary_plain", []), "note": "What the recent candles show, for study. Not advice."}
