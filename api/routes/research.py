"""Stock Research: search, the full analysis, chart, quarterly results and the PDF report."""
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from fastapi.responses import Response

from stockmatrix import investor, fairvalue, features, level_plan, presenters, report, service

from .. import deps
from ..jsonutil import out

router = APIRouter()
IST = timezone(timedelta(hours=5, minutes=30))
RANGES = {"1M": 22, "3M": 64, "6M": 128, "1Y": 260}


@router.get("/search")
def search(q: str = Query("", max_length=60), limit: int = Query(8, ge=1, le=20), ctx: deps.Ctx = Depends(deps.member)):
    """Company or symbol search -> [{symbol, name}] (empty when the instrument list is not available)."""
    if len(q.strip()) < 1:
        return out({"results": []})
    return out({"results": [{"symbol": s, "name": n} for s, n in service.search(q, limit)]})


@router.get("/symbols")
def symbols(ctx: deps.Ctx = Depends(deps.member)):
    """Every listed symbol with its company name, for clients that filter locally (the list is large; clients should cache it)."""
    rows = []
    for item in service.symbol_options():
        s, _, n = item.partition(" — ")
        rows.append({"symbol": s, "name": n})
    return out({"symbols": rows})


def _analysis(symbol, exchange, basis, avg_price, ai, refresh, ctx):
    ctx.need("tab.research")
    if ai:
        ctx.need("research.tab.ai")
    res = service.analyze(symbol, exchange, avg_price, with_ai=ai, user=ctx.user, session=ctx.sid, refresh=refresh, basis=basis)
    return ctx.words(res)


@router.get("/stocks/{symbol}/ai-research")
def ai_research(symbol: str, exchange: str = "NSE", basis: str = "consolidated", run: bool = False, refresh: bool = False,
                ctx: deps.Ctx = Depends(deps.member)):
    """Claude's web research on what the scorecard does not cover: bull and bear case, growth and price drivers, events, thesis breakers, with
    sources.  run=false only returns today's shared report if one exists (free); run=true starts one (counts against the daily AI research limit)."""
    ctx.need("research.ai_research")
    if not run:
        from stockmatrix import ai_research as air
        sym = service.clean_symbol(symbol)
        hit = service.cache().get(f"airesearch:{sym}:{exchange}:{basis}:{service.now_ist().date().isoformat()}:{air.model()}")
        return out({"report": hit, "error": None, "cached": bool(hit), "available": bool(os.environ.get("ANTHROPIC_API_KEY"))})
    try:
        r = service.ai_research(symbol, exchange, basis, user=ctx.user, session=ctx.sid, refresh=refresh and ctx.role == "admin")
    except service.QuotaExceeded as e:
        raise deps.fail(429, "quota", str(e))
    return out({**r, "available": True})


@router.get("/stocks/{symbol}/ai-research/prompt")
def ai_research_prompt(symbol: str, exchange: str = "NSE", basis: str = "consolidated", ctx: deps.Ctx = Depends(deps.member)):
    """The same research brief as one prompt, to paste into the Claude app with web search switched on."""
    ctx.need("research.ai_research")
    return out({"prompt": service.ai_research_prompt(symbol, exchange, basis)})


class _Pasted(BaseModel):
    text: str = Field(..., max_length=200_000)


@router.post("/stocks/{symbol}/ai-research/import")
def ai_research_import(symbol: str, body: _Pasted, ctx: deps.Ctx = Depends(deps.member)):
    """Read a reply pasted back from the Claude app into the same report.  Shown to this user only: it is not cached or shared, because
    StockMatrix did not run the searches and cannot check the links."""
    ctx.need("research.ai_research")
    from stockmatrix import ai_research as air
    rep, err = air.from_pasted(body.text)
    if err:
        raise deps.fail(422, "bad_reply", err)
    return out({"report": rep, "error": None, "cached": False, "pasted": True, "available": True})


@router.get("/stocks/{symbol}")
def stock(symbol: str, exchange: str = "NSE", basis: str = "consolidated", avg_price: float = Query(None, gt=0), ai: bool = False, refresh: bool = False,
          ctx: deps.Ctx = Depends(deps.member)):
    res = _analysis(symbol, exchange, basis, avg_price, ai, refresh, ctx)
    tech, fund, con = res["technical"], res["fundamental"], res["conclusion"]
    if fund.get("fair_value") is not None:                         # the estimate is for Admin and Premium; Standard accounts get the multiples only, and only if an admin allows it
        fund["fair_value"] = (fund["fair_value"] if ctx.advisory else fairvalue.facts(fund["fair_value"])) if ctx.vis("research.fairvalue") else None
    try:
        data = service.price_series(res["symbol"], tech["exchange"])
        chart_err = None
    except service.AnalysisError as e:
        data, chart_err = None, str(e)
    lo, hi, chg = presenters.year_stats(data)
    tile = lambda t: {"label": t[0], "value": t[1], "sub": t[2]}
    view = {"year": {"low52": lo, "high52": hi, "day_change_pct": chg},
            "facts": [tile(t) for t in presenters.facts_items(fund, tech, lo, hi, tech["price"])],
            "kpis": [tile(t) for t in presenters.kpi_items(fund, tech) if t[0] not in presenters.FACT_KEYS and t[0] != "12-month return"],
            "plan": level_plan.decision_plan(con["decision"]) if con.get("decision") else level_plan.investor_plan(con["action"], tech["price"], tech.get("levels")),
            "report_allowed": features.report_allowed(ctx.vis),
            "history": presenters.history_notice((tech or {}).get("flags"))}
    return out({"result": res, "view": view, "chart": presenters.chart_payload(data) if data else None, "chart_error": chart_err,
                "watched": service.analytics().wl_has(ctx.uid, res["symbol"]), "hidden": sorted(ctx.hidden)})


@router.get("/stocks/{symbol}/plan")
def investor_plan(symbol: str, exchange: str = "NSE", basis: str = "consolidated", risk: str = "Moderate", years: float = Query(3, ge=1, le=30),
                  avg_price: float = Query(None, gt=0), ctx: deps.Ctx = Depends(deps.member)):
    """Your plan for a holding of at least one year, rebuilt from the cached analysis for the caller's risk profile, holding period and average price."""
    ctx.need("tab.research")
    ctx.need("research.plan")
    if risk not in level_plan.PACE:
        raise deps.fail(422, "invalid_input", "Risk profile must be Conservative, Moderate or Aggressive.")
    res = ctx.words(service.analyze(symbol, exchange, None, user=None, basis=basis))                 # the cached result; not counted against the daily limit
    tech, con = res["technical"], res["conclusion"]
    if con.get("decision"):                                       # Admin / Premium: the one decision, re-worked for this risk profile
        plan = level_plan.decision_plan(investor.decide(tech, res["fundamental"], risk), years=years, avg_price=avg_price)
    else:
        plan = level_plan.investor_plan(con["action"], tech["price"], tech.get("levels"), risk=risk, years=years, avg_price=avg_price)
    return out({"symbol": res["symbol"], "plan": plan, "years": level_plan.year_bucket(years), "risk": risk})


@router.get("/stocks/{symbol}/fair-value")
def fair_value_what_if(symbol: str, exchange: str = "NSE", basis: str = "consolidated", rate: float = Query(12.5, ge=8, le=20), roe: float = Query(None, ge=1, le=60),
                       terminal: float = Query(5.0, ge=2, le=7), ctx: deps.Ctx = Depends(deps.member)):
    """Recompute the fair value with the caller's own cost of equity, normalised ROE and terminal growth (percent).  Admin and Premium only."""
    ctx.need("tab.research")
    if not fairvalue.enabled():
        raise deps.fail(404, "not_found", "The fair value is not available.")
    ctx.need("research.fairvalue")
    if not ctx.advisory:
        raise deps.fail(403, "feature_hidden", "This part of the app is not available for your account.", feature="research.fairvalue")
    if rate <= terminal + 1:
        raise deps.fail(422, "invalid_input", "The discount rate must be at least one point above the terminal growth rate.")
    res = service.analyze(symbol, exchange, None, user=None, basis=basis)                       # the cached result; not counted against the daily limit
    fv = (res["fundamental"] or {}).get("fair_value") or {}
    if "inputs" not in fv:
        raise deps.fail(422, "analysis_error", fv.get("reason") or "No fair-value estimate is available for this stock.")
    val = fairvalue.value(fv["inputs"], rate=rate / 100, terminal=terminal / 100, roe=roe)
    if "reason" in val:
        raise deps.fail(422, "analysis_error", val["reason"])
    shown = fairvalue.view({"inputs": fv["inputs"], "base": val}, res["technical"].get("price"))
    if "base" not in shown:
        raise deps.fail(422, "analysis_error", shown["reason"])
    return out({"symbol": res["symbol"], **shown})


@router.get("/stocks/{symbol}/chart")
def chart(symbol: str, exchange: str = "NSE", range: str = "1Y", ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("research.chart")
    data = service.price_series(symbol, exchange)
    return out({"range": range if range in RANGES else "1Y", **presenters.chart_payload(data, RANGES.get(range, 260))})


@router.get("/stocks/{symbol}/quarterly")
def quarterly(symbol: str, basis: str = "consolidated", ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("research.tab.quarterly")
    q = service.quarterly_results(symbol, basis)
    return out({"basis": q["basis"], "periods": q["periods"], "rows": [{"label": k, "values": v} for k, v in q["rows"]]})


@router.get("/stocks/{symbol}/report.pdf")
def report_pdf(symbol: str, exchange: str = "NSE", basis: str = "consolidated", avg_price: float = Query(None, gt=0), ctx: deps.Ctx = Depends(deps.member)):
    """The full report as a PDF.  Needs the call, price levels and plan to be visible for the caller (they are printed in it)."""
    ctx.need("tab.research")
    if not features.report_allowed(ctx.vis):
        raise deps.fail(403, "feature_hidden", "The report is not available for your account.", feature="research.report")
    res = ctx.words(service.analyze(symbol, exchange, avg_price, user=None, basis=basis))         # same cached result; not counted against the daily limit
    try:
        data = service.price_series(res["symbol"], res["technical"]["exchange"])
    except service.AnalysisError:
        data = None
    now = datetime.now(IST)
    pdf = report.build_pdf(res, data, now)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="StockMatrix_{res["symbol"]}_{now:%Y%m%d}.pdf"'})
