import numpy as np
import pandas as pd
import pytest

from stockmatrix import flowrecorder as fr, flowstore as fs, orderflow as of, volprofile as vp


def candles(rows, start="2026-11-26 09:15"):
    """rows = [(open, high, low, close, volume)] one minute apart."""
    idx = pd.date_range(start, periods=len(rows), freq="1min")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx)


# --------------------------------------------------------------------------------------------- volume profile
def bimodal():
    """Two balance areas (around 100 and 110) joined by a thin, fast area near 105."""
    rows = []
    rows += [(100, 100.5, 99.5, 100, 5000)] * 60
    rows += [(104.8, 105.2, 104.8, 105.2, 300)] * 3
    rows += [(110, 110.5, 109.5, 110, 3000)] * 60
    return candles(rows)


def test_poc_value_area_and_nodes():
    p = vp.build(bimodal(), rows=60)
    assert 99.4 <= p["poc"] <= 100.5                                       # the heavier balance area holds the POC (rows are named by their lower edge)
    tot = sum(x["vol"] for x in p["levels"])
    inside = sum(x["vol"] for x in p["levels"] if p["val"] <= x["price"] <= p["vah"])
    assert inside >= 0.70 * tot - 1                                        # the value area holds at least 70% of the volume
    assert any(99 <= n["price"] <= 101 for n in p["hvn"]) and any(109 <= n["price"] <= 111 for n in p["hvn"])
    assert any(102 <= n["price"] <= 108 for n in p["lvn"])                 # the thin area between them is an LVN


def test_reading_names_position_and_nodes():
    p = vp.build(bimodal(), rows=60)
    r = vp.read(p, 112.0, prev={"poc": 100, "vah": 101, "val": 99})
    assert r["position"] == "above value" and any("POC" in x for x in r["lines"]) and any("initiative" in x for x in r["lines"])
    assert vp.read(p, p["poc"])["position"] == "inside value"
    assert vp.build(candles([(1, 1, 1, 1, 0)])) is None


def test_step_is_round_and_never_below_the_tick():
    assert vp.step_for(100, 100.2, 80) == 0.05 and vp.step_for(2000, 2080, 80) == 1


# --------------------------------------------------------------------------------------------- footprint and signals
def prints(spec, t="2026-11-26 10:00"):
    """spec = [(price, qty, side)] -> prints in one 5-minute bar."""
    ts = pd.Timestamp(t)
    return pd.DataFrame([(ts + pd.Timedelta(seconds=i), p, q, s) for i, (p, q, s) in enumerate(spec)], columns=["ts", "price", "qty", "side"])


def test_footprint_delta_and_stacked_buy_imbalance():
    spec = [(px, 10, -1) for px in (100.0, 100.1, 100.2, 100.3, 100.4)] + [(px, 10, 1) for px in (100.0, 100.1, 100.2, 100.3, 100.4)]
    spec += [(px, 200, 1) for px in (100.5, 100.6, 100.7)] + [(px, 5, -1) for px in (100.5, 100.6, 100.7)]
    bars = of.from_prints(prints(spec), 5, step=0.1)
    assert len(bars) == 1 and bars[0]["delta"] == 600 - 15 and bars[0]["mode"] == "live"
    sig = of.signals(bars)
    st = [s for s in sig if s["kind"] == "stacked"]
    assert len(st) == 1 and st[0]["side"] == "buy" and "100.50-100.70" in st[0]["title"] and "support" in st[0]["text"]


def test_absorption_at_the_low():
    # heavy selling at the two lowest rows, yet the bar closes near its high
    spec = [(100.0, 300, -1), (100.1, 250, -1), (100.0, 20, 1), (100.2, 30, 1), (100.3, 30, 1), (100.4, 40, 1), (100.5, 40, 1), (100.5, 10, -1)]
    bars = of.from_prints(prints(spec), 5, step=0.1)
    a = of.absorption(bars[0])
    assert a and a["side"] == "bull" and a["price"] == 100.0


def test_exhaustion_at_a_new_high():
    prev = of.from_prints(prints([(99.0, 50, 1), (99.5, 50, 1)], "2026-11-26 09:55"), 5, step=0.1)[0]
    spec = [(100.0, 100, 1), (100.1, 120, 1), (100.2, 60, 1), (100.3, 20, 1), (100.4, 3, 1), (100.0, 40, -1)]
    bar = of.from_prints(prints(spec), 5, step=0.1)[0]
    e = of.exhaustion(bar, prev)
    assert e and e["side"] == "bear" and e["price"] == 100.4


def test_delta_divergence_and_estimate_mode_makes_no_imbalance_claims():
    rows = [(100, 100.5, 99.8, 100.4, 1000)] * 10 + [(100.4, 101.5, 100.3, 100.35, 4000)] * 5     # new high, closes at the bottom: selling
    bars = of.from_candles(candles(rows), 5)
    assert all(b["mode"] == "estimate" for b in bars)
    sig = of.signals(bars)
    assert {s["kind"] for s in sig} <= {"divergence"}                     # no stacked / absorption / exhaustion from an estimate
    assert any(s["kind"] == "divergence" and s["side"] == "bear" for s in sig)
    assert any("Estimated" in x for x in of.summary(bars, sig))


# --------------------------------------------------------------------------------------------- recorder and store
def test_classifier_quote_rule_then_tick_rule():
    c = fr.Classifier()
    assert c.tick("k", 1, 100, 1000, 99.9, 100.1) is None                 # first snapshot only sets the state
    assert c.tick("k", 2, 100.1, 1050, 100.0, 100.2) == (2, 100.1, 50.0, 1)      # at the previous ask: buyer
    assert c.tick("k", 3, 100.0, 1070, 99.9, 100.1) == (3, 100.0, 20.0, -1)      # at the previous bid: seller
    assert c.tick("k", 4, 100.0, 1070, 99.9, 100.1) is None               # no new volume: a quote update
    assert c.tick("k", 5, 100.05, 1080, 0, 0) == (5, 100.05, 10.0, 1)     # between bid and ask: tick rule (up from 100.0)
    assert c.tick("k", 6, 100.05, 1090, None, None)[3] == 1               # unchanged price keeps the previous side


def test_parse_feed_and_recorder_buffer():
    msg = {"feeds": {"NSE_EQ|INE1": {"fullFeed": {"marketFF": {"ltpc": {"ltp": 10.5, "ltt": "1000", "ltq": "5"},
                                                                 "marketLevel": {"bidAskQuote": [{"bidP": 10.4, "askP": 10.6}]}, "vtt": "100"}}}}}
    assert fr.parse_feed(msg) == [("NSE_EQ|INE1", 1000, 10.5, 100.0, 10.4, 10.6)]
    s = fs.FlowStore(":memory:")
    r = fr.Recorder(cache=None, client=None, store=s, log=lambda m: None)
    r.keys = {"NSE_EQ|INE1": "ABC"}
    r.on_message(msg)
    msg2 = {"feeds": {"NSE_EQ|INE1": {"fullFeed": {"marketFF": {"ltpc": {"ltp": 10.6, "ltt": "2000"}, "marketLevel": {"bidAskQuote": [{"bidP": 10.5, "askP": 10.7}]}, "vtt": "130"}}}}}
    r.on_message(msg2)
    assert r.buf == [("ABC", 2000, 10.6, 30.0, 1)]
    r.flush()
    assert r.buf == []


def test_store_and_recording_list(monkeypatch):
    from stockmatrix.cache import Cache
    s = fs.FlowStore(":memory:")
    day = pd.Timestamp("2026-11-26 10:00").tz_localize(fs.IST)
    ms = int(day.timestamp() * 1000)
    s.add([("ABC", ms, 100.0, 10, 1), ("ABC", ms + 1000, 100.1, 5, -1), ("XYZ", ms, 50.0, 1, 1)])
    df = s.prints("abc", day.date())
    assert list(df["qty"]) == [10, 5] and str(df["ts"].iloc[0]) == "2026-11-26 10:00:00"
    c = Cache(":memory:")
    monkeypatch.setenv("STOCKMATRIX_FLOW_SYMBOLS", "RELIANCE")
    monkeypatch.setenv("STOCKMATRIX_FLOW_MAX", "3")
    c.set("flow:symbols", ["TCS"], 3600)
    assert fs.request(c, "infy")[0] and fs.wanted(c) == ["RELIANCE", "TCS", "INFY"]
    assert fs.request(c, "SBIN") == (False, 3)                             # the list is full


# --------------------------------------------------------------------------------------------- service and API
def test_service_mixes_estimate_then_live(monkeypatch):
    from stockmatrix import service
    from stockmatrix.cache import Cache
    c = Cache(":memory:")
    monkeypatch.setattr(service, "cache", lambda: c)
    y = candles([(99, 99.5, 98.5, 99, 1000)] * 30, "2026-11-25 09:15")
    t = candles([(100, 100.4, 99.6, 100.2, 2000)] * 60, "2026-11-26 09:15")
    m1 = pd.concat([y, t])

    class MD:
        def intraday(self, sym, minutes=1, days=3, exch="NSE"):
            return m1
    monkeypatch.setattr(service, "MarketData", MD)
    s = fs.FlowStore(":memory:")
    monkeypatch.setattr(fs, "_store", s)
    ms = int(pd.Timestamp("2026-11-26 09:45").tz_localize(fs.IST).timestamp() * 1000)
    s.add([("ABC", ms + i * 1000, 100.0 + (i % 5) * 0.1, 10, 1 if i % 2 else -1) for i in range(200)])
    r = service.orderflow("ABC", "today", 5)
    assert r["mode"] == "mixed" and r["live_from"].startswith("2026-11-26 09:45")
    assert r["bars"][0]["mode"] == "estimate" and r["bars"][-1]["mode"] == "live" and r["prev"]["poc"] is not None
    assert r["profile"]["sessions"] == 1 and r["reading"]["position"]


from tests.test_api import P, client, env, sign_in  # noqa: E402,F401  (fixtures)


def test_api_orderflow_and_record(client, env):
    from stockmatrix import service
    env.setattr(service, "orderflow", lambda sym, rng, bar: {"symbol": sym, "range": rng, "bar_minutes": bar, "profile": {"poc": 1}})
    admin = sign_in(client, "boss")
    assert client.get(f"{P}/planner/orderflow?symbol=TCS&range=5d&bar=15", headers=admin).json()["range"] == "5d"
    r = client.post(f"{P}/planner/orderflow/record", headers=admin, json={"symbol": "tcs"}).json()
    assert r["symbol"] == "TCS" and r["accepted"]
    resp = client.put(f"{P}/admin/orderflow/symbols", headers=admin, json={"symbols": ["reliance", "bad symbol!", "RELIANCE"]})
    syms = resp.json()
    assert resp.status_code == 200, resp.text
    assert syms["symbols"] == ["RELIANCE"]
