"""Entry plan: for a stock you do not hold (or do) and a time frame of a few months, what to do today and which two triggers to wait for.

Everything comes from the daily chart, not from analysts' targets or news:
  levels      support = the nearest confirmed swing low below the price, resistance = the nearest swing high above it (swings: 3-bar pivots at least
              1 ATR apart over the last 126 sessions); the next support below is shown as the deeper floor.
  today       the upside to resistance is set against the downside to support, with the daily and weekly lean (outlook.py):
                downtrend on both charts          -> Do not buy
                just broke out above a high       -> Wait for the retest of the breakout level
                upside at least 2x the downside   -> Buy now (stop just under support)
                upside under 1.5x the downside    -> Do not buy at this price
                otherwise                         -> Wait for a better entry
  trigger 1   Breakout: a daily close above resistance, then buy the retest of that level (resistance + 0.1 to 1.0 ATR); stop = a daily close
              1 ATR below resistance; target 1 = 2x the risk, target 2 = the range projected upward (resistance + resistance - support), never less than 3x the risk.
  trigger 2   Dip: price falls to support (+0.2 to +1.0 ATR) and a green daily candle holds it; stop = a daily close below support (at least 1 ATR below the entry); target = resistance.  Not offered when both charts lean down.
  time        the time stops scale with the horizon: a third of it for a breakout that has not worked, a quarter of it for a dip that has not bounced,
              a fifth of it to wait for either trigger.
For a stock you hold, the same levels give a stop, a trim level, an add level and an exit rule against your average cost.

plan(df, months)            -> the not-holding plan
holding(base, avg_cost)     -> the same levels read for a position (pure)

A mechanical plan from chart levels for study, not personal advice.
"""
import numpy as np

from . import indicators as ix
from . import outlook as ol
from . import structure as st

WINDOW = 126
MONTHS = (1, 3, 6)
# Each holding period reads its own chart, so a 6-month plan is not built from the same swing points as a 1-month one.
#   months -> (bar, swing window in bars, pivot bars each side, minimum swing size in ATR, breakout look-back in bars)
FRAME = {1: ("daily", 126, 3, 1.0, 40),        # last 6 months of daily swings: the nearest floor and ceiling
         3: ("daily", 252, 3, 1.5, 60),        # last 12 months, only the bigger swings
         6: ("weekly", 104, 2, 1.0, 26)}       # last 2 years of weekly swings
BUY_RR, AVOID_RR = 2.0, 1.5
FOMO_WEEK, FOMO_DAY_ATR, FOMO_DAY_PCT = 10.0, 1.5, 5.0     # up 10%+ in 5 sessions, or today a big green candle (1.5 ATR body or +5%): don't chase
RSI_HOT, RSI_COLD = 70, 30
MAX_STOP_PCT = {1: 8.0, 3: 12.0, 6: 18.0}                  # a stop further than this from the price is not a "clear" stop for the period
BOOKING = {"half": "Half at the first target, the rest at the second", "30-30-40": "30% at target 1, 30% at target 2, hold 40% with a trailing stop"}
BROKE_LOOK, BROKE_MAX_ATR = 40, 3.0


def _r(x, d=2):
    return None if x is None else round(float(x), d)


def _pct(a, b):
    return None if not a else round((b / a - 1) * 100, 1)


def _weeks(months, frac, floor):
    return max(floor, int(round(months * 4.35 * frac)))


def _ladder(levels, atr, k=3):
    """Up to k levels, each at least 1 ATR from the one before, so three 'levels' are three real steps, not one cluster."""
    out = []
    for x in levels:
        if not out or abs(x - out[-1]) >= atr:
            out.append(x)
        if len(out) == k:
            break
    return out


def _targets(mid, risk, first, above, booking, last_default):
    """Profit-booking targets above `first`.  above = resistance levels (ascending).  -> [{'price','pct','rule'}]"""
    nxt = [x for x in above if x > first + 0.25 * risk]
    last_default = max(last_default, first + 1.5 * risk)          # a second target is a real step beyond the first
    if booking == "30-30-40":
        t2 = nxt[0] if nxt else max(last_default, first + risk)
        t3 = next((x for x in nxt if x > t2 + 0.25 * risk), None)
        return [{"price": _r(first), "pct": 30, "rule": f"Book 30% at {first:,.2f}."},
                {"price": _r(t2), "pct": 30, "rule": f"Book 30% at {t2:,.2f}" + (" (the next resistance)." if nxt else ".")},
                {"price": _r(t3), "pct": 40, "rule": (f"Hold the last 40% toward {t3:,.2f}" if t3 else "Hold the last 40%")
                 + "; move its stop to your buy price after target 1, then under each new swing low."}]
    return [{"price": _r(first), "pct": 50, "rule": f"Book half at {first:,.2f}."},
            {"price": _r(last_default), "pct": 50, "rule": f"Book the rest at {last_default:,.2f}, or when a close breaks the stop (moved to your buy price after target 1)."}]


def plan(df, months=3, booking="half"):
    """The plan for someone not holding the stock, or {'reason'}.  booking = 'half' or '30-30-40' (how profit is taken)."""
    booking = booking if booking in BOOKING else "half"
    if df is None or len(df) < ol.MIN_ROWS["daily"]:
        return {"reason": "Not enough price history to plan an entry."}
    if months not in MONTHS:
        months = 3
    daily = df
    bar, window, piv, k_atr, broke_look = FRAME[months]
    if bar == "weekly":
        df = ix.resample(daily, "W-FRI")
        if len(df) < 40:
            return {"reason": "Not enough weekly price history to plan a 6-month entry."}
    c, h, l, o = (df[x].to_numpy(float) for x in ("close", "high", "low", "open"))
    n = len(c)
    atr = float(ix.atr(df).iloc[-1])
    if not np.isfinite(atr) or atr <= 0:
        return {"reason": "Not enough price history to plan an entry."}
    p = float(c[-1])
    sw = [s for s in st.swings(df, piv, piv, k_atr) if s[0] >= n - window]
    sup = sorted((s[2] for s in sw if s[1] == "L" and s[2] < p), reverse=True)
    res = sorted(s[2] for s in sw if s[1] == "H" and s[2] > p)
    deeper = [x for x in sup[1:] if sup and x <= sup[0] - atr]                                # the next floor must be a real step below, not a neighbour
    S, S2, R = (sup[0] if sup else None), (deeper[0] if deeper else None), (res[0] if res else None)
    sups, ress = _ladder(sup, atr), _ladder(res, atr)                                          # up to three real steps each way
    lean = ol.analyze(daily)
    wd = lean.get("weekly", {}).get("direction")
    dd = lean.get("daily", {}).get("direction")
    prior_hi = float(h[-broke_look - 3:-3].max()) if n > broke_look + 3 else None
    broke = prior_hi is not None and p > prior_hi and (p - prior_hi) <= BROKE_MAX_ATR * atr and float(c[-4:-1].min()) <= prior_hi * 1.03
    up, down = (R - p if R else None), (p - S if S else None)
    rr = (up / down) if up and down else None
    base = {"price": _r(p), "atr": _r(atr), "atr_pct": _r(atr / p * 100, 1), "months": months, "as_of": str(daily.index[-1])[:10],          # the last DAILY candle: a weekly bar is labelled with its Friday
            "support": _r(S), "support2": _r(S2), "resistance": _r(R), "breakout_level": _r(prior_hi) if broke else None,
            "up_pct": _pct(p, R) if R else None, "down_pct": round((S / p - 1) * -100, 1) if S else None,
            "down2_pct": round((S2 / p - 1) * -100, 1) if S2 else None, "rr": _r(rr), "lean": {"weekly": wd, "daily": dd},
            "bar": bar, "frame": f"{'weekly' if bar == 'weekly' else 'daily'} swings over the last {window // (52 if bar == 'weekly' else 21)} {'years' if bar == 'weekly' else 'months'}",
            "supports": [{"level": _r(x), "pct": round(float(x / p - 1) * 100, 1)} for x in sups],
            "resistances": [{"level": _r(x), "pct": round(float(x / p - 1) * 100, 1)} for x in ress], "booking": booking}
    # ---- daily facts for the checklist: RSI, trend, weekly support, FOMO (always on the DAILY chart, whatever the plan's frame)
    dc = daily["close"].to_numpy(float)
    d_atr = float(ix.atr(daily).iloc[-1])
    rsi_d = float(ix.rsi(daily["close"]).iloc[-1]) if len(dc) > 20 else None
    dma200 = float(dc[-200:].mean()) if len(dc) >= 200 else None
    uptrend = (dma200 is not None and p > dma200) or wd == "Up"
    wk = ix.resample(daily, "W-FRI")
    w_atr = float(ix.atr(wk).iloc[-1]) if len(wk) > 15 else None
    w_sup = sorted((x[2] for x in st.swings(wk, 2, 2, 1.0) if x[1] == "L" and x[2] < p), reverse=True) if len(wk) > 20 else []
    at_wsup = bool(w_sup and w_atr and p - w_sup[0] <= w_atr)
    wk_gain = round(float(dc[-1] / dc[-6] - 1) * 100, 1) if len(dc) > 6 else None
    o_, c_ = float(daily["open"].iloc[-1]), float(daily["close"].iloc[-1])
    day_pct = round(float(c_ / dc[-2] - 1) * 100, 1) if len(dc) > 1 else 0.0
    big_green = c_ > o_ and ((c_ - o_) >= FOMO_DAY_ATR * d_atr or day_pct >= FOMO_DAY_PCT)
    fomo = (wk_gain is not None and wk_gain >= FOMO_WEEK) or big_green
    rsi_dip = rsi_d is not None and rsi_d < RSI_COLD and (uptrend or at_wsup)
    knife = rsi_d is not None and rsi_d < RSI_COLD and not (uptrend or at_wsup)
    base["daily"] = {"rsi": _r(rsi_d, 1), "dma200": _r(dma200), "uptrend": bool(uptrend), "weekly_support": _r(w_sup[0]) if w_sup else None,
                     "at_weekly_support": at_wsup, "gain_5d_pct": wk_gain, "day_pct": day_pct, "big_green": bool(big_green), "fomo": bool(fomo),
                     "rsi_dip": bool(rsi_dip), "falling_knife": bool(knife)}
    why = []
    if R and S:
        why.append(f"From {p:,.2f}, the nearest resistance is {R:,.2f} ({base['up_pct']:+.1f}%) and the nearest support is {S:,.2f} (-{base['down_pct']:.1f}%): "
                   f"about {rr:.1f} of upside for every 1 of downside.")
    elif R is None and S:
        why.append(f"There is no swing high above the price in the last six months; the nearest support is {S:,.2f} (-{base['down_pct']:.1f}%).")
    elif S is None:
        why.append("There is no confirmed swing low below the price to hang a stop on.")
    if S2:
        why.append(f"If {S:,.2f} fails, the next support is {S2:,.2f} (-{base['down2_pct']:.1f}%).")
    why.append(f"Weekly chart leans {str(wd).lower()}, daily chart leans {str(dd).lower()}.")
    if rsi_dip:
        why.append(f"Daily RSI {rsi_d:.0f} is oversold {'in an uptrend' if uptrend else 'at weekly support'}: a dip-buy signal, taken at support with a stop.")
    elif knife:
        why.append(f"Daily RSI {rsi_d:.0f} is oversold, but the stock is in a downtrend and not at weekly support: that is a falling knife, not a cheap entry.")
    if wd == "Down" and dd == "Down":
        action, tone, head = "Do not buy now", "bad", "Both charts lean down. Wait for the trend to turn rather than buying a fall."
    elif broke:
        action, tone, head = "Wait for the retest", "warn", f"Price has just broken above {prior_hi:,.2f}. Do not chase it: wait for a pullback to that level."
    elif rr is not None and rr >= BUY_RR and dd != "Down" and S:
        action, tone, head = "Buy now", "good", f"The upside is {rr:.1f}x the downside and the daily chart is not leaning down."
    elif rr is not None and rr < AVOID_RR:
        action, tone, head = "Do not buy at this price", "bad", "The room to run is small against the room to fall. This is not the entry."
    else:
        action, tone, head = "Wait for a better entry", "warn", "Neither the upside nor the trend is strong enough to buy at this price. Use the two triggers below."
    if fomo and action == "Buy now":                       # the FOMO rule overrides a buy: after a run-up, the market usually offers support again
        action, tone = "Wait for the pullback", "warn"
        head = (f"Up {wk_gain:.1f}% in five sessions" if wk_gain is not None and wk_gain >= FOMO_WEEK else f"Today is a big green day ({day_pct:+.1f}%)") \
            + ": do not chase it (FOMO rule). Wait for the pullback to support."
    base["decision"] = {"action": action, "tone": tone, "headline": head, "why": why}
    trig = []
    lvl = prior_hi if broke else R
    if lvl:                                                                                    # ---- trigger 1: breakout and retest
        lo, hi_ = lvl + 0.1 * atr, lvl + 1.0 * atr
        mid = (lo + hi_) / 2
        stop = lvl - 1.0 * atr
        risk = mid - stop
        rng = lvl - S if S and lvl > S else 2 * risk
        t1, t2 = mid + 2 * risk, max(lvl + rng, mid + 3 * risk)
        wall = R if broke and R and mid < R < t1 else None          # after a breakout the next swing high can sit before 2x the risk: sellers wait there
        t1_rule = f"Book half at {t1:,.2f} (2x the risk)."
        if wall:
            t1 = wall
            t1_rule = f"Book half at {wall:,.2f}, the next resistance: it comes before 2x the risk, and sellers often wait there."
        rr1 = round((t1 - mid) / risk, 1) if risk > 0 else None
        tg = _targets(mid, risk, t1, ress, booking, t2)
        trig.append({"id": "breakout", "targets": tg, "title": "Breakout buy", "condition": ("The breakout is already in: buy only on a pullback to the breakout level." if broke
                                                                              else f"A {bar} close above {lvl:,.2f}."),
                     "entry": [_r(lo), _r(hi_)], "entry_rule": f"Buy the retest of {lvl:,.2f}, between {lo:,.2f} and {hi_:,.2f}. Do not chase the first spike.",
                     "stop": _r(stop), "stop_rule": f"A {bar} close below {stop:,.2f}.", "t1": _r(t1), "t2": _r(t2),
                     "t1_rule": t1_rule, "t2_rule": f"Book the rest at {t2:,.2f} (the range projected upward).",
                     "time_stop_weeks": _weeks(months, 1 / 3, 2), "time_rule": f"If it has not reached {t1:,.2f} within {_weeks(months, 1 / 3, 2)} weeks of the breakout, exit: do not hold a failed breakout.",
                     "risk_pct": round(risk / mid * 100, 1), "reward_pct": round((t1 / mid - 1) * 100, 1), "rr": rr1})
    if S and not (wd == "Down" and dd == "Down"):                                              # ---- trigger 2: dip buy at support
        hi_ = min(S + 1.0 * atr, p)                                                            # a dip buy zone is never above today's price
        lo = min(S + 0.2 * atr, S + 0.3 * (hi_ - S))
        in_zone = p <= S + 1.0 * atr                                                           # the price is already down at support
        mid = (lo + hi_) / 2
        stop = min(S, mid - 1.0 * atr)
        risk = mid - stop
        tgt = R if R else mid + 3 * risk
        if tgt > mid:
            cond = (f"The price is already near support ({S:,.2f}). Wait for a green {bar} candle that closes above {S:,.2f}." if in_zone else
                    f"Price falls to {S:,.2f} to {hi_:,.2f} and a green {bar} candle closes above {S:,.2f}.")
            if rsi_dip:
                cond = f"Oversold (daily RSI {rsi_d:.0f}) {'in an uptrend' if uptrend else 'at weekly support'}: a dip-buy signal. " + cond
            trig.append({"id": "dip", "title": "Dip buy", "rsi_dip": bool(rsi_dip), "targets": _targets(mid, risk, tgt, ress, booking, mid + 3 * risk if tgt < mid + 3 * risk else tgt + risk),
                         "condition": cond,
                         "entry": [_r(lo), _r(hi_)], "entry_rule": f"Buy between {lo:,.2f} and {hi_:,.2f} after that green candle.", "stop": _r(stop),
                         "stop_rule": f"A {bar} close below {stop:,.2f}.", "t1": _r(tgt), "t2": None, "t1_rule": f"Target {tgt:,.2f}" + (" (the resistance above)." if R else " (3x the risk)."),
                         "t2_rule": None, "time_stop_weeks": _weeks(months, 1 / 4, 2),
                         "time_rule": f"If it has not bounced toward {tgt:,.2f} within {_weeks(months, 1 / 4, 2)} weeks, exit.",
                         "risk_pct": round(risk / mid * 100, 1), "reward_pct": round((tgt / mid - 1) * 100, 1), "rr": round((tgt - mid) / risk, 1) if risk > 0 else None})
    base["triggers"] = trig
    base["checklist"] = checklist(base, trig, p, months)
    chg = []                                                                                   # what would change today's chart reading
    if broke and R:
        chg.append(f"If it never pulls back to {prior_hi:,.2f}: do not chase. After {5 if bar == 'daily' else 2} {bar} closes without a retest the entry is "
                   f"missed, not failed: re-run the plan. A {bar} close above {R:,.2f} starts a new breakout case at that level.")
    elif broke:
        chg.append(f"If it never pulls back to {prior_hi:,.2f}: do not chase. Wait for the next base and a fresh breakout.")
    if S:
        chg.append(f"A {bar} close below {S:,.2f} breaks the floor: no dip buy until a new support forms.")
    if R and not broke:
        chg.append(f"A {bar} close above {R:,.2f} turns this into a breakout: buy the retest.")
    base["change"] = chg
    base["skip_after_weeks"] = _weeks(months, 1 / 5, 2)
    base["skip_rule"] = f"If neither trigger happens within {base['skip_after_weeks']} weeks, skip this stock for this holding period. Do not force it."
    base["alerts"] = [{"label": t["title"], "level": t["entry"][0] if t["id"] == "dip" else (lvl or t["entry"][0]),
                       "rule": t["condition"]} for t in trig] + ([{"label": "Hard stop for any entry", "level": _r(S), "rule": f"Do not hold on a {bar} close below {S:,.2f}."}] if S else [])
    base["summary"] = [f"Action today: {action.upper()}."] + [f"{t['title']}: {t['condition']} Stop {t['stop']:,.2f}, first target {t['t1']:,.2f} (risk {t['risk_pct']}%, reward {t['reward_pct']}%)."
                                                               for t in trig] + [base["skip_rule"]]
    base["assumptions"] = [f"Levels come from {base['frame']}, not from analysts' targets or company news.",
                           f"Stops are on a {bar} close, so a dip that recovers before the {'week' if bar == 'weekly' else 'day'} ends does not trigger them.",
                           "A plan from chart levels, not a forecast or advice."]
    return base


def checklist(base, trig, p, months):
    """The five questions to answer before any buy, from this plan's own numbers.  -> {'items': [{'q','ok','detail'}], 'ok', 'verdict'}"""
    d = base["daily"]
    zone = next((t for t in trig if t["entry"][0] <= p <= t["entry"][1] * 1.002), None)
    near = next((t for t in sorted(trig, key=lambda t: abs((t["entry"][0] + t["entry"][1]) / 2 - p))), None)
    ref = zone or near
    items = []
    if zone:
        items.append({"q": "Is the price in a buy zone?", "ok": True, "detail": f"Yes: {p:,.2f} is inside the {zone['title'].lower()} zone {zone['entry'][0]:,.2f}-{zone['entry'][1]:,.2f}."})
    else:
        items.append({"q": "Is the price in a buy zone?", "ok": False, "detail": f"No: {p:,.2f} is between zones."
                      + (f" Nearest: {near['title'].lower()} at {near['entry'][0]:,.2f}-{near['entry'][1]:,.2f}." if near else " No buy zone below the price right now.")})
    if ref and ref.get("stop") and ref["stop"] < p:
        sp = round((1 - ref["stop"] / p) * 100, 1)
        clear = sp <= MAX_STOP_PCT.get(months, 12.0)
        items.append({"q": "Is the stop clear?", "ok": clear, "detail": f"Stop {ref['stop']:,.2f} on a {base['bar']} close (-{sp}% from today)"
                      + ("." if clear else f": further than the {MAX_STOP_PCT.get(months, 12.0):g}% a {months}-month trade should risk.")})
        tgt = next((x["price"] for x in ref.get("targets") or [] if x.get("price") and x["price"] > p), ref.get("t1"))
        rr = (tgt - p) / (p - ref["stop"]) if tgt and tgt > p else None
        items.append({"q": "Is reward:risk 2 or more?", "ok": bool(rr and rr >= BUY_RR),
                      "detail": (f"(target {tgt:,.2f} - price {p:,.2f}) / (price - stop {ref['stop']:,.2f}) = {rr:.1f}" if rr else "No target above today's price.")
                      + ("" if rr and rr >= BUY_RR else f"; needs {BUY_RR:g} or more, so skip at this price.")})
    else:
        items.append({"q": "Is the stop clear?", "ok": False, "detail": "No support below the price to set a stop on."})
        items.append({"q": "Is reward:risk 2 or more?", "ok": False, "detail": "Cannot be worked out without a stop."})
    r = d["rsi"]
    if r is None:
        items.append({"q": "Is RSI below 70?", "ok": True, "detail": "Not enough history for RSI."})
    elif r >= RSI_HOT:
        items.append({"q": "Is RSI below 70?", "ok": False, "detail": f"No: daily RSI {r:.0f} is overbought. Wait for it to cool."})
    elif d["falling_knife"]:
        items.append({"q": "Is RSI below 70?", "ok": False, "detail": f"RSI {r:.0f} is oversold in a downtrend, away from weekly support: a falling knife, not a buy."})
    else:
        items.append({"q": "Is RSI below 70?", "ok": True, "detail": f"Yes: daily RSI {r:.0f}" + (" (oversold in an uptrend: a dip-buy signal)." if d["rsi_dip"] else ".")})
    why_fomo = ([f"up {d['gain_5d_pct']:.1f}% in five sessions"] if d["gain_5d_pct"] is not None and d["gain_5d_pct"] >= FOMO_WEEK else []) \
        + ([f"today is a big green day ({d['day_pct']:+.1f}%)"] if d["big_green"] else [])
    items.append({"q": "Am I buying without FOMO?", "ok": not d["fomo"],
                  "detail": ("No: " + " and ".join(why_fomo) + ". Wait for it to come back to support.") if d["fomo"] else
                  f"Yes: {d['gain_5d_pct']:+.1f}% in five sessions, no big green day." if d["gain_5d_pct"] is not None else "Yes."})
    bad = [i for i in items if not i["ok"]]
    return {"items": items, "ok": not bad, "passed": len(items) - len(bad),
            "verdict": "All 5 yes: the checklist allows a buy." if not bad else f"Wait: {len(bad)} of 5 is not yes ({', '.join(i['q'].rstrip('?').lower() for i in bad)})."}


def holding(base, avg_cost):
    """The same levels read for someone who already holds the stock at avg_cost."""
    if not base or "price" not in base or not avg_cost or avg_cost <= 0:
        return None
    p, S, R, atr = base["price"], base.get("support"), base.get("resistance"), base["atr"]
    pnl = round((p / avg_cost - 1) * 100, 1)
    wd, dd = base["lean"]["weekly"], base["lean"]["daily"]
    stop = S - 0.5 * atr if S else None
    lines = [f"You are {'up' if pnl >= 0 else 'down'} {abs(pnl):.1f}% on an average cost of {avg_cost:,.2f}."]
    if S is not None and p < S:
        action, tone = "Reduce or exit", "bad"
        lines.append(f"Price is below the nearest support ({S:,.2f}), so the chart has lost its floor.")
    elif wd == "Down" and dd == "Down":
        action, tone = "Reduce or exit", "bad"
        lines.append("Both charts lean down: the trend is against the position.")
    elif R is not None and base["rr"] is not None and base["rr"] < 1:
        action, tone = "Hold, do not add", "warn"
        lines.append("Little room to the next resistance compared with the room to the support below: do not add at this price.")
    else:
        action, tone = "Hold", "good"
        lines.append("The charts are not leaning down and the price is above support.")
    out = {"action": action, "tone": tone, "pnl_pct": pnl, "lines": lines,
           "stop": _r(stop), "stop_rule": f"Exit on a daily close below {stop:,.2f}." if stop else None,
           "trim": R, "trim_rule": f"Consider trimming near {R:,.2f}, the nearest resistance." if R else "No resistance overhead: trail the stop up under each new swing low.",
           "add_rule": next((t["entry_rule"] for t in base["triggers"] if t["id"] == "breakout"), None)}
    if stop and stop > avg_cost:
        out["lines"].append(f"The stop ({stop:,.2f}) is above your cost, so a stop-out would still book a profit.")
    return out
