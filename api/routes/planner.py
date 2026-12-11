"""Trade Planner (multi-horizon strategy analysis) and Sectors."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from stockmatrix import level_plan, outlook, service, sizing, strategy_engine, tradecall, wording

from .. import deps
from ..jsonutil import out

router = APIRouter()


PLAN_MONTHS = {"swing": 1, "positional": 3, "quarterly": 6, "longterm": 6}          # the entry plan's horizon for each planner horizon


@router.get("/planner/options")
def options(ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.planner")
    help_ = wording.HELP_ADVISORY if ctx.advisory else wording.HELP_NEUTRAL
    return out({"horizons": [{"id": k, "label": v["label"], "timeframe": v["tf"], "high_risk": v["high_risk"], "uses_fundamentals": v["fund_gate"], "plan_months": PLAN_MONTHS[k]}
                             for k, v in service.available_horizons().items()],
                "risk_profiles": [{"id": k, "about": v["about"], "base_position_pct": v["base_position_pct"]} for k, v in strategy_engine.RISK_PROFILES.items()],
                "defaults": {"horizon": "positional", "risk": "Moderate"}, "verdict_help": help_})


class PlanRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=60)
    horizon: str = "positional"
    risk: str = "Moderate"
    ai: bool = False
    sip_amount: float | None = Field(None, gt=0)
    refresh: bool = False


@router.post("/planner")
def plan(body: PlanRequest, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.planner")
    if body.ai:
        ctx.need("planner.ai")
    res = service.analyze_horizon(body.symbol, body.horizon, body.risk, with_ai=body.ai, user=ctx.user, session=ctx.sid, sip_amount=body.sip_amount, refresh=body.refresh)
    shown = ctx.words(res)
    plan_card = level_plan.planner_plan(shown) if ctx.vis("planner.plan") else None
    return out({"result": shown, "plan": ctx.words(plan_card) if plan_card else None, "hidden": sorted(ctx.hidden)})


class SizeRequest(BaseModel):
    capital: float
    risk_pct: float = 1.0
    entry: float
    stop: float


@router.post("/planner/size")
def size(body: SizeRequest, ctx: deps.Ctx = Depends(deps.member)):
    """Risk-first position size: quantity from the capital, the risk per trade and the entry-to-stop distance.  Pure arithmetic, no market data."""
    ctx.need("tab.planner")
    ctx.need("planner.plan")
    try:
        return out(sizing.size(body.capital, body.risk_pct, body.entry, body.stop))
    except ValueError as e:
        raise deps.fail(422, "invalid_input", str(e))


@router.get("/planner/charts")
def charts(symbol: str, exchange: str = "NSE", ctx: deps.Ctx = Depends(deps.member)):
    """Weekly (1 year) and daily (6 months) candlestick charts with the chart pattern, levels and a summary.
    Admin and Premium get the lean; an account that has been given the feature without verdicts gets patterns and levels only."""
    ctx.need("tab.planner")
    ctx.need("planner.charts")
    o = service.candle_outlook(symbol, exchange)
    return out({"symbol": service.clean_symbol(symbol), "advisory": ctx.advisory, **(({k: v for k, v in o.items() if k != "summary_plain"}) if ctx.advisory else outlook.plain(o))})


@router.get("/planner/entry-plan")
def entry_plan(symbol: str, exchange: str = "NSE", months: int = Query(3, ge=1, le=6), avg_cost: float | None = Query(None, gt=0),
               capital: float | None = Query(None, gt=0), risk_pct: float | None = Query(None, gt=0, le=sizing.MAX_RISK_PCT),
               risk: str = "Moderate", booking: str = "half", ctx: deps.Ctx = Depends(deps.member)):
    """What to do today and which triggers to wait for.  Admin and Premium only (feature planner.entry).
    With capital and risk_pct, every trigger also carries a risk-first position size (planner.plan feature), capped at the risk profile's
    largest single position.  score_levels (the profile's watch and buy levels) and investor (the 1-year call, when Research has it cached)
    let the screen fold everything into one trade call (tradecall.py)."""
    risk = risk if risk in strategy_engine.RISK_PROFILES else "Moderate"
    ctx.need("tab.planner")
    ctx.need("planner.entry")
    if months not in (1, 3, 6):
        raise deps.fail(422, "invalid_request", "Choose 1, 3 or 6 months.")
    pl = service.entry_plan(symbol, exchange, months, avg_cost, booking)
    if capital and risk_pct and ctx.vis("planner.plan") and pl.get("triggers"):
        trig = []
        for t in pl["triggers"]:
            mid = round((t["entry"][0] + t["entry"][1]) / 2, 2)
            try:
                sz = sizing.size(capital, risk_pct, mid, t["stop"], sizing.MAX_POSITION.get(risk))
            except ValueError as e:
                sz = {"error": str(e)}
            trig.append({**t, "entry_mid": mid, "sizing": sz})
        pl = {**pl, "triggers": trig}
    rp = strategy_engine.RISK_PROFILES[risk]
    pl = {**pl, "score_levels": {"watch_pct": rp["watch_pct"], "buy_pct": rp["buy_pct"], "risk": risk},
          "investor": service.investor_peek(symbol, exchange, risk) if ctx.vis("planner.call") else None}
    return out({"symbol": service.clean_symbol(symbol), **pl})


@router.get("/planner/orderflow")
def orderflow(symbol: str, range: str = "today", bar: int = 5, ctx: deps.Ctx = Depends(deps.member)):
    """Volume profile, footprint, delta and order-flow signals for one stock."""
    ctx.need("planner.orderflow")
    try:
        r = service.orderflow(symbol, range, bar)
    except service.AnalysisError as e:
        raise deps.fail(422, "unavailable", str(e))
    return out(r)


class _Rec(BaseModel):
    symbol: str


@router.post("/planner/orderflow/record")
def orderflow_record(body: _Rec, ctx: deps.Ctx = Depends(deps.member)):
    """Ask the recorder to capture this stock's live order flow for the rest of today."""
    ctx.need("planner.orderflow")
    from stockmatrix import flowstore
    sym = service.clean_symbol(body.symbol)
    if not sym:
        raise deps.fail(422, "bad_symbol", "Enter a valid NSE symbol.")
    ok, n = flowstore.request(service.cache(), sym)
    return out({"symbol": sym, "accepted": ok, "recording": n,
                "message": f"{sym} is on today's recording list. Live footprint starts within a minute, while the recorder is running." if ok
                else f"Today's recording list is full ({n} stocks). Ask an admin to raise STOCKMATRIX_FLOW_MAX."})


@router.get("/planner/overview")
def overview(symbol: str, risk: str = "Moderate", ctx: deps.Ctx = Depends(deps.member)):
    """Every view of one stock on one strip: the investor call (Research) and each horizon's verdict and set-up score, with one line on how they fit.
    Uses the same cached results as the individual screens, so the strip and the screens cannot disagree."""
    ctx.need("tab.planner")
    risk = risk if risk in strategy_engine.RISK_PROFILES else "Moderate"
    sym = service.clean_symbol(symbol)
    rows = []
    for hid, hz in service.available_horizons().items():
        try:
            r = service.analyze_horizon(sym, hid, risk, user=None, session=None)    # derived from a lookup already counted: no extra quota
            rows.append({"id": hid, "label": hz["label"], "verdict": r.get("verdict"), "score_pct": r.get("score_pct"),
                         "thresholds": r.get("thresholds"), "as_of": str(r.get("as_of", ""))[:10]})
        except Exception as e:                                  # one horizon failing must not hide the others
            rows.append({"id": hid, "label": hz["label"], "verdict": None, "score_pct": None, "error": str(e)[:120]})
    inv = service.investor_peek(sym, "NSE", risk, compute=True)
    adv = ctx.advisory and ctx.vis("planner.call")
    return out({"symbol": sym, "risk": risk, "investor": {"call": inv["call"], "business": inv["business"], "trend": inv["trend"], "entry": inv["entry"]} if inv and adv else None,
                "horizons": rows if adv else [{k: v for k, v in x.items() if k != "verdict"} for x in rows],
                "summary": tradecall.synthesis(inv["call"] if inv else None, rows) if adv else None})


@router.get("/planner/investor")
def investor_plan(symbol: str, exchange: str = "NSE", risk: str = "Moderate", ctx: deps.Ctx = Depends(deps.member)):
    """The plan for the long-term horizon: the same investor decision as Research (one 200-DMA exit line, one buy level), not a swing plan."""
    ctx.need("tab.planner")
    risk = risk if risk in strategy_engine.RISK_PROFILES else "Moderate"
    d = service.investor_peek(symbol, exchange, risk, compute=True)
    if d is None:
        raise deps.fail(503, "unavailable", "The long-term plan could not be worked out for this stock right now.")
    return out({"symbol": service.clean_symbol(symbol), "decision": d if ctx.advisory else None})


@router.get("/sectors")
def sectors(ctx: deps.Ctx = Depends(deps.member)):
    """All sectors (from the stored sector list), with today's move where the market snapshot has one, and the leading/lagging performance list."""
    ctx.need("tab.sectors")
    names = [t for _, t in service.sector_children("")]
    move = {}
    try:
        if ctx.vis("market.sectors"):
            move = {s["name"]: s["pct"] for s in service.market_today().get("sectors", [])}
    except service.AnalysisError:
        pass
    return out({"sectors": [{"path": n, "title": n, "pct": move.get(n)} for n in names], "performance": [{"name": k, "pct": v} for k, v in move.items()]})


@router.get("/sectors/industries")
def industries(path: str = Query(..., min_length=1), ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.sectors")
    return out({"industries": [{"path": p, "title": t} for p, t in service.sector_children(path)]})


@router.get("/sectors/companies")
def companies(path: str = Query(..., min_length=1), ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.sectors")
    rows = service.sector_constituents(path)
    pes = sorted(r["pe"] for r in rows if r.get("pe") is not None)
    mid = len(pes) // 2
    median = None if not pes else (pes[mid] if len(pes) % 2 else (pes[mid - 1] + pes[mid]) / 2)
    return out({"companies": rows, "summary": {"count": len(rows), "median_pe": median, "total_mcap_cr": sum(r.get("mcap") or 0 for r in rows)}})
