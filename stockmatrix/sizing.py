"""Risk-first position sizing: decide how much to lose if the stop is hit, and let that set the quantity.

    quantity = floor(capital x risk% / (entry - stop))

Capped so the position never costs more than the capital.  Reference targets are 1R, 2R and 3R above the entry, where R is the per-share
risk (entry - stop).  Long positions only, like the rest of the app.  Charges are not included: brokerage, STT and other costs lower
every result a little, and matter most for small positions and tight stops.

size(capital, risk_pct, entry, stop)  -> dict, or raises ValueError with a message fit to show the user
"""
import math

MAX_RISK_PCT = 5.0
WIDE_STOP_PCT = 10.0
BIG_POSITION_PCT = 25.0


def _num(x, name):
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise ValueError(f"Enter a number for {name}.")
    if not math.isfinite(v):
        raise ValueError(f"Enter a number for {name}.")
    return v


MAX_POSITION = {"Conservative": 15.0, "Moderate": 20.0, "Aggressive": 30.0}   # the most of your capital one trade may tie up


def size(capital, risk_pct, entry, stop, max_position_pct=None, factor=1.0):
    """max_position_pct caps the position's cost as a share of capital (diversification); factor scales the quantity (0.5 = half size, set by
    the trade call when the set-up only reaches the watch level)."""
    capital, risk_pct, entry, stop = _num(capital, "capital"), _num(risk_pct, "risk per trade"), _num(entry, "entry price"), _num(stop, "stop price")
    if capital <= 0:
        raise ValueError("Capital must be more than zero.")
    if not 0 < risk_pct <= MAX_RISK_PCT:
        raise ValueError(f"Risk per trade must be between 0 and {MAX_RISK_PCT:g}% of capital.")
    if entry <= 0 or stop <= 0:
        raise ValueError("Prices must be more than zero.")
    if stop >= entry:
        raise ValueError("The stop must be below the entry price (the app is long-only).")
    risk_amount = capital * risk_pct / 100
    per_share = entry - stop
    qty = math.floor(risk_amount / per_share * max(0.0, min(1.0, factor)))
    capped, limited = False, False
    if qty * entry > capital:
        qty, capped = math.floor(capital / entry), True
    if max_position_pct and qty * entry > capital * max_position_pct / 100:
        qty, limited = math.floor(capital * max_position_pct / 100 / entry), True
    notes = []
    if factor < 1:
        notes.append(f"{'Half' if factor == 0.5 else f'{factor:g}x'} size: the set-up score reaches only the watch level, so the trade call takes a smaller position.")
    if limited:
        notes.append(f"Limited to {max_position_pct:g}% of your capital in one stock, so one trade cannot dominate the portfolio. You risk less than "
                     f"{risk_pct:g}% here; that is the point.")
    if qty < 1:
        notes.append("The risk budget is too small for even one share at this stop distance: widen the risk, raise capital or choose a closer stop.")
    if capped:
        notes.append("Limited by capital: the position would cost more than your capital, so it was reduced. Your actual risk is lower than planned.")
    stop_pct = per_share / entry * 100
    if stop_pct > WIDE_STOP_PCT:
        notes.append(f"The stop is {stop_pct:.1f}% below entry, which is wide for a short-term trade.")
    value = qty * entry
    if not max_position_pct and capital and value / capital * 100 > BIG_POSITION_PCT:
        notes.append(f"This position is {value / capital * 100:.0f}% of your capital in one stock: consider a smaller size for diversification.")
    r = lambda x: round(x, 2)
    return {"capital": r(capital), "risk_pct": risk_pct, "entry": r(entry), "stop": r(stop), "risk_amount": r(risk_amount), "per_share_risk": r(per_share),
            "stop_pct": r(stop_pct), "quantity": qty, "position_value": r(value), "position_pct": r(value / capital * 100), "max_loss": r(qty * per_share),
            "targets": [{"r": k, "price": r(entry + k * per_share), "gain": r(qty * k * per_share)} for k in (1, 2, 3)], "notes": notes}
