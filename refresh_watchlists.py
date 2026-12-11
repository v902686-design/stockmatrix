"""End-of-day refresh of every watched stock.  Schedule it after the market closes (NSE closes 15:30 IST), for example:

    CRON_TZ=Asia/Kolkata
    45 15 * * 1-5  cd /path/to/stockmatrix && .venv/bin/python refresh_watchlists.py

The Watchlist page also refreshes any stock whose numbers pre-date the latest close when somebody opens it, so a missed run only
delays the update until the next visit.
"""
from stockmatrix import service

if __name__ == "__main__":
    service.init()
    syms = service.analytics().wl_all_symbols()
    n = service.refresh_snapshots(syms, force=True, only_stale=False)
    print(f"Refreshed {n} of {len(syms)} watched stocks.")
