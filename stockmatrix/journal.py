"""Trade journal: record trades with the plan (entry, stop, target, size) and the reason, close them, and see what the record says.

A trade's risk is what it loses if the stop is hit: quantity x |entry - stop|.  R is the result in units of that risk, so +2R means the trade made twice
what it risked and -1R means the stop was hit: (exit - entry) / (entry - stop), which also works for short trades.  Statistics need a fair number of
closed trades before they mean anything, so under 20 closed trades the summary carries a plain warning.

validate(body)      -> clean new-trade dict or raises ValueError with a readable message
validate_close(body, trade) -> (exit_price, closed_date, note)
enrich(row)         adds risk amount, planned reward:risk, and for closed trades the P/L and R
summary(rows)       win rate, average R, expectancy, profit factor, open risk and a per-setup table

Personal record keeping, not advice.
"""
from datetime import date

SIDES = ("long", "short")
MIN_TRADES = 20


def _num(body, key, required=True, lo=0.0):
    v = body.get(key)
    if v in (None, ""):
        if required:
            raise ValueError(f"{key.replace('_', ' ').capitalize()} is required.")
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{key.replace('_', ' ').capitalize()} must be a number.")
    if not x > lo:
        raise ValueError(f"{key.replace('_', ' ').capitalize()} must be above {lo:g}.")
    return x


def _day(v, label):
    try:
        d = date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ValueError(f"{label} must be a date (YYYY-MM-DD).")
    if d > date.today():
        raise ValueError(f"{label} cannot be in the future.")
    return d.isoformat()


def validate(body):
    sym = str(body.get("symbol") or "").strip().upper()
    if not sym or len(sym) > 30:
        raise ValueError("Enter the stock symbol.")
    side = str(body.get("side") or "long").lower()
    if side not in SIDES:
        raise ValueError("Side must be long or short.")
    entry, stop = _num(body, "entry"), _num(body, "stop")
    target = _num(body, "target", required=False)
    qty = _num(body, "qty")
    if qty != int(qty):
        raise ValueError("Quantity must be a whole number of shares.")
    if side == "long" and not stop < entry:
        raise ValueError("For a long trade the stop must be below the entry.")
    if side == "short" and not stop > entry:
        raise ValueError("For a short trade the stop must be above the entry.")
    if target is not None and ((side == "long" and target <= entry) or (side == "short" and target >= entry)):
        raise ValueError("The target must be on the profit side of the entry.")
    return {"symbol": sym, "side": side, "entry": entry, "stop": stop, "target": target, "qty": int(qty),
            "opened": _day(body.get("opened") or date.today().isoformat(), "Opened date"), "setup": str(body.get("setup") or "").strip()[:40],
            "thesis": str(body.get("thesis") or "").strip()[:500]}


def validate_close(body, trade):
    px = _num(body, "exit_price")
    day = _day(body.get("closed") or date.today().isoformat(), "Closed date")
    if day < trade["opened"]:
        raise ValueError("The close date cannot be before the open date.")
    return px, day, str(body.get("exit_note") or "").strip()[:500]


def enrich(t):
    risk_ps = abs(t["entry"] - t["stop"])
    out = {**t, "risk_amount": round(risk_ps * t["qty"], 2), "cost": round(t["entry"] * t["qty"], 2),
           "planned_rr": round(abs(t["target"] - t["entry"]) / risk_ps, 2) if t.get("target") else None}
    if t["status"] == "closed" and t.get("exit_price") is not None:
        sign = 1 if t["side"] == "long" else -1
        out["pnl"] = round(sign * (t["exit_price"] - t["entry"]) * t["qty"], 2)
        out["r"] = round(sign * (t["exit_price"] - t["entry"]) / risk_ps, 2)
    return out


def summary(rows):
    rows = [enrich(r) for r in rows]
    closed = [r for r in rows if r["status"] == "closed"]
    opn = [r for r in rows if r["status"] == "open"]
    out = {"open": len(opn), "closed": len(closed), "open_risk": round(sum(r["risk_amount"] for r in opn), 2)}
    if not closed:
        return {**out, "note": "Close a trade to see your results."}
    wins, losses = [r for r in closed if r["pnl"] > 0], [r for r in closed if r["pnl"] <= 0]
    gross_w, gross_l = sum(r["pnl"] for r in wins), -sum(r["pnl"] for r in losses)
    by = {}
    for r in closed:
        k = r["setup"] or "No setup named"
        b = by.setdefault(k, {"setup": k, "trades": 0, "wins": 0, "r": 0.0, "pnl": 0.0})
        b["trades"] += 1
        b["wins"] += r["pnl"] > 0
        b["r"] += r["r"]
        b["pnl"] += r["pnl"]
    table = sorted(({"setup": b["setup"], "trades": b["trades"], "win_rate": round(b["wins"] / b["trades"] * 100), "avg_r": round(b["r"] / b["trades"], 2),
                     "pnl": round(b["pnl"], 2)} for b in by.values()), key=lambda b: -b["trades"])
    out.update({"win_rate": round(len(wins) / len(closed) * 100, 1), "avg_r": round(sum(r["r"] for r in closed) / len(closed), 2),
                "avg_win_r": round(sum(r["r"] for r in wins) / len(wins), 2) if wins else None,
                "avg_loss_r": round(sum(r["r"] for r in losses) / len(losses), 2) if losses else None,
                "profit_factor": round(gross_w / gross_l, 2) if gross_l else None, "total_pnl": round(sum(r["pnl"] for r in closed), 2),
                "best": max(closed, key=lambda r: r["r"])["symbol"], "worst": min(closed, key=lambda r: r["r"])["symbol"], "by_setup": table,
                "note": None if len(closed) >= MIN_TRADES else f"Only {len(closed)} closed trades: too few to say much. Results become meaningful after about {MIN_TRADES}."})
    return out
