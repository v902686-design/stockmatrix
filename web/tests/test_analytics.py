from datetime import datetime, timedelta, timezone

import pytest

from stockmatrix.analytics import Analytics, ist_day_start, period

IST = timezone(timedelta(hours=5, minutes=30))


def ts(y, m, d, hh=12, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=IST).timestamp())


NOW = ts(2026, 11, 15, 18)                      # Sunday 15 Nov 2026, 18:00 IST


@pytest.fixture
def an():
    a = Analytics(":memory:")
    for i, (uid, prov, first) in enumerate([("google:a", "google", ts(2026, 11, 2)), ("facebook:b", "facebook", ts(2026, 11, 9)),
                                            ("google:c", "google", ts(2026, 11, 14))]):
        a.upsert_user(uid, prov, f"{uid[-1]}@x.com", f"User {uid[-1]}", now=first)
    L = a.log
    # Mon 9 Nov: a analyses NTPC (miss, upstox 2 calls), b analyses NTPC (hit)
    L("visit", "google:a", "s1", ts=ts(2026, 11, 9, 10))
    L("analysis", "google:a", "s1", "NTPC", "NSE", True, False, 900, 2, 0, "BUY IN TRANCHES", "upstox", ts=ts(2026, 11, 9, 10, 1))
    L("analysis", "facebook:b", "s2", "NTPC", "NSE", True, True, 20, 0, 0, "BUY IN TRANCHES", "cache", ts=ts(2026, 11, 9, 10, 2))
    # Sat 14 Nov 23:50 IST and Sun 15 Nov 00:10 IST: crosses the IST midnight
    L("analysis", "google:c", "s3", "TCS", "NSE", True, False, 1500, 2, 0, "WATCHLIST - WAIT FOR TREND", "upstox", ts=ts(2026, 11, 14, 23, 50))
    L("analysis", "google:c", "s3", "TCS", "NSE", True, True, 15, 0, 0, "WATCHLIST - WAIT FOR TREND", "cache", ts=ts(2026, 11, 15, 0, 10))
    # Today (Sun 15): NTPC x3 by a, b, c; one failure; two AI summaries (one generated, one cached)
    for u, m in (("google:a", 5), ("facebook:b", 6), ("google:c", 7)):
        L("analysis", u, "s9", "NTPC", "NSE", True, True, 25, 0, 0, "BUY IN TRANCHES", "cache", ts=ts(2026, 11, 15, 11, m))
    L("analysis", "google:a", "s9", "BADSYM", "NSE", False, None, 300, 1, 0, error="No price data", ts=ts(2026, 11, 15, 11, 30))
    L("ai_summary", "google:a", "s9", "NTPC", "NSE", True, False, ai_generated=1, ts=ts(2026, 11, 15, 11, 31))
    L("ai_summary", "google:b", "s9", "NTPC", "NSE", True, True, ai_generated=0, ts=ts(2026, 11, 15, 11, 32))
    return a


def test_ist_day_boundary():
    assert ist_day_start(ts(2026, 11, 15, 0, 10)) == ts(2026, 11, 15, 0, 0)
    assert ist_day_start(ts(2026, 11, 14, 23, 50)) == ts(2026, 11, 14, 0, 0)


def test_volume_buckets_use_ist_and_week_starts_monday(an):
    s, e = ts(2026, 11, 1, 0), NOW
    day = an.volume(s, e, "day").set_index("period")
    assert day.loc["2026-11-09", "requests"] == 2 and day.loc["2026-11-14", "requests"] == 1     # 23:50 IST stays on the 14th
    assert day.loc["2026-11-15", "requests"] == 5                                                # 00:10 IST belongs to the 15th
    week = an.volume(s, e, "week").set_index("period")
    assert week.loc["2026-11-09", "requests"] == 8 and set(week.index) == {"2026-11-09"}           # Sunday 15th is in the week of Mon 9th
    assert an.volume(s, e, "month").set_index("period").loc["2026-11", "requests"] == 8
    hour = an.volume(ts(2026, 11, 9, 0), ts(2026, 11, 10, 0), "hour").set_index("period")
    assert hour.loc["2026-11-09 10:00", "requests"] == 2 and hour.loc["2026-11-09 10:00", "users"] == 2


def test_kpis(an):
    k = an.kpis(ts(2026, 11, 1), NOW)
    assert k["analyses"] == 8 and k["active_users"] == 3 and k["total_users"] == 3
    assert k["cache_hit_pct"] == 62.5                        # 5 of 8: b(9th), c(00:10), and a/b/c at 11:05-11:07
    assert k["error_pct"] == 12.5 and k["ai_summaries"] == 2 and k["ai_generated"] == 1
    assert k["dau"] == 3 and k["wau"] == 3 and k["new_users"] == 3 and k["upstox_calls"] == 5


def test_top_stocks_and_trending(an):
    top = an.top_stocks(ts(2026, 11, 1), NOW).set_index("symbol")
    assert top.loc["NTPC", "analyses"] == 5 and top.loc["NTPC", "users"] == 3 and "BADSYM" not in top.index
    assert top.loc["NTPC", "usual_verdict"] == "BUY IN TRANCHES"
    tr = an.trending_stocks(days=3, end=NOW, min_requests=1).set_index("symbol")
    assert tr.loc["NTPC", "current"] == 3 and tr.loc["NTPC", "previous"] == 0 and tr.loc["NTPC", "change_pct"] == 300


def test_heatmap_and_mixes(an):
    hm = an.heatmap(ts(2026, 11, 1), NOW)
    assert hm["requests"].sum() == 8 and set(hm["weekday"]) == {"Mon", "Sat", "Sun"}
    assert an.source_mix(ts(2026, 11, 1), NOW).set_index("source").loc["upstox", "requests"] == 2
    assert an.verdict_mix(ts(2026, 11, 1), NOW).iloc[0]["action"] == "BUY IN TRANCHES"


def test_users_reports(an):
    tu = an.top_users(ts(2026, 11, 1), NOW)
    assert tu.iloc[0]["analyses"] == 3 and tu["email"].notna().all()
    assert an.provider_mix().set_index("provider").loc["google", "users"] == 2
    nr = an.new_vs_returning(ts(2026, 11, 1), NOW, "week").set_index("period")
    assert nr.loc["2026-11-09", "new"] == 2 and nr.loc["2026-11-09", "returning"] == 1          # b,c new that week; a signed up earlier
    ret = an.retention()
    assert ret.loc["2026-11-02", 1] == 100 and ret.loc["2026-11-02", "users"] == 1      # user a signed up wk 2 Nov, active only wk 9 Nov (N=1)


def test_capacity_numbers(an):
    c = an.capacity(ts(2026, 11, 1), NOW, upstox_limit_30min=10, ai_daily_budget=4, ai_cost_inr=0.5, capacity_per_day=20)
    assert c["analyses"] == 8 and c["peak_requests_per_min"] == 1
    assert c["upstox_peak_30min"] == 2 and c["upstox_util_pct"] == 20.0       # windows: 9th 10:00 -> 2 calls, 14th 23:30 -> 2, 15th 11:30 -> 1
    assert c["ai_generated_total"] == 1 and c["ai_cost_inr"] == 0.5 and c["ai_util_pct"] == 25.0
    assert c["capacity_util_pct"] == 25.0                                      # busiest day 5 of 20


def test_projection_slope_and_days_to_capacity():
    import pandas as pd
    d = pd.DataFrame({"day": range(10), "analyses": [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]})
    pr = Analytics._project(d, capacity_per_day=200)
    assert pr["slope_per_day"] == 10.0 and pr["now_level"] == 100.0 and pr["in_30_days"] == 400.0 and pr["days_to_capacity"] == 10
    assert Analytics._project(d.head(3), 200) is None
    flat = pd.DataFrame({"day": range(10), "analyses": [50] * 10})
    assert Analytics._project(flat, 200)["days_to_capacity"] is None


def test_quota_counter_is_per_ist_day(an):
    assert an.count_today("google:a", "analysis", now=ts(2026, 11, 15, 18)) == 1        # today: NTPC ok; the BADSYM failure does not use up quota
    assert an.count_today("google:c", "analysis", now=ts(2026, 11, 15, 18)) == 2        # the 00:10 one and the 11:07 one
    assert an.count_today("google:c", "analysis", now=ts(2026, 11, 14, 23, 55)) == 1


def test_erasure_and_purge(an):
    n = an.delete_user("google:c")
    assert n > 0 and an.export_users()["uid"].tolist().count("google:c") == 0
    assert an.q("SELECT COUNT(*) c FROM events WHERE uid='deleted'").iloc[0]["c"] == n
    assert an.top_stocks(ts(2026, 11, 1), NOW).set_index("symbol").loc["TCS", "analyses"] == 2    # aggregates survive
    assert an.purge_events_older_than(1) > 0


def test_exports_have_no_email_in_events(an):
    ev = an.export_events(ts(2026, 11, 1), NOW)
    assert "email" not in ev.columns and len(ev) == 11
    assert "email" in an.export_users().columns


def test_period_helper():
    s, e = period(7, now=1_000_000)
    assert s == 1_000_000 - 7 * 86400 and e == 1_000_001


def test_watchlist_add_remove_list_cap_and_erasure():
    from stockmatrix.analytics import Analytics
    a = Analytics(":memory:")
    assert a.wl_add("u1", "BEML") and a.wl_add("u1", "BEML") and a.wl_has("u1", "BEML")
    assert a.wl_list("u1")[0]["symbol"] == "BEML"
    assert a.wl_list("u2") == []
    for i in range(30):
        a.wl_add("u3", f"S{i}")
    assert len(a.wl_list("u3")) == a.WATCHLIST_MAX and a.wl_add("u3", "ONEMORE") is False
    a.wl_remove("u1", "BEML")
    assert not a.wl_has("u1", "BEML")
    a.wl_add("u1", "TCS")
    a.delete_user("u1")
    assert a.wl_list("u1") == []


def test_named_watchlists_rename_delete_and_limits():
    import pytest
    from stockmatrix.analytics import Analytics
    a = Analytics(":memory:")
    first = a.wl_lists("u1")[0]
    assert first["name"] == "My watchlist" and first["count"] == 0
    a.wl_add("u1", "BEML")
    lid = a.wl_create("u1", "  Defence  ")
    assert a.wl_lists("u1")[1]["name"] == "Defence"
    a.wl_add("u1", "BEML", lid); a.wl_add("u1", "HAL", lid)
    assert [r["symbol"] for r in a.wl_list("u1", lid)] == ["HAL", "BEML"] or {r["symbol"] for r in a.wl_list("u1", lid)} == {"HAL", "BEML"}
    a.wl_rename("u1", lid, "Defence picks")
    assert a.wl_lists("u1")[1]["name"] == "Defence picks"
    with pytest.raises(ValueError, match="already"):
        a.wl_create("u1", "my WATCHLIST")
    with pytest.raises(ValueError, match="name"):
        a.wl_create("u1", "   ")
    for i in range(3):
        a.wl_create("u1", f"L{i}")
    with pytest.raises(ValueError, match="up to 5"):
        a.wl_create("u1", "Sixth")
    a.wl_remove("u1", "BEML", first["id"])
    assert a.wl_has("u1", "BEML")                       # still on the other list
    assert a.wl_delete_list("u1", lid) and not a.wl_has("u1", "HAL")
    assert a.wl_list("u2") == [] and a.wl_lists("u2")[0]["id"] != first["id"]      # lists are per user
    assert set(a.wl_all_symbols()) == {"BEML"} or a.wl_all_symbols() == []
    a.wl_delete_list("u2", a.wl_lists("u2")[0]["id"]) is False


def test_snapshot_roundtrip_and_old_watchlist_migration():
    from stockmatrix.analytics import Analytics
    a = Analytics(":memory:")
    a.db.execute("INSERT INTO watchlist (uid, symbol, added) VALUES ('u9','TCS',1)"); a.db.commit()
    assert [r["symbol"] for r in a.wl_list("u9")] == ["TCS"]
    a.snap_put("TCS", {"name": "Tata", "price": 10.5, "low52": 8, "high52": 12, "tech_pct": 70, "tech_label": "STRONG", "fund_pct": 55,
                       "fund_label": "MIXED", "action": "HOLD", "as_of": "x"}, now=123)
    g = a.snap_get(["TCS", "NOPE"])
    assert set(g) == {"TCS"} and g["TCS"]["price"] == 10.5 and g["TCS"]["updated"] == 123
