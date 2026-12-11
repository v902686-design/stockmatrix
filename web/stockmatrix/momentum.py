"""Momentum breakout screen: trend alignment, a decoded base pattern, a volume-backed breakout, relative strength and a risk level.

analyze_df(df, bench)  metrics for one stock, or None when it does not qualify
build_tiers(...)       best 10 per market-cap tier (same tiers and liquidity floors as the golden crossover list)
breakdown(row)         plain-language trade-setup text built from the numbers (rules, not an AI)

Patterns (rule-based, so they are labelled as decoded, not certain): VCP, Cup and Handle, Bull Flag, multi-month Trendline breakout;
any other close above a 60-session high on strong volume is a plain Resistance breakout.
Technical research for education, not personal advice.
"""
import numpy as np

from . import goldencross as gcx
from . import indicators as ix

LOOKBACK = 60            # prior-high window that defines the breakout level
FRESH = 5                # a breakout counts as active for this many sessions
NEAR = 3.0               # % below the level that still counts as a set-up about to break
MAX_OFF_HIGH = 15.0      # % below the 52-week high allowed
VOL_OK, VOL_STRONG = 1.5, 2.0
TOP_N = 10
BUFFER = {"large": 0.5, "mid": 0.75, "small": 1.0}      # ATR buffer under the breakout level for the invalidation line


def _r(x, d=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


# ----------------------------------------------------------------------------- pattern rules
def _vcp(h, l, c, v):
    if len(c) < 60:
        return None
    seg = [slice(len(c) - 60 + 20 * i, len(c) - 60 + 20 * (i + 1)) for i in range(3)]
    rng = [(h[s].max() - l[s].min()) / c[s].mean() for s in seg]
    vol = [v[s].mean() for s in seg]
    top, bot = h[-60:].max(), l[-60:].min()
    if rng[0] > rng[1] > rng[2] and rng[2] <= 0.65 * rng[0] and vol[2] < vol[0] and (top - bot) / top <= 0.35 and c[-1] >= bot + 0.5 * (top - bot):
        return {"name": "VCP", "base_len": 60, "depth": round((top - bot) / top * 100, 1), "ranges": [round(x * 100, 1) for x in rng],
                "vol_dry": round(vol[2] / vol[0], 2), "base_low": float(bot)}
    return None


def _cup(h, l, c, v):
    w = min(120, len(c))
    if w < 40:
        return None
    H, L, C, V = h[-w:], l[-w:], c[-w:], v[-w:]
    p = int(np.argmax(H[:w // 2]))
    lo = p + int(np.argmin(L[p:]))
    if lo >= w - 8:
        return None
    r = lo + int(np.argmax(H[lo:]))
    depth = (H[p] - L[lo]) / H[p]
    pos = (lo - p) / max(1, (w - 1 - p))
    if not (0.12 <= depth <= 0.40 and 0.25 <= pos <= 0.75 and H[r] >= 0.9 * H[p]):
        return None
    handle = w - 1 - r
    pull = (H[r] - L[r:].min()) / H[r]
    if not (4 <= handle <= 30 and 0.02 <= pull <= 0.15 and V[r:].mean() < V[:r].mean()):
        return None
    return {"name": "Cup & Handle", "base_len": w - p, "depth": round(depth * 100, 1), "handle_days": handle, "handle_pullback": round(pull * 100, 1),
            "base_low": float(L[lo])}


def _flag(h, l, c, v):
    for f in range(5, 21):
        if len(c) < f + 26:
            break
        pole = slice(len(c) - f - 25, len(c) - f)
        fl = slice(len(c) - f, len(c))
        gain = (c[len(c) - f - 1] - l[pole].min()) / l[pole].min()
        depth = (h[fl].max() - l[fl].min()) / h[fl].max()
        if gain >= 0.20 and depth <= 0.15 and (h[fl].max() - l[fl].min()) <= 0.5 * (c[len(c) - f - 1] - l[pole].min()) \
                and v[fl].mean() < v[pole].mean() and c[-1] <= c[len(c) - f] * 1.03:
            return {"name": "Bull Flag", "base_len": f, "pole_gain": round(gain * 100, 1), "depth": round(depth * 100, 1), "base_low": float(l[fl].min())}
    return None


def _trendline(h, l, c, v, series_high):
    """Declining resistance through the last three swing highs that span at least 60 sessions, now closed above."""
    look = series_high.iloc[-200:]
    pv = ix.pivots(look, 5, 5, "high")
    if len(pv) < 3:
        return None
    pv = pv[-3:]
    ys = [float(look.iloc[i]) for i in pv]
    if not (ys[0] > ys[1] > ys[2]) or pv[-1] - pv[0] < 60:
        return None
    off = len(series_high) - len(look)
    x0, x1 = pv[0] + off, pv[-1] + off
    slope = (ys[-1] - ys[0]) / (x1 - x0)
    line = lambda x: ys[0] + slope * (x - x0)
    seg = range(x0, x1 + 1)
    if any(c[x] > line(x) * 1.01 for x in seg):                       # price closed above the line earlier: not a valid resistance
        return None
    n = len(c)
    if c[-1] > line(n - 1) * 1.005:
        return {"name": "Trendline breakout", "base_len": x1 - x0, "touches": 3, "line_now": float(line(n - 1)), "base_low": float(l[x0:].min())}
    return None


# ----------------------------------------------------------------------------- the screen
def analyze_df(df, bench=None):
    if df is None or len(df) < gcx.MIN_ROWS:
        return None
    c, h, l, v = (df[k].to_numpy(float) for k in ("close", "high", "low", "volume"))
    n = len(c)
    e20, s50, s200 = ix.ema(df["close"], 20), ix.sma(df["close"], 50), ix.sma(df["close"], 200)
    price = float(c[-1])
    if not (np.isfinite(s200.iloc[-1]) and e20.iloc[-1] > s50.iloc[-1] > s200.iloc[-1] and price > s50.iloc[-1]):
        return None
    hi52 = float(h[-252:].max())
    off_high = (hi52 - price) / hi52 * 100
    if off_high > MAX_OFF_HIGH:
        return None
    res = lambda i: float(h[i - LOOKBACK:i].max())
    b = None
    for i in range(n - FRESH, n):
        if c[i] > res(i) and (i == n - FRESH or c[i - 1] <= res(i)):
            b = i
            break
    status = "Breakout"
    if b is not None and price < res(b):                             # fell back under the level: the breakout failed
        return None
    if b is None:
        pivot = float(h[-LOOKBACK:].max())
        if not (pivot * (1 - NEAR / 100) <= price <= pivot):
            return None
        status, b = "Setup", n
    else:
        pivot = res(b)
    vol_ref = v[max(0, b - 20):b].mean() if b < n else v[-21:-1].mean()
    vx = float(v[b] / vol_ref) if b < n and vol_ref else (float(v[-1] / vol_ref) if vol_ref else None)
    bh, bl_, bc, bv = h[:b], l[:b], c[:b], v[:b]
    pat = _vcp(bh, bl_, bc, bv) or _cup(bh, bl_, bc, bv) or _flag(bh, bl_, bc, bv) or \
        (_trendline(h, l, c, v, df["high"]) if status == "Breakout" else None)
    if pat is None:
        if status == "Breakout" and vx and vx >= VOL_OK:
            seg = slice(max(0, b - LOOKBACK), b)
            pat = {"name": "Resistance breakout", "base_len": LOOKBACK, "depth": round((h[seg].max() - l[seg].min()) / h[seg].max() * 100, 1),
                   "base_low": float(l[seg].min())}
        else:
            return None
    atr = float(ix.atr(df).iloc[-1])
    rs = None
    if bench is not None and len(bench) > 130:
        bc_ = bench.to_numpy(float)
        rs = ((c[-1] / c[-127] - 1) - (bc_[-1] / bc_[-127] - 1)) * 100
    g = ix.sma(df["close"], 50) > ix.sma(df["close"], 200)
    gflip = g & ~g.shift(1, fill_value=False) & ix.sma(df["close"], 200).shift(1).notna()
    gsince = next((n - 1 - i for i in range(n - 1, n - 1 - gcx.POST_MAX - 1, -1) if bool(gflip.iloc[i])), None)
    height = min(pivot - pat["base_low"], pivot * 0.4)
    m = {"price": price, "status": status, "pattern": pat["name"], "detail": {k: v_ for k, v_ in pat.items() if k != "name"}, "pivot": round(pivot, 2),
         "since": 0 if b >= n else n - 1 - b, "vol_x": _r(vx), "rsi": _r(float(ix.rsi(df["close"]).iloc[-1]), 1), "adx": _r(float(ix.adx(df).iloc[-1]), 1),
         "atr": _r(atr), "rs_pp": _r(rs, 1), "off_high": round(off_high, 1), "hi52": round(hi52, 2), "ext_pct": round((price / pivot - 1) * 100, 1),
         "adv_cr": round(float((c * v)[-20:].mean()) / 1e7, 2), "golden_since": gsince, "height": round(height, 2),
         "targets": sorted({round(pivot + height, 2)} | ({round(hi52, 2)} if hi52 > price * 1.01 else set()))}
    return m


def score(m):
    """Momentum score 0-100, built from trend, pattern and breakout, momentum, and how stretched price already is."""
    p = 0
    p += 10 + (6 if m["off_high"] <= 10 else 3) + (4 if m["golden_since"] is not None else 0)
    p += 10 + (10 if m["status"] == "Breakout" else 4)
    vx = m["vol_x"] or 0
    p += 10 if vx >= VOL_STRONG else 7 if vx >= VOL_OK else 3 if vx >= 1.2 else 0
    r = m["rsi"]
    p += 0 if r is None else 10 if 55 <= r <= 72 else 5 if 72 < r <= 80 else 3 if 50 <= r < 55 else 0
    a = m["adx"] or 0
    p += 10 if a >= 25 else 6 if a >= 20 else 2 if a >= 15 else 0
    rs = m["rs_pp"]
    p += 0 if rs is None else 10 if rs >= 15 else 6 if rs > 0 else 0
    e = m["ext_pct"]
    p += 10 if e <= 8 else 5 if e <= 12 else 0
    return min(100, p)


def flags(m):
    out = []
    if m["status"] == "Breakout" and (m["vol_x"] or 0) < VOL_OK:
        out.append("needs volume confirmation")
    if m["status"] == "Setup":
        out.append("not broken out yet")
    if m["rsi"] is not None and m["rsi"] > 78:
        out.append("overheated (RSI above 78)")
    if m["ext_pct"] > 12:
        out.append("extended above the breakout level")
    if m["rs_pp"] is not None and m["rs_pp"] <= 0:
        out.append("lagging the market")
    return out


def row_for(rec, meta, tier, fund_pct=None, catalyst=None):
    s = score(rec)
    conv = s if fund_pct is None else round(0.75 * s + 0.25 * fund_pct)
    inv = max(rec["pivot"] - BUFFER[tier] * rec["atr"], rec["price"] - gcx.ATR_MULT[tier] * rec["atr"]) if rec["atr"] else rec["pivot"]
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "fund": fund_pct, "catalyst": catalyst, "conviction": conv, "score10": round(conv / 10, 1), "flags": flags(rec),
            "invalidation": round(inv, 2), "risk_pct": round((rec["price"] - inv) / rec["price"] * 100, 1)}


def build_tiers(records, universe, fund_lookup=None, enrich=None, top=TOP_N, shortlist=15):
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    tiers = {t: [] for t in gcx.TIERS}
    fl = fund_lookup or {}
    for rank, u in enumerate(ranked, 1):
        rec, t = records.get(u["symbol"]), gcx.tier_of(rank)
        if rec and rec["adv_cr"] >= gcx.FLOOR_CR[t]:
            f = fl.get(u["symbol"]) or {}
            tiers[t].append(row_for(rec, u, t, f.get("pct"), f.get("catalyst")))
    key = lambda r: (-r["conviction"], r["since"])
    for t in gcx.TIERS:
        tiers[t].sort(key=key)
        if enrich:
            head, rest = tiers[t][:shortlist], tiers[t][shortlist:]
            for r in head:
                if r["fund"] is None:
                    f = enrich(r["symbol"])
                    if f:
                        r.update(row_for(r, r, t, f.get("pct"), f.get("catalyst")))
            head.sort(key=key)
            tiers[t] = head + rest
        tiers[t] = tiers[t][:top]
    return tiers


def breakdown(r):
    """Plain-language set-up text for one row: base, why the breakout is (not yet) valid, targets and risk."""
    d, pat = r["detail"], r["pattern"]
    base = {"VCP": f"Three tightening swings (ranges {' > '.join(f'{x:g}%' for x in d.get('ranges', []))}) over about {d.get('base_len')} sessions, with volume drying up to "
                   f"{d.get('vol_dry', 0) * 100:.0f}% of the first swing. Each pullback was shallower than the last.",
            "Cup & Handle": f"A rounded base about {d.get('depth')}% deep over {d.get('base_len')} sessions, then a {d.get('handle_days')}-session handle that pulled back "
                            f"{d.get('handle_pullback')}% on lighter volume.",
            "Bull Flag": f"A sharp {d.get('pole_gain')}% advance, then a {d.get('base_len')}-session pause only {d.get('depth')}% deep on lower volume.",
            "Trendline breakout": f"A falling resistance line through three lower highs over {d.get('base_len')} sessions, now closed above (line near Rs {d.get('line_now', 0):,.2f}).",
            "Resistance breakout": f"A {LOOKBACK}-session range about {d.get('depth')}% deep, with price pushing through its high."}.get(pat, "")
    vx = r["vol_x"]
    if r["status"] == "Setup":
        valid = (f"Not a breakout yet: price is {abs(r['ext_pct']):.1f}% under the trigger of Rs {r['pivot']:,.2f}. Confirmation needed: a close above it on at least "
                 f"{VOL_OK:g}x the 20-day average volume.")
    elif vx and vx >= VOL_OK:
        valid = (f"Valid: it closed above Rs {r['pivot']:,.2f} {r['since']} session(s) ago on {vx:.1f}x average volume and is holding above it "
                 f"({r['ext_pct']:+.1f}% from the level).")
    else:
        valid = (f"Not fully confirmed: it closed above Rs {r['pivot']:,.2f} {r['since']} session(s) ago, but volume was only {vx or 0:.1f}x the average. "
                 f"A follow-through day on at least {VOL_OK:g}x volume, or a hold above the level, is still needed.")
    tg = ", ".join(f"Rs {t:,.2f}" for t in r["targets"])
    rs = "" if r["rs_pp"] is None else f" Six-month relative strength is {r['rs_pp']:+.1f} points against the market."
    return {"base": base, "valid": valid,
            "targets": f"Resistance and targets: {tg} (the measured move adds the base height of Rs {r['height']:,.2f} to the trigger; the second is the 52-week high when above price).",
            "risk": f"Invalidation: a close below Rs {r['invalidation']:,.2f} ({r['risk_pct']:.1f}% under price), which is the trigger less an ATR buffer or {gcx.ATR_MULT[r['tier']]:g} x ATR from price, whichever is tighter."
                    f"{rs}"}


def publish(cache, enrich=None, now=None):
    import time as _t
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    uni = [r for recs in idx["sectors"].values() for r in recs]
    recs = {}
    for u in uni:
        r = cache.get(f"gcrec:{u['symbol']}")
        if r and r.get("v") == 2 and r.get("mo"):
            recs[u["symbol"]] = r["mo"]
    scanned = sum(1 for u in uni if cache.get(f"gcrec:{u['symbol']}"))
    fl = {u["symbol"]: cache.get(f"gcfund:{u['symbol']}") for u in uni}
    out = {"built": now or _t.time(), "scanned": scanned, "tiers": build_tiers(recs, uni, {k: v for k, v in fl.items() if v}, enrich)}
    cache.set("mo:index", out, 5 * 86400)
    return out
