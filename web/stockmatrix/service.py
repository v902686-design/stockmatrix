"""Application service: what the Streamlit UI (and a future FastAPI layer) calls.

analyze(symbol, ...) returns one dict with everything the UI needs.  Heavy work is cached:
  analysis:SYM:EXCH            technical + fundamental result   (15 min while market open, else until next open)
  ai:SYM:EXCH:DATE:ACTION      Claude summary, ONE per stock per day per verdict, shared by all users
  chart:SYM                    close prices for the price chart
Per-user data (average buy price) is never cached: the holding advice is recomputed from the cached numbers.
"""
import sys
import copy
import os
import re
import time

from . import ai_summarizer, brand, core, garp, investor, marketboard, provider, quarters, strategy_engine, upstox_client
from .analytics import Analytics
from .cache import Cache
from .market import cache_ttl, is_market_open, now_ist
from .marketdata import DataUnavailable, MarketData

SYMBOL_RE = re.compile(r"^[A-Z0-9&\-]{1,20}$")
_cache = None
_analytics = None


class AnalysisError(Exception):
    """User-presentable failure (bad symbol, data source down).  Never cached."""


class QuotaExceeded(AnalysisError):
    """The user used up today's allowance (protects Upstox / AI capacity)."""


def limits():
    """Per-user daily allowances (admins are exempt).  Tune with env vars."""
    return {"analyses": int(os.environ.get("DAILY_ANALYSIS_LIMIT", 50)), "ai": int(os.environ.get("DAILY_AI_LIMIT", 10))}


def _tag():
    """Which data setup is active. It is part of every cache key, so results computed from Yahoo are never reused after Upstox is switched on (or the reverse)."""
    return "up" if core.PRICE_HOOK else "yh"


def _k(kind, *parts):
    return ":".join([kind, *[str(p) for p in parts], _tag()])


def init(cache=None, use_upstox=True, analytics=None):
    """Call once at start-up.  Returns {'cache': Cache, 'upstox': bool}."""
    global _cache, _analytics
    _cache = cache or Cache()
    _analytics = analytics or Analytics()
    enabled = provider.install() if use_upstox and os.environ.get("UPSTOX_ANALYTICS_TOKEN", os.environ.get("UPSTOX_ACCESS_TOKEN")) else False
    if not enabled:
        core.PRICE_HOOK = None
    core.TOPUP_HOOK = _screener_full if enabled else None
    return {"cache": _cache, "upstox": enabled}


def cache():
    if _cache is None:
        init()
    return _cache


def analytics():
    if _analytics is None:
        init()
    return _analytics


def symbol_options():
    """['SYMBOL — Company name', ...] for the search box; [] when the instrument list is not available."""
    c = provider.client()
    if c is None:
        return []
    try:
        return [f"{s} — {n}" if n else s for s, n in c.listing()]
    except Exception:
        return []


def clean_symbol(raw):
    """A symbol, or a company name that resolves to one.  Unknown or ambiguous text raises a helpful AnalysisError."""
    raw = (raw or "").split(" — ")[0]                      # a pick from the search box: 'SYMBOL — Company name'
    sym = core.norm_symbol(raw)
    c = provider.client()
    if c is not None and len(raw.strip()) >= 2:
        try:
            known = c.lookup(sym) if SYMBOL_RE.match(sym) else None
        except Exception:
            known = True                                    # instrument list unavailable: do not block on it
        if not known:
            hits = search(raw, 5)
            if len(hits) == 1:
                return hits[0][0]
            if hits:
                raise AnalysisError("Did you mean: " + ", ".join(f"{s} ({n})" for s, n in hits) + "? Pick one from the search box.")
    if not SYMBOL_RE.match(sym):
        raise AnalysisError("Enter an NSE symbol such as NTPC, TCS or RELIANCE, or a company name (letters, digits, & or - only).")
    return sym


def _compute(sym, exch, basis="consolidated"):
    with core.fundamentals_basis(basis):
        r = core.evaluate(sym, exch)
    tech, fund = r["technical"], r["fundamental"]
    if "error" in tech:
        raise AnalysisError(str(tech["error"]))
    tech["data_note"] = (provider.reason_for(sym + (".NS" if exch == "NSE" else ".BO"))
                         if core.PRICE_HOOK and tech.get("data_source") == "yahoo" else None)
    return {"symbol": sym, "name": r["name"], "technical": tech, "fundamental": fund, "computed_at": now_ist().isoformat(timespec="seconds")}


def analyze(symbol, exchange="NSE", avg_price=None, with_ai=False, user=None, session=None, refresh=False, basis="consolidated"):
    """`user` (from auth.current_user) enables per-user quotas and usage tracking; without it nothing is recorded."""
    t0 = time.time()
    upstox_client.take_calls()                                   # reset this thread's Upstox call counter
    uid = user["uid"] if user else None
    try:
        if user and not user.get("is_admin"):
            check_quota(user, with_ai, session)
        out = _analyze(symbol, exchange, avg_price, with_ai, uid, session, refresh, basis)
    except QuotaExceeded:
        raise
    except AnalysisError as e:
        if user:
            analytics().log("analysis", uid, session, symbol=_safe_sym(symbol), exchange=exchange, ok=False, error=e,
                            latency_ms=int((time.time() - t0) * 1000), upstox_calls=upstox_client.take_calls())
        raise AnalysisError(brand.scrub(str(e))) from None
    if user:
        ms = int((time.time() - t0) * 1000)
        calls = upstox_client.take_calls()
        hit = bool(out["meta"]["cached"])
        analytics().log("analysis", uid, session, symbol=out["symbol"], exchange=out["technical"]["exchange"], ok=True, cache_hit=hit,
                        latency_ms=ms, upstox_calls=calls, action=out["conclusion"]["action"],
                        source="cache" if hit else ("upstox" if calls else "yahoo"))
    return brand.public(out)


def _mcap_from_index(sym):
    try:
        for rows in _sector_index()["sectors"].values():
            for r in rows:
                if r.get("symbol") == sym:
                    return r.get("mcap")
    except Exception:                                                # no index yet: the tile is simply left out
        pass
    return None


def _safe_sym(raw):
    s = core.norm_symbol(raw or "")
    return s if SYMBOL_RE.match(s) else None


def check_quota(user, with_ai, session=None):
    lim, a = limits(), analytics()
    if a.count_today(user["uid"], "analysis") >= lim["analyses"]:
        a.log("quota_block", user["uid"], session, ok=False, error="analysis limit")
        raise QuotaExceeded(f"You have reached today's limit of {lim['analyses']} analyses. It resets at midnight IST.")
    if with_ai and a.count_today(user["uid"], "ai_summary") >= lim["ai"]:
        a.log("quota_block", user["uid"], session, ok=False, error="ai limit")
        raise QuotaExceeded(f"You have reached today's limit of {lim['ai']} AI summaries. Untick 'Add AI summary' or come back tomorrow.")


def _analyze(symbol, exchange, avg_price, with_ai, uid, session, refresh=False, basis="consolidated"):
    basis = "standalone" if str(basis).lower() == "standalone" else "consolidated"
    sym = clean_symbol(symbol)
    exchange = "BSE" if str(exchange).upper() == "BSE" else "NSE"
    if avg_price is not None and not (avg_price > 0):
        raise AnalysisError("Average buy price must be a positive number.")
    c = cache()
    try:
        if refresh:                                          # "Refresh data": drop the cached result and chart (quotas and limiters still apply)
            c.delete(_k("analysis", sym, exchange, basis))
            c.delete(_k("chart", sym, exchange))
        base, meta = c.get_or_compute(_k("analysis", sym, exchange, basis), cache_ttl(), lambda: _compute(sym, exchange, basis))
    except AnalysisError:
        raise
    except SystemExit as e:
        raise AnalysisError(str(e.code))
    base = copy.deepcopy(base)
    tech, fund = base["technical"], base["fundamental"]
    if fund.get("available") and not fund.get("mcap_cr"):          # older cached results, or a profile without a market cap: use the stored sector list
        fund["mcap_cr"] = _mcap_from_index(sym)
    con = investor.conclude(tech, fund, avg_price)
    out = {"symbol": sym, "name": base["name"], "technical": tech, "fundamental": fund, "conclusion": con,
           "meta": {**meta, "computed_at": base.get("computed_at"), "price_source": "upstox (Yahoo fallback)" if core.PRICE_HOOK else "yahoo",
                    "generated": now_ist().isoformat(timespec="seconds")},
           "ai": None}
    if with_ai:
        out["ai"] = ai_summary_cached(out)
        if uid:
            analytics().log("ai_summary", uid, session, symbol=sym, exchange=exchange, ok=not out["ai"]["error"], cache_hit=out["ai"]["cached"],
                            ai_generated=0 if (out["ai"]["cached"] or out["ai"]["error"]) else 1, error=out["ai"]["error"])
    return out


def ai_summary_cached(result):
    """One Claude call per stock per day per verdict, shared by every user.  The cached summary is written
    WITHOUT any user's average price, so it is safe to show to everyone."""
    sym, exch = result["symbol"], result["technical"]["exchange"]
    neutral = dict(result)
    neutral["conclusion"] = investor.conclude(result["technical"], result["fundamental"], None)
    key = f"ai:{sym}:{exch}:{now_ist().date().isoformat()}:{neutral['conclusion']['action']}:{core.AI_MODEL}"
    hit = cache().get(key)
    if hit is not None:
        return {"text": hit["text"], "error": None, "cached": True}
    text, err = core.ai_summary(neutral)
    if err:
        return {"text": None, "error": err, "cached": False}          # errors are not cached
    cache().set(key, {"text": text}, 20 * 3600)
    return {"text": text, "error": None, "cached": False}


def price_series(symbol, exchange="NSE", days=460):
    """[(iso date, close)] for the chart; shares the provider/Yahoo path and is cached with the analysis."""
    sym = clean_symbol(symbol)

    def fetch():
        suffix = ".NS" if exchange == "NSE" else ".BO"
        try:
            rows, _ = core.fetch_yahoo(sym + suffix)
        except SystemExit as e:
            raise AnalysisError(str(e.code))
        return [[r["d"].isoformat(), r["c"]] for r in rows[-days:]]

    val, _ = cache().get_or_compute(_k("chart", sym, exchange), cache_ttl(), fetch)
    return val


def search(text, limit=8):
    """Symbol / company search for the UI (needs Upstox's instrument file; returns [] without it)."""
    c = provider.client()
    if c is None:
        return []
    try:
        return c.search(text, limit)
    except Exception:
        return []


# =========================================================================== strategy lab (multi-horizon)
def _fundamentals(sym):
    """Raw screener data + score, cached 6 h and shared across horizons and users.  Never raises."""
    def load():
        res, D = core.analyze_fundamental_full(sym)
        return {"res": res, "D": D}
    try:
        val, _ = cache().get_or_compute(f"fund:{sym}", 6 * 3600, load)
        return val
    except Exception:
        return None


_topup_failed = {}                                                   # symbol -> time of the last failed top-up (retry after an hour)


def _screener_page(sym, basis=None):
    """Full parsed tables from the second source, fetched once per symbol and cached for a week.  {} when unavailable."""
    if time.time() - _topup_failed.get(sym, 0) < 3600:
        return {}

    def load():
        soup, b = core.fetch_screener(sym, basis)
        if soup is None:
            raise RuntimeError("no page")
        p = core.parse_screener(soup, b)
        try:
            p["pe_hist"] = core.fetch_pe_history(soup, b)
        except Exception:
            p["pe_hist"] = None
        return p
    try:
        val, _ = cache().get_or_compute(f"sxpage:{sym}:{basis}", 7 * 86400, load)
    except (Exception, SystemExit):
        _topup_failed[sym] = time.time()
        return {}
    return val


def _screener_full(sym, basis):
    """Tables for the extra fundamental checks, only when they are on the same basis as the main source."""
    if os.environ.get("STOCKMATRIX_FUND_TOPUP", "screener").strip().lower() != "screener":
        return None
    p = _screener_page(sym, basis)
    if not p or p.get("basis") != basis:
        return None
    is_fin = any(k.lower().startswith("financing profit") for k in p.get("pl", {}))
    if is_fin and not core.last(core.row(p.get("q", {}), "Gross NPA")):          # banks: the standalone page usually carries the NPA rows
        alt = _screener_page(sym, "standalone") if basis == "consolidated" else {}
        if alt and alt.get("basis") == "standalone" and core.last(core.row(alt.get("q", {}), "Gross NPA")) is not None:
            p = dict(p, q=dict(p["q"], **{k: v for k, v in alt["q"].items() if "npa" in k.lower()}))
    return p


def _screener_quarters(sym, basis):
    """{period: net profit} from the second source, only when it reports the same basis as the main source."""
    p = _screener_page(sym, basis)
    if not p or p.get("basis") != basis:
        return {}
    return dict(zip(p["qh"], core.row(p["q"], "Net Profit") or []))


LAST_SECTOR_ERROR = {}
_NOT_BUILT = "Sector data is being prepared. It is refreshed overnight; please check back tomorrow."


def _sector_index():
    from . import sectorindex
    idx = sectorindex.load_index(cache())
    if not idx or not idx.get("sectors"):
        LAST_SECTOR_ERROR["msg"] = "sector index not built yet: run  python -m stockmatrix.sectorindex  (add --limit 300 for a quick first pass)"
        raise AnalysisError(_NOT_BUILT)
    return idx


def golden_cross():
    """{'built', 'scanned', 'tiers': {large|mid|small: [rows]}, 'params'} from the nightly scan; AnalysisError if it has not run."""
    val = cache().get("gc:index") or cache().get_stale("gc:index")[0]
    if not val:
        LAST_SECTOR_ERROR["msg"] = "golden crossover scan not run yet: python -m stockmatrix.crossscan (after python -m stockmatrix.sectorindex)"
        raise AnalysisError("The golden crossover list is prepared after market close. Please check back later.")
    return val


def momentum_picks():
    """{'built', 'scanned', 'tiers': {large|mid|small: [rows]}} from the nightly scan; AnalysisError if it has not run."""
    val = cache().get("mo:index") or cache().get_stale("mo:index")[0]
    if not val:
        LAST_SECTOR_ERROR["msg"] = "momentum scan not run yet: python -m stockmatrix.crossscan (after python -m stockmatrix.sectorindex)"
        raise AnalysisError("The momentum breakout list is prepared after market close. Please check back later.")
    return val


def reclaim_picks():
    """{'built', 'scanned', 'market_ok', 'tiers': {large|mid|small: [rows]}} from the nightly scan; AnalysisError if it has not run."""
    val = cache().get("rc:index") or cache().get_stale("rc:index")[0]
    if not val:
        LAST_SECTOR_ERROR["msg"] = "200-day reclaim scan not run yet: python -m stockmatrix.crossscan (after python -m stockmatrix.sectorindex)"
        raise AnalysisError("The 200-day reclaim list is prepared after market close. Please check back later.")
    return val


def reversal_picks():
    """{'built', 'scanned', 'tiers': {large|mid|small: [rows]}} from the nightly scan; AnalysisError if it has not run."""
    val = cache().get("er:index") or cache().get_stale("er:index")[0]
    if not val:
        LAST_SECTOR_ERROR["msg"] = "Early reversal scan not run yet: python -m stockmatrix.crossscan (after python -m stockmatrix.sectorindex)"
        raise AnalysisError("The early reversal list is prepared after market close. Please check back later.")
    return val


def garp_picks():
    """{'built', 'scanned', 'universe', 'picks': [rows], 'rejected': [rows], 'sectors': {name: n}}; AnalysisError if the weekly scan has not run."""
    val = cache().get("garp:index") or cache().get_stale("garp:index")[0]
    if not val:
        LAST_SECTOR_ERROR["msg"] = "GARP scan not run yet: python -m stockmatrix.garp (after python -m stockmatrix.sectorindex)"
        raise AnalysisError("The quality-at-a-reasonable-price list is prepared weekly. Please check back later.")
    c = cache()                                              # technical confirmation is read fresh: the price scan runs nightly, the GARP list weekly
    return {**val, "picks": [{**r, "confirm": garp.confirmation(c, r["symbol"])} for r in val["picks"]]}


def sector_children(path=""):
    """[(path, title)]: all sectors (path ''), or the industries inside one sector (none if Upstox gives no industry)."""
    sectors = _sector_index()["sectors"]
    if not path:
        return sorted(((n, n) for n in sectors), key=lambda x: x[1])
    inds = sorted({r["industry"] for r in sectors.get(path, []) if r.get("industry")})
    return [(f"{path}||{i}", i) for i in inds] if len(inds) > 1 else []


def sector_constituents(path):
    """Companies in a sector (or 'sector||industry') with P/E and market cap (Rs crore), largest first."""
    if not path:
        raise AnalysisError("Choose a sector first.")
    sec, _, ind = path.partition("||")
    rows = list(_sector_index()["sectors"].get(sec, []))
    if ind:
        rows = [r for r in rows if r.get("industry") == ind]
    if not rows:
        raise AnalysisError("No companies found for this selection.")
    return sorted(rows, key=lambda r: (r.get("mcap") or 0), reverse=True)


QUARTERS_SHOWN = 10


def quarterly_results(symbol, basis="consolidated", n=QUARTERS_SHOWN):
    """The last `n` quarters of results, fetched only when the Quarterly results tab is opened and cached for 6 hours.
    {"basis", "periods": newest first, "rows": [(label, [values aligned with periods])]}.  Never reveals where the data came from."""
    sym = clean_symbol(symbol)
    want = "standalone" if basis == "standalone" else "consolidated"

    def load():
        kind = "consolidated/" if want == "consolidated" else ""
        soup, text = core._get_screener(sym, kind)
        if soup is None:
            raise RuntimeError("no page")
        heads, rows = core.section(soup, "quarters")
        if not heads or not rows:
            raise RuntimeError("no table")
        return {"basis": core.page_basis(soup, kind), "periods": heads, "rows": rows}
    try:
        val, _ = cache().get_or_compute(f"qres:{sym}:{want}", 6 * 3600, load)
    except (Exception, SystemExit):
        raise AnalysisError("Quarterly results are not available for this stock right now. Please try again later.")
    heads = val["periods"]
    cut = max(0, len(heads) - n)
    rows = [(k, list(reversed(v[cut:len(heads)]))) for k, v in val["rows"].items()]
    return {"basis": val["basis"], "periods": list(reversed(heads[cut:])), "rows": rows}


def with_quarter_history(sym, fund):
    """Copy of `fund` whose D carries pead_qh / pead_np: the longest consistent run of quarterly net profit we can assemble.
    Never raises; without enough history the PEAD check simply stays 'not scored'."""
    try:
        D = (fund or {}).get("D")
        if not D or not D.get("qh"):
            return fund
        base = {h: v for h, v in zip(D["qh"], core.row(D.get("q", {}), "Net Profit") or []) if v is not None}
        if not base:
            return fund
        a = analytics()
        saved = a.qh_get(sym)
        merged = quarters.merge(base, saved)
        if len(quarters.contiguous_tail(merged)[0]) < quarters.NEEDED and quarters.topup_mode() == "screener":
            merged = quarters.merge(merged, _screener_quarters(sym, D.get("basis", "consolidated")))
        a.qh_put(sym, merged)                                          # the history we keep growing
        heads, vals = quarters.contiguous_tail(merged)
        return {**fund, "D": {**D, "pead_qh": heads, "pead_np": vals}}
    except Exception:
        return fund


def _horizon_ttl(horizon):
    if horizon in ("scalping", "intraday"):
        return (60 if horizon == "scalping" else 120) if is_market_open() else cache_ttl()
    if horizon in ("quarterly", "longterm"):
        return max(cache_ttl(), 4 * 3600)
    return cache_ttl()


def _with_sip_amount(res, amount):
    """The cached result is amount-free; fill in rupee amounts for this user's monthly SIP (never cached)."""
    sip = res.get("sip")
    if sip:
        for z in sip["table"]:
            z["amount"] = round(amount * z["multiplier"], 2) if amount else None
        sip["this_month_amount"] = round(amount * sip["multiplier"], 2) if amount else None
    return res


def analyze_horizon(symbol, horizon, risk, with_ai=False, user=None, session=None, sip_amount=None, refresh=False):
    """Multi-horizon strategy analysis for one stock.  Same quotas, caching and tracking as analyze()."""
    t0 = time.time()
    upstox_client.take_calls()
    uid = user["uid"] if user else None
    try:
        if horizon not in strategy_engine.HORIZONS or risk not in strategy_engine.RISK_PROFILES:
            raise AnalysisError("Choose a valid investment horizon and risk profile.")
        if sip_amount is not None and not (sip_amount > 0):
            raise AnalysisError("Monthly SIP amount must be a positive number.")
        if user and not user.get("is_admin"):
            check_quota(user, with_ai, session)
        sym = clean_symbol(symbol)

        def compute():
            fund = _fundamentals(sym) if strategy_engine.HORIZONS[horizon]["fund_gate"] else None
            if horizon == "quarterly":
                fund = with_quarter_history(sym, fund)
            try:
                out = strategy_engine.run(sym, horizon, risk, MarketData(), fund)
                out["computed_at"] = now_ist().isoformat(timespec="seconds")
                return out
            except DataUnavailable as e:
                raise AnalysisError(str(e))
            except SystemExit as e:
                raise AnalysisError(str(e.code))

        if refresh:                                          # "Refresh data": drop the cached result (quotas and the Upstox limiter still apply)
            cache().delete(_k("strategy", sym, horizon, risk))
        base, meta = cache().get_or_compute(_k("strategy", sym, horizon, risk), _horizon_ttl(horizon), compute)
    except QuotaExceeded:
        raise
    except AnalysisError as e:
        if user:
            analytics().log("analysis", uid, session, symbol=_safe_sym(symbol), ok=False, error=e, horizon=horizon, risk=risk,
                            latency_ms=int((time.time() - t0) * 1000), upstox_calls=upstox_client.take_calls())
        raise AnalysisError(brand.scrub(str(e))) from None
    res = _with_sip_amount(copy.deepcopy(base), sip_amount)
    res["meta"] = {**meta, "generated": now_ist().isoformat(timespec="seconds")}
    res["ai"] = None
    if user:
        calls = upstox_client.take_calls()
        hit = bool(meta["cached"])
        analytics().log("analysis", uid, session, symbol=sym, exchange="NSE", ok=True, cache_hit=hit, latency_ms=int((time.time() - t0) * 1000),
                        upstox_calls=calls, action=res["verdict"], source="cache" if hit else ("upstox" if calls else "yahoo"), horizon=horizon, risk=risk)
    if with_ai:
        res["ai"] = ai_strategy_cached(res)
        if uid:
            analytics().log("ai_summary", uid, session, symbol=sym, exchange="NSE", ok=not res["ai"]["error"], cache_hit=res["ai"]["cached"],
                            ai_generated=0 if (res["ai"]["cached"] or res["ai"]["error"]) else 1, error=res["ai"]["error"], horizon=horizon, risk=risk)
    return brand.public(res)


def ai_strategy_cached(res):
    """One Claude call per stock / horizon / risk profile / verdict per day, shared by all users."""
    key = f"aistrat:{res['symbol']}:{now_ist().date().isoformat()}:{res['horizon']}:{res['risk_profile']}:{res['verdict']}:{ai_summarizer.model()}"
    hit = cache().get(key)
    if hit is not None:
        return {"text": hit["text"], "error": None, "cached": True}
    text, err = ai_summarizer.summarize(res)
    if err:
        return {"text": None, "error": err, "cached": False}
    cache().set(key, {"text": text}, 20 * 3600)
    return {"text": text, "error": None, "cached": False}


# =========================================================================== watchlist snapshots (refreshed after the close)
SNAPSHOT_TIME = (15, 45)                       # IST: 15 minutes after the NSE closing session, when end-of-day data is out


def last_close_ts(now=None):
    """Epoch seconds of the most recent weekday SNAPSHOT_TIME (IST) that is not in the future."""
    from datetime import timedelta
    n = now or now_ist()
    t = n.replace(hour=SNAPSHOT_TIME[0], minute=SNAPSHOT_TIME[1], second=0, microsecond=0)
    while t > n or t.weekday() >= 5:
        t -= timedelta(days=1)
    return t.timestamp()


def snapshot_is_stale(snap, now=None):
    """True when there is no snapshot, or it was taken before the latest market close."""
    return snap is None or (snap.get("updated") or 0) < last_close_ts(now)


def compute_snapshot(sym, force=False):
    """The numbers a watchlist row shows.  `force` drops the cached result first so end-of-day data is fetched fresh."""
    sym = clean_symbol(sym)
    c = cache()
    try:
        if force:
            c.delete(_k("analysis", sym, "NSE", "consolidated"))
            c.delete(_k("chart", sym, "NSE"))
        base, _ = c.get_or_compute(_k("analysis", sym, "NSE", "consolidated"), cache_ttl(), lambda: _compute(sym, "NSE", "consolidated"))
        data = price_series(sym, "NSE")
    except SystemExit as e:
        raise AnalysisError(str(e.code))
    tech, fund = base["technical"], base["fundamental"]
    closes = [x[1] for x in (data or [])[-252:]]
    ok = bool(fund.get("available"))
    snap = {"name": base["name"], "price": tech["price"], "low52": min(closes) if closes else None, "high52": max(closes) if closes else None,
            "tech_pct": tech["pct"], "tech_label": tech["verdict"], "fund_pct": fund["pct"] if ok else None,
            "fund_label": fund["label"] if ok else None, "action": investor.conclude(tech, fund)["action"], "as_of": tech["as_of"]}
    return brand.public(snap)


def refresh_snapshots(symbols, force=False, only_stale=True, limit=None, now=None):
    """Recompute and store snapshots.  Returns the number refreshed.  One failing stock never stops the rest."""
    a, done = analytics(), 0
    have = a.snap_get(symbols)
    for sym in symbols:
        if limit is not None and done >= limit:
            break
        if only_stale and not snapshot_is_stale(have.get(sym), now):
            continue
        try:
            a.snap_put(sym, compute_snapshot(sym, force=force))
            done += 1
        except (Exception, SystemExit):
            continue
    return done


def market_today(refresh=False):
    """Index levels, movers, sectors and breadth for the Market page and the landing page.  Shared by everyone and cached
    for 15 minutes while the market is open, so visitors cannot multiply the data calls."""
    c = provider.client()
    if c is None:
        raise AnalysisError("The market snapshot is not available right now.")
    key = _k("market", "today")
    try:
        if refresh:
            cache().delete(key)
        val, _ = cache().get_or_compute(key, cache_ttl(), lambda: marketboard.snapshot(c))
    except (Exception, SystemExit):
        raise AnalysisError("The market snapshot is not available right now. Please try again shortly.") from None
    return brand.public(copy.deepcopy(val))
