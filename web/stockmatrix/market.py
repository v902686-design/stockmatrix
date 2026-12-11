"""NSE trading-hours helpers (IST).  Exchange holidays are not modelled: on a holiday we simply refresh a
little more often than needed, which costs nothing."""
from datetime import datetime, time as dtime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    IST = ZoneInfo("Asia/Kolkata")
except Exception:                                   # no tzdata (e.g. Windows): India has no DST
    IST = timezone(timedelta(hours=5, minutes=30), "IST")

OPEN, CLOSE = dtime(9, 15), dtime(15, 45)           # 15:45 = 15 min after close so the last candle is final


def now_ist():
    return datetime.now(IST)


def is_market_open(now=None):
    now = now or now_ist()
    return now.weekday() < 5 and OPEN <= now.time() <= CLOSE


def next_open(now=None):
    now = now or now_ist()
    d = now.date()
    cand = datetime.combine(d, OPEN, tzinfo=now.tzinfo)
    if now >= cand:
        d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return datetime.combine(d, OPEN, tzinfo=now.tzinfo)


def cache_ttl(now=None, live=900, closed_cap=12 * 3600):
    """Seconds a result stays fresh: 15 min while the market is open, otherwise until just before the next open."""
    now = now or now_ist()
    if is_market_open(now):
        return live
    return int(max(live, min(closed_cap, (next_open(now) - now).total_seconds() - 600)))
