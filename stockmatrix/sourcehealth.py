"""Data-source health: notice when an outside source stops giving us what we expect, and tell the admin.

The app keeps working when a source fails (it falls back or leaves a check out), so a breakage is silent to users.  This module makes it loud
to the admin instead:

  * every fetch reports ok() or fail(kind) for its source;
  * a source becomes FAILING when enough failures of one kind pile up within WINDOW (a layout change needs very few, a network blip many);
  * at that moment the admin gets ONE inbox ticket (source "data") plus a copy by email / Telegram / webhook (notify.py),
    a reminder every REMIND seconds while it stays broken, and a "recovered" message when the source works again;
  * a daily canary job (jobs.py "source_check") checks known-good companies, so a breakage is caught even on a quiet day.

Kinds of failure
  layout    the page or reply arrived but the parts we read are missing  -> the site changed: the parser needs a fix
  blocked   HTTP 403 / 429 or a bot-check page                            -> we are being refused: slow down or change source
  network   time-outs, DNS, connection errors, HTTP 5xx                   -> usually temporary
  empty     a valid reply with no data where data is expected              -> partial outage or a changed endpoint
"""
import threading
import time

from . import inbox, notify

SOURCES = {
    "screener": ("screener.in company pages",
                 "fundamental top-up checks, older quarters, the Quarterly results tab, and the fundamentals fallback when Upstox results are stale"),
    "screener_pe": ("screener.in P/E history chart", "the 'P/E vs its own history' valuation check"),
    "upstox": ("Upstox API", "live prices, candles, sector indices and the main fundamentals (Yahoo / screener.in take over)"),
    "yahoo": ("Yahoo Finance", "the price fallback when Upstox is unavailable"),
}
KINDS = {
    "layout": ("the page layout changed", 2,
               "The site answered but the parts StockMatrix reads are missing. Open the page in a browser, compare it with the parser "
               "(core.parse_screener / _get_screener) and update the selectors, or switch the feature to another source."),
    "blocked": ("requests are being refused", 4,
                "The site returned 403/429 or a bot-check page. After a 429 StockMatrix pauses screener.in requests by itself (Retry-After, "
                "else 30 min). If it keeps happening, space requests further apart (STOCKMATRIX_SCREENER_GAP, seconds, default 2.5), "
                "wait a few hours, or turn the feature off "
                "(STOCKMATRIX_FUND_TOPUP=off, STOCKMATRIX_QUARTER_TOPUP=off, STOCKMATRIX_SCREENER_FALLBACK=0)."),
    "network": ("the site is not reachable", 5, "Usually temporary. If it lasts more than a day, check the site and the server's network."),
    "empty": ("replies are empty", 3, "Valid replies but no data. The endpoint may have changed or be partly down."),
}
WINDOW = 6 * 3600          # failures older than this are forgotten
REMIND = 24 * 3600         # remind once a day while a source stays broken
SAVE_EVERY = 60            # an OK result is written to the database at most once a minute per source

_lock = threading.Lock()
_state = {}                # source -> dict (see _blank)
_get_cache = lambda: None


def _blank():
    return {"status": "ok", "fails": {}, "last_ok": None, "last_fail": None, "last_kind": None, "last_detail": "", "last_where": "",
            "alerted_at": None, "alert_kind": None, "ticket": None, "saved": 0.0, "checked": None, "check_note": ""}


def install(get_cache):
    """Where to keep the state (so it survives restarts) and where the inbox lives."""
    global _get_cache
    _get_cache = get_cache
    c = _cache()
    if c is not None:
        with _lock:
            for src in SOURCES:
                saved = c.get(f"health:{src}")
                if saved and src not in _state:
                    _state[src] = {**_blank(), **saved}


def reset():
    """Forget everything (tests)."""
    with _lock:
        _state.clear()


def _cache():
    try:
        return _get_cache()
    except Exception:
        return None


def _st(src):
    s = _state.get(src)
    if s is None:
        s = _state[src] = _blank()
    return s


def _save(src, s, now, force=False):
    c = _cache()
    if c is None or (not force and now - s["saved"] < SAVE_EVERY):
        return
    s["saved"] = now
    try:
        c.set(f"health:{src}", {k: v for k, v in s.items() if k != "saved"}, 30 * 86400)
    except Exception:
        pass


def ok(src, now=None, full=False):
    """A fetch from `src` worked.  full=True (the daily check passed on the known-good companies) also clears layout failures."""
    now = now or time.time()
    recovered = None
    with _lock:
        s = _st(src)
        s["last_ok"] = now
        for k in ("network", "blocked", "empty") + (("layout",) if full else ()):   # one good page does not clear layout failures (they may hit only some pages)
            s["fails"].pop(k, None)
        for k in list(s["fails"]):                          # failures older than WINDOW are forgotten, so they cannot hold a source in 'failing' forever
            s["fails"][k] = [t for t in s["fails"][k] if now - t < WINDOW]
            if not s["fails"][k]:
                del s["fails"][k]
        if s["status"] == "failing" and not s["fails"]:
            recovered = dict(s)
            s.update(status="ok", alerted_at=None, alert_kind=None, ticket=None)
            _save(src, s, now, force=True)
        else:
            _save(src, s, now)
    if recovered:
        _recovered(src, recovered)


def fail(src, kind, detail="", where="", now=None, force=False):
    """A fetch from `src` failed.  force=True alerts at once (the canary check on known-good companies).  Returns True if an alert went out."""
    now = now or time.time()
    kind = kind if kind in KINDS else "network"
    with _lock:
        s = _st(src)
        times = [t for t in s["fails"].get(kind, []) if now - t < WINDOW] + [now]
        s["fails"][kind] = times[-50:]
        s.update(last_fail=now, last_kind=kind, last_detail=str(detail)[:500], last_where=str(where)[:120])
        due = force or len(times) >= KINDS[kind][1] or (s["status"] == "failing" and s["alert_kind"] == kind)   # still broken: remind
        fresh = s["status"] != "failing" or s["alert_kind"] != kind or (s["alerted_at"] and now - s["alerted_at"] > REMIND)
        alert = due and fresh
        if alert:
            s.update(status="failing", alerted_at=now, alert_kind=kind)
        _save(src, s, now, force=alert)
        snap = dict(s, count=len(times))
    if alert:
        _alert(src, kind, snap)
    return alert


def checked(src, ok_, note="", now=None):
    """Record the result of the daily canary check (shown on the admin screen)."""
    now = now or time.time()
    with _lock:
        s = _st(src)
        s["checked"], s["check_note"] = now, (("OK" if ok_ else "FAILED") + (f": {note}" if note else ""))[:300]
        _save(src, s, now, force=True)


# --------------------------------------------------------------------------------------------- telling the admin
def message(src, kind, s):
    label, affects = SOURCES.get(src, (src, "some features"))
    what, _, fix = KINDS[kind]
    when = time.strftime("%d %b %H:%M", time.localtime(s.get("last_fail") or time.time()))
    title = f"Data source problem: {label} - {what}"
    body = (f"{label}: {what} ({s.get('count', 1)} times in the last {WINDOW // 3600} h, latest {when}).\n\n"
            f"Affected: {affects}. StockMatrix keeps running and leaves these out or uses a fallback until it is fixed.\n\n"
            f"Last error{(' at ' + s['last_where']) if s.get('last_where') else ''}: {s.get('last_detail') or '-'}\n\n"
            f"What to do: {fix}\n\n"
            f"Check it any time: Admin > Scheduled jobs > 'Data source check' > Run now, or run  python -m stockmatrix.sourcehealth")
    return title, body


def _alert(src, kind, s):
    title, body = message(src, kind, s)
    c = _cache()
    if c is not None:
        tid = inbox.report(c, "data", title, body, src, severity="warning")
        with _lock:
            _st(src)["ticket"] = tid
    notify.send(title, body)


def _recovered(src, s):
    label = SOURCES.get(src, (src,))[0]
    c = _cache()
    if c is not None:
        try:                                               # every open ticket of this source, not only the latest one
            inb = inbox.of(c)
            ids = {t["id"] for t in inb.list("open", "data", limit=500)[0] if t.get("where") == src}
            for tid in ids | ({s["ticket"]} if s.get("ticket") else set()):
                inb.set_status(tid, "resolved")
        except Exception:
            pass
    notify.send(f"Recovered: {label}", f"{label} is working again. The open inbox tickets were resolved.")


def status():
    """Every source with its state, for the admin screen."""
    now = time.time()
    out = []
    with _lock:
        for src, (label, affects) in SOURCES.items():
            s = dict(_state.get(src) or _blank())
            recent = {k: len([t for t in v if now - t < WINDOW]) for k, v in s["fails"].items()}
            out.append({"id": src, "label": label, "affects": affects, "status": s["status"], "failures": {k: n for k, n in recent.items() if n},
                        "last_ok": s["last_ok"], "last_fail": s["last_fail"], "last_kind": s["last_kind"], "last_detail": s["last_detail"],
                        "checked": s["checked"], "check_note": s["check_note"]})
    return out


# --------------------------------------------------------------------------------------------- what a good screener page has
# Checked on every live page: only parts every listed company has.  Quarterly results and the balance sheet are missing for some companies
# (no consolidated quarterly filing, recent listings), so they are checked strictly on the known-good companies of the daily check instead.
NEED_PAGE = [("top", "Market Cap", "headline ratios (#top-ratios)"), ("pl", None, "profit and loss table (#profit-loss)")]
NEED_STRICT = NEED_PAGE + [("bs", None, "balance sheet table (#balance-sheet)"), ("q", None, "quarterly results table (#quarters)"), ("cf", None, "cash flow table (#cash-flow)"), ("ratios", None, "ratios table (#ratios)"),
                           ("sh", "Promoters", "shareholding table (#shareholding)"), ("cls", None, "sector / industry links (#peers)")]


def screener_missing(p, strict=False):
    """Parts of a parsed screener page (core.parse_screener) that are missing.  [] = the layout still matches the parser."""
    miss = []
    for key, must, label in (NEED_STRICT if strict else NEED_PAGE):
        part = (p or {}).get(key) or {}
        if not part or (must and not any(str(k).lower().startswith(must.lower()) for k in part)):
            miss.append(label)
    if not strict:
        return miss
    if len((p or {}).get("qh") or []) < 8:
        miss.append("at least 8 quarters in #quarters")
    from .core import row, last
    if last(row((p or {}).get("pl", {}), "Net Profit")) is None:
        miss.append("'Net Profit' row in profit and loss")
    if last(row((p or {}).get("top", {}), "Current Price")) is None:
        miss.append("'Current Price' in headline ratios")
    return miss


def check_screener_parse(p, where=""):
    """Called after every live parse: ok, or a layout failure naming what is missing."""
    miss = screener_missing(p)
    if miss:
        fail("screener", "layout", "Missing: " + ", ".join(miss), where)
    else:
        ok("screener")
    return miss


# --------------------------------------------------------------------------------------------- the canary check
CANARIES = [("RELIANCE", "consolidated"), ("TCS", "consolidated"), ("HDFCBANK", "standalone")]   # large, long-listed, one bank layout


def run_checks(log=print, client=None):
    """Check every source against known-good companies.  -> {source: (ok, note)}.  A failure alerts at once (force=True)."""
    from . import core
    out = {}

    # screener.in pages: strict layout check on three different page types.  While the site has us paused after a 429 the check
    # is skipped (asking again would only extend the block, and the 429 itself was already reported).
    bad = []
    pause = core.screener_paused("page")
    if pause:
        log(f"screener: skipped, paused after HTTP 429 for another {round(pause / 60)} min")
    for sym, basis in ([] if pause else CANARIES):
        try:
            soup, got = core.fetch_screener(sym, basis)
        except Exception as e:
            soup, got = None, f"{type(e).__name__}"
        if soup is None:
            bad.append(f"{sym}: page not loaded")
            break                                   # the site (or this computer's connection) is down: asking for the others only piles up failures
        miss = screener_missing(core.parse_screener(soup, got), strict=True)
        if miss:
            bad.append(f"{sym}: missing " + ", ".join(miss))
        log(f"screener {sym}: {'OK' if not miss else 'missing ' + ', '.join(miss)}")
        if sym == "RELIANCE":
            pe_pause = core.screener_paused("chart")
            if pe_pause:
                log(f"screener P/E chart: skipped, paused after HTTP 429 for another {round(pe_pause / 60)} min")
                continue
            pe = None
            try:
                pe = core.fetch_pe_history(soup, got, fresh=True)
            except Exception:
                pass
            if pe is None and core.screener_paused("chart"):        # this very request got a 429: fetch_pe_history reported it
                log("screener P/E chart: HTTP 429, paused")
                continue
            out["screener_pe"] = (pe is not None, "" if pe else "no P/E history returned for RELIANCE")
            log(f"screener P/E chart: {'OK' if pe else 'FAILED'}")
    if not pause:
        out["screener"] = (not bad, "; ".join(bad))

    # Upstox: one equity and one index, only if configured
    if client is not None:
        try:
            found = client.lookup("RELIANCE", "NSE")
            rows = client.daily_candles(found[0]) if found else []
            idx = client.daily_candles(client.resolve("NSE_INDEX|Nifty 50"))
            good = len(rows) > 200 and len(idx) > 200
            out["upstox"] = (good, "" if good else f"candles: RELIANCE {len(rows)}, Nifty 50 {len(idx)}")
        except Exception as e:
            out["upstox"] = (False, f"{type(e).__name__}: {str(e)[:150]}")
        log(f"upstox: {'OK' if out['upstox'][0] else out['upstox'][1]}")

    # Yahoo: straight to the site, skipping the Upstox hook
    hook, core.PRICE_HOOK = core.PRICE_HOOK, None
    try:
        rows, _meta = core.fetch_yahoo("RELIANCE.NS", "1y")
        out["yahoo"] = (len(rows) > 150, "" if len(rows) > 150 else f"only {len(rows)} daily bars")
    except BaseException as e:                       # fetch_yahoo exits on a hard failure
        out["yahoo"] = (False, f"{type(e).__name__}: {str(e)[:150]}")
    finally:
        core.PRICE_HOOK = hook
    log(f"yahoo: {'OK' if out['yahoo'][0] else out['yahoo'][1]}")

    for src, (good, note) in out.items():
        checked(src, good, note)
        if good:
            ok(src, full=True)
        else:
            kind = "layout" if src == "screener" and "missing" in note else "empty" if "only" in note or "no " in note else "network"
            fail(src, kind, note, "daily check", force=kind != "network")     # a single network failure (computer just woke up) is not an alert
    return out


if __name__ == "__main__":                            # python -m stockmatrix.sourcehealth  -> run the check from a terminal
    res = run_checks()
    print("\n".join(f"{'OK  ' if g else 'FAIL'} {s}  {n}" for s, (g, n) in res.items()))
