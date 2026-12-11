"""Market overview and the scan-based screens."""
from fastapi import APIRouter, Depends

from stockmatrix import momentum, rsrank, service

from .. import deps
from ..jsonutil import out

router = APIRouter()

SCREEN_GROUPS = [
    ("Riding the trend", "Stocks whose price trend has turned up and is gathering pace.",
     [("market.golden_cross", "Trend Setters", "Golden crossover: 50-day crossed above the 200-day"), ("market.momentum", "Breakout Watch", "Momentum breakout: price breaking out on higher volume"),
      ("market.structure", "Staircase Climbers", "Higher top, higher bottom: swing highs and lows stepping up, with volume behind the climb")]),
    ("Short-term charts", "Candlestick patterns, breakouts and pullbacks on the daily chart: days to weeks, not years.",
     [("market.trader", "Chart Setups", "Bullish candlestick patterns, 20-day breakouts and pullbacks at a meaningful level"),
      ("market.trader_warn", "Weakness Signals", "Bearish candlestick patterns forming at a meaningful level"),
      ("market.smc", "Smart-Money Setups", "Break of structure with a liquidity sweep, order block or price gap")]),
    ("Unusual activity", "Stocks drawing far more trading than usual on an up day.",
     [("market.volume", "Volume Gainers", "Volume well above its 20-day average on a day the price closed higher")]),
    ("Comeback stories", "Stocks recovering after a long weak stretch.",
     [("market.reclaim", "Comeback Trail", "200-day reclaim: price back above the 200-day"), ("market.reversal", "First Light", "Early reversal: price back above the 50-day")]),
    ("Good business, fair price", "Business-quality checks together with a valuation check.",
     [("market.garp", "Sweet Spot", "GARP: quality and valuation checks together")]),
    ("Ready by the checklist", "Stocks where all five pre-buy questions are yes today.",
     [("market.checklist", "All 5 Yes", "In a buy zone, a clear stop, reward:risk 2 or more, RSI below 70, no FOMO")]),
]
SCREEN_FN = {"market.golden_cross": service.golden_cross, "market.momentum": service.momentum_picks, "market.reclaim": service.reclaim_picks,
             "market.reversal": service.reversal_picks, "market.volume": service.volume_gainer_picks, "market.structure": service.structure_picks, "market.trader": service.trader_picks,
             "market.trader_warn": service.trader_warn_picks, "market.smc": service.smc_picks, "market.garp": service.garp_picks,
             "market.checklist": service.checklist_picks}
TRADER = {"market.trader", "market.trader_warn", "market.smc"}
TRADER_ADVICE = {"score", "score10", "tech", "conviction", "fund", "catalyst", "stop", "risk", "risk_pct", "t1", "t2", "invalidation", "flags", "others", "target_swing"}
SCREEN_ID = {fid.split(".", 1)[1]: fid for fid in SCREEN_FN}               # 'golden_cross' -> 'market.golden_cross'


def _count(fid, g):
    if fid == "market.checklist":                                   # the 1-3 month plan's picks, the default view
        return sum(len(v) for v in (((g.get("periods") or {}).get("3") or {}).get("picks") or {}).values())
    return len(g.get("picks") or []) if fid == "market.garp" else sum(len(v) for v in (g.get("tiers") or {}).values())


def _with_breakdown(row):
    try:
        return {**row, "breakdown": momentum.breakdown(row)}
    except (KeyError, TypeError):                                  # an older stored scan without every field: show the row without the text
        return row


@router.get("/market")
def market(refresh: bool = False, ctx: deps.Ctx = Depends(deps.member)):
    """Index levels, movers, sectors and breadth.  Sections switched off for the caller's role are left out."""
    ctx.need("tab.market")
    try:
        mk = service.market_today(refresh=refresh and ctx.vis("market.indices"))
    except service.AnalysisError as e:
        return out({"market": None, "message": str(e)})
    mk = dict(mk)
    if not ctx.vis("market.indices"):
        mk["indices"] = []
    if not ctx.vis("market.movers"):
        mk["gainers"], mk["losers"] = [], []
    if not ctx.vis("market.sectors"):
        mk["sectors"] = []
    if not ctx.vis("market.breadth"):
        mk["breadth"] = None
    return out({"market": mk, "message": None})


@router.get("/screens")
def screens(ctx: deps.Ctx = Depends(deps.member)):
    """The lists this caller may open, grouped, with how many stocks each holds and when it was scanned."""
    ctx.need("tab.market")
    groups, built = [], []
    for title, about, items in SCREEN_GROUPS:
        rows = []
        for fid, name, desc in items:
            if not ctx.vis(fid):
                continue
            try:
                g = SCREEN_FN[fid]()
                count, ts = _count(fid, g), g.get("built")
            except service.AnalysisError:
                count, ts = None, None
            if ts:
                built.append(ts)
            rows.append({"id": fid.split(".", 1)[1], "feature": fid, "title": name, "about": desc, "count": count, "built": ts})
        if rows:
            groups.append({"title": title, "about": about, "screens": rows})
    return out({"groups": groups, "scanned": max(built) if built else None})


@router.get("/screens/{screen}")
def screen(screen: str, ctx: deps.Ctx = Depends(deps.member)):
    fid = SCREEN_ID.get(screen)
    if not fid:
        raise deps.fail(404, "not_found", "Unknown list.")
    ctx.need("tab.market")
    ctx.need(fid)
    data = SCREEN_FN[fid]()
    if fid == "market.momentum":                                   # the plain-language setup text for the top 3 of each size group
        data = {**data, "tiers": {t: [_with_breakdown(r) if i < 3 else r for i, r in enumerate(rows)] for t, rows in (data.get("tiers") or {}).items()}}
    if fid in TRADER and not ctx.advisory:                         # Standard users read what the chart shows, without a score, stop, targets or ranking cues
        strip = lambda tiers: {t: [{k: v for k, v in r.items() if k not in TRADER_ADVICE} for r in rows] for t, rows in (tiers or {}).items()}
        data = {**data, "tiers": strip(data.get("tiers")), **({"warn": strip(data["warn"])} if "warn" in data else {})}
    if ctx.advisory:                                               # relative strength rating (1-99) beside each stock, once the nightly ranking has been built
        cache = service.cache()
        tag = lambda tiers: {t: [({**r, "rs": (rsrank.lookup(cache, r.get("symbol")) or {}).get("rating")} if isinstance(r, dict) else r) for r in rows] for t, rows in (tiers or {}).items()}
        data = {**data, **({"tiers": tag(data["tiers"])} if data.get("tiers") else {}), **({"warn": tag(data["warn"])} if data.get("warn") else {})}
    return out({"id": screen, "data": ctx.words(data)})
