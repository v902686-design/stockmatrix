"""Live order-flow recorder: Upstox Market Data Feed V3 (full mode) -> classified prints in flowstore.

    pip install -r requirements-recorder.txt          (upstox-python-sdk: WebSocket + protobuf decoding)
    python -m stockmatrix.flowrecorder                 record today's session (waits for 09:14 IST, stops at 15:31 IST)
    python -m stockmatrix.flowrecorder --daemon        the same every trading day
    STOCKMATRIX_FLOW_RECORDER=1 (API server)           run the daemon inside the API process, in a background thread

How a print is classified (Classifier, pure and tested):
  * volume = the rise in the day's traded volume (vtt) since the previous snapshot.  The feed sends snapshots, not every trade, so one print can
    hold several trades; a snapshot with no new volume is a quote update and makes no print.
  * side = the quote rule against the PREVIOUS snapshot's best bid / ask (the quotes the trade hit): at or above the ask = aggressive buyer,
    at or below the bid = aggressive seller.  Between them, the tick rule: above the last price = buyer, below = seller, unchanged = the
    previous side.  A zero ask or bid (a known feed glitch) is treated as missing.
"""
import argparse
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from . import flowstore

IST = timezone(timedelta(hours=5, minutes=30))
OPEN, CLOSE = (9, 14), (15, 31)
FLUSH_SECS = 1.0
RESYNC_SECS = 60


class Classifier:
    def __init__(self):
        self.s = {}

    def tick(self, key, ts_ms, ltp, vtt, bid=None, ask=None):
        """-> (ts_ms, price, qty, side) or None."""
        st = self.s.get(key)
        bid = bid if bid and bid > 0 else None
        ask = ask if ask and ask > 0 else None
        if st is None:
            self.s[key] = {"vtt": vtt, "ltp": ltp, "bid": bid, "ask": ask, "side": 0}
            return None
        out = None
        dv = (vtt or 0) - (st["vtt"] or 0)
        if dv > 0 and ltp:
            if st["ask"] and ltp >= st["ask"]:
                side = 1
            elif st["bid"] and ltp <= st["bid"]:
                side = -1
            elif st["ltp"] and ltp > st["ltp"]:
                side = 1
            elif st["ltp"] and ltp < st["ltp"]:
                side = -1
            else:
                side = st["side"]
            st["side"] = side
            out = (int(ts_ms), float(ltp), float(dv), int(side))
        if vtt and vtt >= (st["vtt"] or 0):
            st["vtt"] = vtt
        st.update(ltp=ltp or st["ltp"], bid=bid or st["bid"], ask=ask or st["ask"])
        return out


def parse_feed(msg):
    """Decoded V3 message -> [(instrument_key, ts_ms, ltp, vtt, best_bid, best_ask)].  Tolerates the SDK's dict and the raw camelCase layout."""
    out = []
    for key, f in ((msg or {}).get("feeds") or {}).items():
        ff = f.get("fullFeed") or f.get("ff") or {}
        m = ff.get("marketFF") or ff.get("indexFF") or {}
        lt = m.get("ltpc") or f.get("ltpc") or {}
        if not lt:
            continue
        q = ((m.get("marketLevel") or {}).get("bidAskQuote") or [{}])
        top = q[0] if q else {}
        num = lambda x: float(x) if x not in (None, "") else None
        out.append((key, int(num(lt.get("ltt")) or time.time() * 1000), num(lt.get("ltp")), num(m.get("vtt")),
                    num(top.get("bidP")), num(top.get("askP"))))
    return out


class Recorder:
    def __init__(self, cache, client, store=None, log=print):
        self.cache, self.client, self.store, self.log = cache, client, store or flowstore.store(), log
        self.cls, self.buf, self.lock = Classifier(), [], threading.Lock()
        self.keys = {}                 # instrument key -> symbol
        self.streamer = None

    def on_message(self, msg):
        rows = []
        for key, ts, ltp, vtt, bid, ask in parse_feed(msg):
            p = self.cls.tick(key, ts, ltp, vtt, bid, ask)
            if p and key in self.keys:
                rows.append((self.keys[key], *p))
        if rows:
            with self.lock:
                self.buf += rows

    def flush(self):
        with self.lock:
            rows, self.buf = self.buf, []
        self.store.add(rows)

    def _resolve(self, symbols):
        out = {}
        for s in symbols:
            try:
                f = self.client.lookup(s, "NSE")
                if f:
                    out[f[0]] = s
            except Exception as e:
                self.log(f"skip {s}: {type(e).__name__}")
        return out

    def sync(self):
        """Subscribe to symbols added since the last check (admin list or user requests)."""
        want = self._resolve([s for s in flowstore.wanted(self.cache) if s not in self.keys.values()])
        if want and self.streamer is not None:
            self.streamer.subscribe(list(want), "full")
            self.keys.update(want)
            self.log(f"recording {len(self.keys)}: +{', '.join(want.values())}")

    def run_session(self, until):
        try:
            import upstox_client
        except ImportError:
            self.log("upstox-python-sdk is not installed: pip install -r requirements-recorder.txt")
            return False
        self.store.prune()
        self.keys = self._resolve(flowstore.wanted(self.cache))
        if not self.keys:
            self.log("nothing to record: set STOCKMATRIX_FLOW_SYMBOLS, add stocks in Admin, or press Record on the Order flow tab")
        conf = upstox_client.Configuration()
        conf.access_token = self.client.token
        self.streamer = upstox_client.MarketDataStreamerV3(upstox_client.ApiClient(conf), list(self.keys) or ["NSE_INDEX|Nifty 50"], "full")
        self.streamer.on("message", self.on_message)
        self.streamer.on("error", lambda e: self.log(f"feed error: {e}"))
        self.streamer.auto_reconnect(True, 5, 20) if hasattr(self.streamer, "auto_reconnect") else None
        self.streamer.connect()
        self.log(f"recording {len(self.keys)} symbols until {until:%H:%M} IST")
        last_sync = time.time()
        try:
            while datetime.now(IST) < until:
                time.sleep(FLUSH_SECS)
                self.flush()
                if time.time() - last_sync > RESYNC_SECS:
                    self.sync()
                    last_sync = time.time()
        finally:
            self.flush()
            try:
                self.streamer.disconnect()
            except Exception:
                pass
        return True


def _at(d, hm):
    return datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=IST)


def run(daemon=False, log=print):
    from . import provider, service
    service.cache()
    cl = provider.client()
    if cl is None:
        log("Upstox is not configured (UPSTOX_ANALYTICS_TOKEN)")
        return
    while True:
        now = datetime.now(IST)
        start, end = _at(now, OPEN), _at(now, CLOSE)
        if now.weekday() < 5 and now < end:
            if now < start:
                time.sleep((start - now).total_seconds())
            Recorder(service.cache(), cl, log=log).run_session(end)
        if not daemon:
            return
        nxt = _at(now + timedelta(days=1), OPEN)
        time.sleep(max(60, (nxt - datetime.now(IST)).total_seconds()))


def start_in_background(log=print):
    """For the API server (STOCKMATRIX_FLOW_RECORDER=1)."""
    t = threading.Thread(target=run, kwargs={"daemon": True, "log": log}, daemon=True, name="flowrecorder")
    t.start()
    return t


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--daemon", action="store_true")
    a = ap.parse_args()
    run(daemon=a.daemon, log=lambda m: print(f"{datetime.now(IST):%H:%M:%S} {m}", file=sys.stderr))
