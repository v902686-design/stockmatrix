"""Checks your Upstox setup step by step and says exactly what is wrong.

    source .venv/bin/activate
    export UPSTOX_ANALYTICS_TOKEN="..."      # same terminal
    python check_upstox.py            # or:  python check_upstox.py TCS

Read-only: it only downloads the instrument list, reads candles and one quote.  The token is never printed.
"""
import os
import sys
from datetime import date, timedelta

from stockmatrix.upstox_client import RateLimited, TokenExpired, UpstoxClient, UpstoxError


def step(n, title):
    print(f"\n[{n}] {title}")


def ok(msg):
    print(f"    OK    {msg}")


def bad(msg, fix=None):
    print(f"    FAIL  {msg}")
    if fix:
        print(f"          -> {fix}")


def main(symbol="NTPC", client=None, out=print):
    symbol = symbol.upper()
    failures = 0
    step(1, "Token is visible to this program")
    tok = os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_ACCESS_TOKEN")
    if client is None:
        if not tok:
            bad("UPSTOX_ANALYTICS_TOKEN is not set in THIS terminal.",
                'run:  export UPSTOX_ANALYTICS_TOKEN="your-token"   then run this check (and start the app) from the same terminal')
            return 1
        ok(f"token found, {len(tok)} characters" + ("  (that looks short: did you copy the whole token?)" if len(tok) < 40 else ""))
        if tok != tok.strip() or '"' in tok or " " in tok:
            bad("the token contains spaces or quotation marks", "re-copy it and export it again without extra characters")
            failures += 1
        client = UpstoxClient(tok)
    else:
        ok("using a supplied client")

    step(2, "Instrument list (maps symbols to Upstox keys)")
    found = None
    try:
        found = client.lookup(symbol)
        if found:
            ok(f"{symbol} -> {found[0]}  ({found[1]})")
        else:
            bad(f"{symbol} is not in the NSE equity list", "use the exact NSE trading symbol, e.g. NTPC, TCS, RELIANCE")
            failures += 1
    except UpstoxError as e:
        bad(f"could not download the instrument list: {e}", "check your internet / DNS (curl -I https://assets.upstox.com); until this works the app falls back to Yahoo")
        failures += 1
    if not found:
        return failures or 1

    step(3, "Daily candles (needs a valid token)")
    try:
        df = client.candles_df(found[0], "days", 1, date.today() - timedelta(days=60), date.today())
        ok(f"{len(df)} candles, latest {df.index[-1]:%Y-%m-%d}  close {df['close'].iloc[-1]:,.2f}")
    except TokenExpired as e:
        bad(str(e), "open https://account.upstox.com/developer/apps#analytics, generate/copy the Analytics Token, export it again")
        return failures + 1
    except (UpstoxError, RateLimited) as e:
        bad(f"{e}")
        failures += 1

    step(4, "Minute candles (needed for Scalping and Intraday)")
    try:
        m = client.candles_df(found[0], "minutes", 5, date.today() - timedelta(days=5), date.today())
        ok(f"{len(m)} five-minute candles, latest {m.index[-1]:%Y-%m-%d %H:%M}")
    except (UpstoxError, RateLimited) as e:
        bad(f"{e}", "paste this line to the developer: the minute endpoint was written from the docs and has not been tested live")
        failures += 1

    step(5, "Live quote")
    try:
        q = client.ltp([found[0]]).get(found[0])
        ok(f"last price {q['price']:,.2f}" if q else "no quote returned (normal when the market is closed)")
    except (UpstoxError, RateLimited) as e:
        bad(f"{e}")
        failures += 1

    step(6, "Benchmark and sector indices (relative strength)")
    failures += check_indices(client)

    print("\nRESULT: " + ("everything works. In the app tick 'Refresh data' once to drop any result cached before the token was set." if not failures
                          else f"{failures} problem(s) above. The app will fall back to Yahoo (daily data only) until they are fixed."))
    return failures


def check_indices(client):
    """Each index the app compares against: the key as Upstox spells it, and whether daily candles come back.  A FAIL here is what
    shows in the app as 'Nifty Midcap 100 is not available'.  Returns the number of failures among the size benchmarks."""
    from stockmatrix.marketdata import SECTOR_INDEX
    from stockmatrix.upstox_client import INDEX_KEYS
    fails = 0
    want = [("Nifty 50", INDEX_KEYS["^NSEI"], True), ("Nifty Midcap 100", INDEX_KEYS["NIFTY_MIDCAP_100.NS"], True),
            ("Nifty Smallcap 100", INDEX_KEYS["^CNXSC"], True)] + [(n, k, False) for n, k in SECTOR_INDEX.items()]
    for label, key, needed in want:
        real = client.resolve(key)
        note = "" if real == key else f"  (asked for '{key}', the instrument file spells it '{real}')"
        try:
            df = client.candles_df(real, "days", 1, date.today() - timedelta(days=400), date.today())
            ok(f"{label}: {len(df)} days via {real}{note}")
        except (UpstoxError, RateLimited) as e:
            if needed:
                bad(f"{label}: {real}: {e}{note}", "the app then tries Yahoo; if that fails too, relative strength uses the Nifty 50 only")
            else:
                print(f"    WARN  {label}: {real}: {e}{note}  (the sector comparison is skipped for this sector)")
            fails += 1 if needed else 0
    return fails


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1] if len(sys.argv) > 1 else "NTPC") else 0)
