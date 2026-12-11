"""Today's market: index levels, top movers, sector performance and breadth, built from batch quotes.

There is no "gainers and losers" feed, so movers and breadth are computed from the quotes of every NSE equity.  Movers only
include stocks that traded at least MIN_TURNOVER_CR crore today, so illiquid names do not crowd out the list.
"""
from .market import is_market_open, now_ist

MIN_TURNOVER_CR = 10.0
TOP_N = 10
INDICES = [("Nifty 50", "NSE_INDEX|Nifty 50"), ("Bank Nifty", "NSE_INDEX|Nifty Bank"), ("Nifty Midcap 100", "NSE_INDEX|NIFTY MIDCAP 100"),
           ("Nifty Smallcap 100", "NSE_INDEX|NIFTY SMLCAP 100"), ("Sensex", "BSE_INDEX|SENSEX")]
# Index names follow NSE's naming and are unverified against the live instrument file: a miss just leaves that row out.
SECTORS = {"Banks": "NSE_INDEX|Nifty Bank", "IT": "NSE_INDEX|Nifty IT", "Pharma": "NSE_INDEX|Nifty Pharma", "Auto": "NSE_INDEX|Nifty Auto",
           "FMCG": "NSE_INDEX|Nifty FMCG", "Metals": "NSE_INDEX|Nifty Metal", "Energy": "NSE_INDEX|Nifty Energy", "Realty": "NSE_INDEX|Nifty Realty",
           "Infrastructure": "NSE_INDEX|Nifty Infra", "Financial services": "NSE_INDEX|Nifty Fin Service", "Media": "NSE_INDEX|Nifty Media",
           "PSU banks": "NSE_INDEX|Nifty PSU Bank", "Private banks": "NSE_INDEX|Nifty Pvt Bank", "Consumer durables": "NSE_INDEX|Nifty Consr Durbl",
           "Healthcare": "NSE_INDEX|Nifty Healthcare"}


def _sentiment(adv, dec):
    if adv + dec == 0:
        return "n/a"
    ratio = adv / dec if dec else float("inf")
    return "Bullish" if ratio >= 1.5 else "Bearish" if ratio <= 0.67 else "Mixed"


def snapshot(client, now=None):
    """-> {as_of, open, indices, gainers, losers, sectors, breadth}.  Raises when not a single quote could be read."""
    equities = client._load_instruments()["NSE"]                       # symbol -> [key, name, isin]
    by_key = {v[0]: (sym, v[1]) for sym, v in equities.items()}
    q = client.quotes(list(by_key))
    extra = {k for _, k in INDICES} | set(SECTORS.values())
    try:
        iq = client.quotes(sorted(extra))
    except Exception:                                                    # index quotes are a bonus, equities are the point
        iq = {}
    if not q and not iq:
        raise RuntimeError("no quotes returned")
    rows, adv, dec, unch = [], 0, 0, 0
    for key, d in q.items():
        sym, name = by_key[key]
        pct = d.get("pct")
        if pct is None:
            continue
        adv, dec, unch = adv + (pct > 0.005), dec + (pct < -0.005), unch + (abs(pct) <= 0.005)
        turnover = d["price"] * (d.get("volume") or 0) / 1e7
        if turnover >= MIN_TURNOVER_CR:
            rows.append({"symbol": sym, "name": name, "price": d["price"], "pct": pct})
    rows.sort(key=lambda r: r["pct"], reverse=True)
    gainers = [r for r in rows if r["pct"] > 0][:TOP_N]
    losers = [r for r in reversed(rows) if r["pct"] < 0][:TOP_N]
    pick = lambda items: [{"name": n, "price": iq[k]["price"], "pct": iq[k]["pct"]} for n, k in items if k in iq and iq[k].get("pct") is not None]
    sectors = sorted(pick(SECTORS.items()), key=lambda r: r["pct"], reverse=True)
    n = now or now_ist()
    return {"as_of": n.strftime("%d %b %Y, %H:%M IST"), "open": is_market_open(n), "indices": pick(INDICES),
            "gainers": gainers, "losers": losers, "sectors": sectors,
            "breadth": {"advances": adv, "declines": dec, "unchanged": unch,
                        "ratio": round(adv / dec, 2) if dec else None, "sentiment": _sentiment(adv, dec)}}
