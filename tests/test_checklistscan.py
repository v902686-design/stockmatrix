import numpy as np
import pandas as pd

from stockmatrix import checklistscan as cs, crossscan
from stockmatrix.cache import Cache


def _series(closes, start="2024-06-03"):
    c = np.asarray(closes, float)
    idx = pd.bdate_range(start, periods=len(c))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.006, "low": np.minimum(o, c) * 0.994, "close": c, "volume": 5e6}, index=idx)


def _wave(n=320, a=100, b=160, amp=0.06, period=22):
    t = np.arange(n)
    return np.linspace(a, b, n) * (1 + amp * np.sin(2 * np.pi * t / period))


def test_analyze_df_gives_a_record_per_period_and_liquidity():
    r = cs.analyze_df(_series(_wave()))
    assert set(r) == {"1", "3", "6", "adv_cr"} and r["adv_cr"] > 1
    one = r["3"]
    assert {"ok", "passed", "failed", "price", "stop", "rr", "rsi", "gain_5d"} <= set(one)
    assert one["ok"] == (one["passed"] == 5) and len(one["failed"]) == 5 - one["passed"]
    assert cs.analyze_df(_series(_wave(30))) is None                       # not enough history


def _ck(ok, passed, rr, failed=()):
    rec = {"ok": ok, "passed": passed, "failed": list(failed), "failed_detail": "No: up 11% in five sessions." if failed else None, "price": 100.0,
           "zone": {"case": "Dip buy", "lo": 98.0, "hi": 100.5}, "stop": 95.0, "stop_pct": 5.0, "target": 100 + 5 * rr, "rr": rr, "rsi": 45.0,
           "rsi_dip": False, "gain_5d": 1.0}
    return {"1": rec, "3": rec, "6": None, "adv_cr": 50.0}


def test_publish_lists_all_five_first_by_reward_risk_and_near_misses_separately():
    from stockmatrix import sectorindex
    cache = Cache(":memory:")
    recs = [{"v": 2, "symbol": f"S{i}", "name": f"Co{i}", "sector": "P", "industry": "", "pe": 10.0, "mcap": 1e6 - i} for i in range(5)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(recs), 1000)
    cache.set("gcrec:S0", {"v": 2, "ck": _ck(True, 5, 2.1)}, 1000)
    cache.set("gcrec:S1", {"v": 2, "ck": _ck(True, 5, 3.4)}, 1000)
    cache.set("gcrec:S2", {"v": 2, "ck": _ck(False, 4, 2.5, ["Am I buying without FOMO?"])}, 1000)
    cache.set("gcrec:S3", {"v": 2, "ck": _ck(False, 3, 2.5, ["a", "b"])}, 1000)                     # 3 of 5: in neither list
    cache.set("gcrec:S4", {"v": 2, "ck": {**_ck(True, 5, 4.0), "adv_cr": 0.1}}, 1000)                # below the liquidity floor
    out = cs.publish(cache)
    g = out["periods"]["3"]
    assert [r["symbol"] for r in g["picks"]["large"]] == ["S1", "S0"]
    assert [r["symbol"] for r in g["near"]["large"]] == ["S2"] and g["near"]["large"][0]["failed"] == ["Am I buying without FOMO?"]
    assert out["periods"]["6"]["picks"]["large"] == [] and out["scanned"] == 5
    assert cache.get("ck:index")["periods"]["1"]["picks"]["large"][0]["symbol"] == "S1"


def test_the_market_scan_computes_the_checklist_on_the_same_candles(monkeypatch):
    class C:
        def lookup(self, s, e):
            return ("NSE_EQ|X", "X")

        def candles_df(self, *a, **k):
            return _series(_wave())
    m = crossscan.fetch_metrics(C(), "X")
    assert m["ck"] and "3" in m["ck"]


from tests.test_api import P, client, env, sign_in  # noqa: E402,F401  (fixtures)


def test_api_screen_and_count(client, env):
    from stockmatrix import service
    data = {"built": 1.0, "scanned": 5, "periods": {"3": {"picks": {"large": [{"symbol": "S1"}], "mid": [], "small": []}, "near": {}}}}
    env.setattr(service, "checklist_picks", lambda: data)
    import api.routes.market as mk
    env.setitem(mk.SCREEN_FN, "market.checklist", lambda: data)
    admin = sign_in(client, "boss")
    lists = client.get(f"{P}/screens", headers=admin).json()
    row = next(s for g in lists["groups"] for s in g["screens"] if s["id"] == "checklist")
    assert row["title"] == "All 5 Yes" and row["count"] == 1
    assert client.get(f"{P}/screens/checklist", headers=admin).json()["data"]["periods"]["3"]["picks"]["large"][0]["symbol"] == "S1"
