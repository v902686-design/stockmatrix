import random
from datetime import date, datetime, timedelta

from stockmatrix import core


def candles(n, drift=0.0005, start=100.0, seed=1, end=None):
    """n weekday candles ending at `end` (default: last weekday before today)."""
    rnd = random.Random(seed)
    end = end or date.today() - timedelta(days=1)
    days, d = [], end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()
    p, out = start, []
    for d in days:
        p *= 1 + rnd.gauss(drift, 0.015)
        out.append({"d": d, "h": p * 1.01, "l": p * 0.99, "c": p, "v": 1e6 * rnd.uniform(.5, 1.5)})
    return out


YRS = ["Mar 2020", "Mar 2021", "Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025", "TTM"]
QH = ["Dec 2024", "Mar 2025", "Jun 2025", "Sep 2025", "Dec 2025", "Mar 2026", "Jun 2026", "Sep 2026"]
SCREENER_DATA = {
    "basis": "consolidated",
    "top": {"Market Cap": [150000.], "Current Price": [300.], "Book Value": [120.], "Stock P/E": [16.], "ROE": [17.], "ROCE": [18.], "Dividend Yield": [1.5]},
    "rng": {"Compounded Profit Growth": {"3 Years": 14., "5 Years": 12.}, "Compounded Sales Growth": {"3 Years": 11.}},
    "qh": QH, "q": {"Net Profit": [100, 110, 105, 115, 120, 125, 118, 130], "Sales": [1000, 1050, 1020, 1100, 1150, 1180, 1130, 1220]},
    "ph": YRS, "pl": {"Net Profit": [300, 350, 380, 420, 460, 500, 490], "EPS": [3, 3.5, 3.8, 4.2, 4.6, 5, 4.9], "OPM %": [18, 19, 19, 20, 20, 21, 21],
                      "Profit before tax": [400, 450, 500, 550, 600, 650, 640], "Interest": [20, 22, 25, 24, 23, 22, 22], "Operating Profit": [500, 550, 580, 620, 660, 700, 690]},
    "bh": YRS[:-1], "bs": {"Borrowing": [500, 500, 520, 500, 480, 450], "Equity Capital": [100] * 6, "Reserves": [1500, 1700, 1900, 2100, 2400, 2700]},
    "ch": YRS[:-1], "cf": {"Free Cash Flow": [100, 120, 90, 130, 150, 160], "Cash from Operating Activity": [300, 330, 320, 360, 400, 430]},
    "ratios": {"ROCE %": [16, 17, 17, 18, 18, 18], "Debtor Days": [40, 41, 40, 42, 41, 40]}, "rh": YRS[:-1],
    "sh": {"Promoters": [52., 52, 52, 52, 52.]}, "cls": {}, "cls_text": "Utilities | Power Generation", "analysis": [], "pe_hist": None}


def synthetic(sym="TEST", drift=0.0005):
    """-> {'symbol','name','technical','fundamental'} exactly as service._compute returns."""
    d = candles(300, drift)
    nif = candles(300, 0.0003, 20000, seed=2)
    tech = core.technical_from_candles(sym, "NSE", d, d[-1]["c"], nif, nif[-1]["c"], now=datetime(2026, 11, 15, 12))
    tech["name"] = "Test Co"
    fund = core.score_fundamental(SCREENER_DATA, today=date(2026, 11, 15))
    fund["name"] = "Test Co"
    return {"symbol": sym, "name": "Test Co", "technical": tech, "fundamental": fund}
