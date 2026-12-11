"""Nightly pre-warm: python -m stockmatrix.prewarm [--ai] [--file symbols.txt] [--top 200]

Run after the close (cron / scheduler, e.g. 16:30 IST).  It fills the cache so users get instant answers and
never trigger Upstox / Screener / Claude calls themselves.  Default list: Nifty-style large caps from
DEFAULT_SYMBOLS; pass --file for your own list (one symbol per line).
"""
import sys
import time

from . import service

DEFAULT_SYMBOLS = """RELIANCE TCS HDFCBANK INFY ICICIBANK HINDUNILVR ITC SBIN BHARTIARTL KOTAKBANK LT AXISBANK ASIANPAINT
MARUTI SUNPHARMA TITAN BAJFINANCE NESTLEIND ULTRACEMCO WIPRO NTPC POWERGRID ONGC TATASTEEL M&M HCLTECH TECHM
ADANIPORTS COALINDIA JSWSTEEL BAJAJFINSV DRREDDY CIPLA EICHERMOT GRASIM HEROMOTOCO BRITANNIA TATAMOTORS""".split()


def load_symbols(argv):
    if "--file" in argv:
        with open(argv[argv.index("--file") + 1]) as f:
            syms = [x.strip().upper() for ln in f for x in ln.split("#")[0].replace(",", " ").split() if x.strip()]
    else:
        syms = list(DEFAULT_SYMBOLS)
    if "--top" in argv:
        syms = syms[:int(argv[argv.index("--top") + 1])]
    return syms


def run(symbols, with_ai=False, delay=4.0, log=print):
    ok = failed = 0
    for sym in symbols:
        try:
            service.analyze(sym, "NSE", None, with_ai=with_ai)
            service.price_series(sym, "NSE")
            ok += 1
            log(f"ok     {sym}")
        except service.AnalysisError as e:
            failed += 1
            log(f"FAILED {sym}: {e}")
        time.sleep(delay)                      # be polite to Screener.in; Upstox has its own client-side limiter
    service.cache().delete_expired()
    log(f"done: {ok} ok, {failed} failed; cache {service.cache().stats()}")
    return ok, failed


if __name__ == "__main__":
    info = service.init()
    print(f"price source: {'Upstox (Yahoo fallback)' if info['upstox'] else 'Yahoo only (set UPSTOX_ANALYTICS_TOKEN)'}")
    run(load_symbols(sys.argv[1:]), with_ai="--ai" in sys.argv)
