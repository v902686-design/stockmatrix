"""All 5 Yes: every stock whose entry-plan checklist passes all five questions, rebuilt after each close.

It runs inside the market scan (crossscan.py), on the same two years of daily candles it already fetches for every company, so it costs no extra
data call.  For each company and each plan period (1, 3, 6 months) it keeps a compact record of entryplan.checklist:

  1. in a buy zone  2. a clear stop  3. reward:risk >= 2  4. RSI below 70 (below 30 only in an uptrend or at weekly support)  5. no FOMO

publish() lists, per period and size group (large / mid / small, with the same liquidity floor as the other screens):
  picks  all five yes, best reward:risk first (an RSI dip-buy in an uptrend ranks first among equals)
  near   four of five, with the one that failed, so a stock one condition away is visible without being called a buy
"""
import time

from . import entryplan
from . import goldencross as gcx

PERIODS = (1, 3, 6)
TOP_N, NEAR_N = 25, 25


def _rec(pl):
    ck = pl.get("checklist") or {}
    items = ck.get("items") or []
    if not items:
        return None
    zone = next((t for t in pl["triggers"] if t["entry"][0] <= pl["price"] <= t["entry"][1] * 1.002), None)
    ref = zone or (pl["triggers"][0] if pl["triggers"] else {})
    tgt = next((x["price"] for x in ref.get("targets") or [] if x.get("price") and x["price"] > pl["price"]), ref.get("t1"))
    stop = ref.get("stop")
    rr = round((tgt - pl["price"]) / (pl["price"] - stop), 1) if tgt and stop and pl["price"] > stop and tgt > pl["price"] else None
    d = pl.get("daily") or {}
    return {"ok": bool(ck.get("ok")), "passed": ck.get("passed", 0), "failed": [i["q"] for i in items if not i["ok"]],
            "failed_detail": next((i["detail"] for i in items if not i["ok"]), None),
            "price": pl["price"], "zone": ({"case": zone["title"], "lo": zone["entry"][0], "hi": zone["entry"][1]} if zone else None),
            "stop": stop, "stop_pct": round((1 - stop / pl["price"]) * 100, 1) if stop else None, "target": tgt, "rr": rr,
            "rsi": d.get("rsi"), "rsi_dip": d.get("rsi_dip"), "gain_5d": d.get("gain_5d_pct"), "uptrend": d.get("uptrend"),
            "support": pl.get("support"), "resistance": pl.get("resistance"), "as_of": pl.get("as_of")}


def analyze_df(df):
    """{'1': rec, '3': rec, '6': rec, 'adv_cr': ...} for one company, or None without enough history."""
    if df is None or len(df) < 60:
        return None
    out = {}
    for m in PERIODS:
        try:
            pl = entryplan.plan(df, m)
        except Exception:
            pl = {}
        out[str(m)] = _rec(pl) if "price" in pl else None
    c, v = df["close"].to_numpy(float), df["volume"].to_numpy(float)
    out["adv_cr"] = round(float((c * v)[-20:].mean()) / 1e7, 2)
    return out


def _row(r, u, tier):
    return {"symbol": u["symbol"], "name": u.get("name") or u["symbol"], "sector": u.get("sector"), "industry": u.get("industry"), "tier": tier, **r}


def publish(cache, now=None):
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    uni = sorted((r for recs in idx["sectors"].values() for r in recs if r.get("mcap")), key=lambda r: -r["mcap"])
    out = {"built": now or time.time(), "scanned": 0, "periods": {}}
    per = {str(m): {"picks": {t: [] for t in gcx.TIERS}, "near": {t: [] for t in gcx.TIERS}} for m in PERIODS}
    for rank, u in enumerate(uni, 1):
        rec = (cache.get(f"gcrec:{u['symbol']}") or {}).get("ck")
        if not rec:
            continue
        out["scanned"] += 1
        t = gcx.tier_of(rank)
        if (rec.get("adv_cr") or 0) < gcx.FLOOR_CR[t]:
            continue
        for m in per:
            r = rec.get(m)
            if not r:
                continue
            if r["ok"]:
                per[m]["picks"][t].append(_row(r, u, t))
            elif r["passed"] == 4:
                per[m]["near"][t].append(_row(r, u, t))
    best = lambda r: (-(r.get("rr") or 0), not r.get("rsi_dip"), r.get("stop_pct") or 99)
    for m, g in per.items():
        for t in gcx.TIERS:
            g["picks"][t] = sorted(g["picks"][t], key=best)[:TOP_N]
            g["near"][t] = sorted(g["near"][t], key=best)[:NEAR_N]
        out["periods"][m] = g
    cache.set("ck:index", out, 5 * 86400)
    return out
