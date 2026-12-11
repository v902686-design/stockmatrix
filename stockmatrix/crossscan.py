"""Nightly technical scan for the Market page: golden crossover and momentum breakouts from one daily-candle fetch per company.

    python -m stockmatrix.crossscan                scan every company in the sector index (about an hour; safe to stop and rerun)
    python -m stockmatrix.crossscan --limit 600    only the 600 largest companies by market cap
    python -m stockmatrix.crossscan --publish      no fetching: rebuild the Market page list from what is saved
    python -m stockmatrix.crossscan --no-fund      skip the fundamental score for the shortlist

Needs the sector index first (python -m stockmatrix.sectorindex).  One daily-candle call per company; results are kept for
20 hours, so a rerun only fetches what is stale.  Run it after the close, once a day.
"""
import sys
import time
from datetime import date, timedelta

from . import goldencross as gc
from . import momentum as mo
from . import reclaim as rc
from . import reversal as er
from . import volumegain as vg
from . import rsrank
from . import structure as hh
from . import candles as cp
from . import checklistscan
from . import smc
from . import sectorindex
from .upstox_client import RateLimited, TokenExpired, UpstoxError

REC_TTL = 20 * 3600
RATE_WAIT = 65


BENCH_KEY = "NSE_INDEX|Nifty 50"


def bench_series(client, cache=None):
    """Nifty 50 closes for relative strength, or None (momentum then skips the relative-strength points).
    Also saves whether the Nifty is above its own 200-day average (rc:market) for the reclaim list's market note."""
    try:
        df = client.candles_df(BENCH_KEY, "days", 1, date.today() - timedelta(days=int(2 * 366)), date.today())
        ser = df["close"].reset_index(drop=True)
        if cache is not None and len(ser) >= 200:
            cache.set("rc:market", bool(ser.iloc[-1] > ser.rolling(200).mean().iloc[-1]), 3 * 86400)
        return ser
    except Exception:
        return None


def fetch_metrics(client, symbol, bench=None):
    """{'gc': metrics|None, 'mo': metrics|None}.  Raises UpstoxError on data problems."""
    found = client.lookup(symbol, "NSE")
    if not found:
        return {"gc": None, "mo": None, "rc": None, "er": None, "hh": None, "cp": None, "sm": None, "rs": None, "ck": None, "vg": None}
    df = client.candles_df(found[0], "days", 1, date.today() - timedelta(days=int(2 * 366)), date.today())
    return {"gc": gc.analyze_df(df), "mo": mo.analyze_df(df, bench), "rc": rc.analyze_df(df), "er": er.analyze_df(df), "hh": hh.analyze_df(df), "cp": cp.analyze_df(df), "sm": smc.analyze_df(df), "rs": rsrank.returns(df),
            "ck": checklistscan.analyze_df(df),                           # the 5-question checklist, on the same candles
            "vg": vg.analyze_df(df)}                                       # volume gainers, on the same candles


def scan(client, cache, limit=None, log=print, wait=None, force=False):
    wait = RATE_WAIT if wait is None else wait
    idx = sectorindex.load_index(cache)
    if not idx:
        raise SystemExit("Build the sector index first:  python -m stockmatrix.sectorindex")
    uni = sorted((r for recs in idx["sectors"].values() for r in recs if r.get("mcap")), key=lambda r: -r["mcap"])
    if limit:
        uni = uni[:limit]
    bench = bench_series(client, cache) if client is not None else None
    done = skipped = failed = hits = moms = recl = revs = stairs = trade = smart = vols = 0
    try:
        for i, u in enumerate(uni, 1):
            sym, key = u["symbol"], f"gcrec:{u['symbol']}"
            old = cache.get(key)
            if not force and old is not None and old.get("v") == 2 and "rc" in old and "er" in old and "hh" in old and "cp" in old and "sm" in old and "rs" in old and "ck" in old and "vg" in old:
                skipped += 1
                continue
            tries, m = 0, None
            while True:
                try:
                    m = fetch_metrics(client, sym, bench)
                    break
                except RateLimited:
                    tries += 1
                    if tries > 30:
                        m = False
                        break
                    log(f"rate limit reached; pausing {wait}s ({i}/{len(uni)} so far), then continuing with {sym}")
                    time.sleep(wait)
                except TokenExpired:
                    _publish_all(cache)
                    raise SystemExit("The Upstox token is invalid or expired. Generate a new one, set it, and rerun; progress is saved.")
                except (UpstoxError, Exception):
                    m = False
                    break
            if m is False:
                failed += 1
                continue
            m = m or {}
            cache.set(key, {"v": 2, "gc": m.get("gc"), "mo": m.get("mo"), "rc": m.get("rc"), "er": m.get("er"), "hh": m.get("hh"), "cp": m.get("cp"), "sm": m.get("sm"), "rs": m.get("rs"), "ck": m.get("ck"), "vg": m.get("vg")}, REC_TTL)
            done += 1
            if m.get("gc"):
                hits += 1
                g = m["gc"]
                log(f"cross  {sym:<12} {g['since']:>3} sessions ago  vol x{g['vol_x']}  RSI {g['rsi']:.0f}")
            if m.get("mo"):
                moms += 1
                log(f"moment {sym:<12} {m['mo']['pattern']} ({m['mo']['status']})  vol x{m['mo']['vol_x']}")
            if m.get("er"):
                revs += 1
                log(f"reversal {sym:<12} 50-day reclaim {m['er']['since']} sessions ago  vol x{m['er']['vol_x']}  {m['er']['headroom']}% to the 200-day")
            if m.get("hh"):
                stairs += 1
                x = m["hh"]
                log(f"staircase {sym:<12} {x['stage']}  H2 {x['h2']}  L2 {x['l2']}  up/down volume x{x['vol_ratio']}  risk {x['risk']}%")
            if m.get("cp"):
                trade += 1
                x = m["cp"]
                log(f"setup  {sym:<12} {x['pattern']} ({x['bias']}, {x['status']})  at {x['level']}  vol x{x['vol_x']}  risk {x['risk']}%")
            if m.get("sm"):
                smart += 1
                x = m["sm"]
                log(f"smart  {sym:<12} {' + '.join(x['elements'])} ({x['bias']}, {x['stage']})  zone {x['zone_lo']}-{x['zone_hi']}  risk {x['risk']}%")
            if m.get("vg"):
                vols += 1
                x = m["vg"]
                log(f"volume {sym:<12} x{x['vol_x']} the {x['avg_days']}-day average  {x['chg_pct']:+.1f}%")
            if m.get("rc"):
                recl += 1
                log(f"reclaim {sym:<12} {m['rc']['stage']} ({m['rc']['since']} sessions ago)  vol x{m['rc']['vol_x']}")
            if done % 100 == 0:
                _publish_all(cache)
                log(f"... {i}/{len(uni)} processed")
    except KeyboardInterrupt:
        _publish_all(cache)
        raise SystemExit("\nStopped. Progress is saved and the Market page shows what is ready. Run the same command to continue.")
    log(f"done: {done} scanned, {skipped} already fresh, {failed} failed, {hits} with a golden crossover, {moms} momentum set-ups, {recl} 200-day reclaims, {revs} early reversals, {stairs} higher-top higher-bottom structures, {trade} trader setups, {smart} smart-money setups, {vols} volume gainers")
    return _publish_all(cache, _fund_enricher(cache))


def _publish_all(cache, enrich=None):
    """Publish both lists.  enrich(sym) -> {'pct', 'catalyst'} or None; one lookup serves both lists."""
    memo = {}

    def full(sym):
        if sym not in memo:
            memo[sym] = enrich(sym) if enrich else None
        return memo[sym]
    out = gc.publish(cache, enrich=(lambda s: (full(s) or {}).get("pct")) if enrich else None)
    mo.publish(cache, enrich=full if enrich else None)
    rc.publish(cache, enrich=full if enrich else None)
    er.publish(cache, enrich=full if enrich else None)
    hh.publish(cache, enrich=full if enrich else None)
    cp.publish(cache, enrich=full if enrich else None)
    smc.publish(cache, enrich=full if enrich else None)
    rsrank.publish(cache)
    checklistscan.publish(cache)
    vg.publish(cache)
    return out


def _catalyst(res, sector=""):
    """One line from the passing growth and quality checks; empty when nothing is notable."""
    f = res.get("fundamental") or {}
    ok = [c["name"] for c in f.get("checks", []) if c.get("passed") and c.get("group") in ("Growth", "Quality")]
    if not ok:
        return ""
    return ("Passes: " + ", ".join(ok[:3]) + (f" ({sector})" if sector else ""))


def _fund_enricher(cache, on=True):
    if not on:
        return None

    def enrich(sym):
        from . import garp
        got = garp.fund_summary(cache.get(f"garp:rec:{sym}"))             # already fetched by the GARP job: no second fundamentals/candle call
        if got:
            cache.set(f"gcfund:{sym}", got, 5 * 86400)
            return got
        try:
            from . import service
            res = service.analyze(sym, "NSE", None)
            f = res.get("fundamental") or {}
            pct = f.get("pct") if f.get("available") else None
        except Exception:
            return None
        if pct is None:
            return None
        out = {"pct": pct, "catalyst": _catalyst(res)}
        cache.set(f"gcfund:{sym}", out, 5 * 86400)
        return out
    return enrich


if __name__ == "__main__":
    from . import service
    info = service.init()
    if not info["upstox"]:
        sys.exit("Set UPSTOX_ANALYTICS_TOKEN first.")
    a = sys.argv[1:]
    if "--publish" in a:
        out = _publish_all(service.cache(), _fund_enricher(service.cache(), "--no-fund" not in a))
        print("golden crossover:", {t: len(v) for t, v in (out or {}).get("tiers", {}).items()})
        m = service.cache().get("mo:index") or {}
        print("momentum:", {t: len(v) for t, v in m.get("tiers", {}).items()})
        r = service.cache().get("rc:index") or {}
        print("200-day reclaim:", {t: len(v) for t, v in r.get("tiers", {}).items()})
        e = service.cache().get("er:index") or {}
        print("early reversal:", {t: len(v) for t, v in e.get("tiers", {}).items()})
        x = service.cache().get("hh:index") or {}
        print("higher top higher bottom:", {t: len(v) for t, v in x.get("tiers", {}).items()})
        z = service.cache().get("sm:index") or {}
        print("smart-money setups:", {t: len(v) for t, v in z.get("tiers", {}).items()}, "bearish:", {t: len(v) for t, v in z.get("warn", {}).items()})
        w = service.cache().get("vg:index") or {}
        print("volume gainers:", {t: len(v) for t, v in w.get("tiers", {}).items()})
        y = service.cache().get("tr:index") or {}
        print("trader setups:", {t: len(v) for t, v in y.get("tiers", {}).items()}, "weakness:", {t: len(v) for t, v in y.get("warn", {}).items()})
    else:
        scan(service.provider.client(), service.cache(), limit=int(a[a.index("--limit") + 1]) if "--limit" in a else None, force="--force" in a)
