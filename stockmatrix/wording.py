"""Two ways of wording the same analysis.

Admin and Premium users read the advisory wording (what the numbers suggest doing).  Standard users read a neutral, descriptive
version of the same sentences: what the numbers show, without telling anyone what to do.  The analysis is computed and cached once, in the
advisory wording; neutral(...) rewrites the sentences when a Standard user is shown the result.

Add a rule when you add an advisory sentence: (pattern, replacement).  The rules only touch the fixed phrases; numbers pass through.
"""
import re

ADVISORY_ROLES = ("admin", "premium")


def advisory(role):
    return role in ADVISORY_ROLES


def _ref(m, idx):
    price = m.group(idx)
    return f" Nearest buy-zone reference level: Rs {price}." if price else ""


_PLAIN = [
    # technical card
    ("Too little price history to score reliably; revisit once it has 100+ sessions.", "Too little price history to score reliably (100+ sessions are needed)."),
    ("Trend supports your buy. Confirm valuation and fundamentals.", "Price trend is strong: price is above its key averages with supportive momentum."),
    ("Wait, or hold/build a smaller position; scale in as checks turn green.", "Price trend is mixed: some trend and momentum checks pass and others do not."),
    ("Avoid adding even if cheap; wait for the trend to repair.", "Price trend is weak: price is below its key averages or momentum is negative."),
    ("  strong but extended: don't chase", "  strong but extended"),
    ("extended, wait for a pullback", "extended above the 20-EMA"),
    ("Business quality and trend agree. Stagger entries over 2-3 tranches.", "Business quality and price trend agree."),
    ("Fundamentals look good but the price trend is negative. Don't catch a falling knife: wait for a close above the 50-DMA then 200-DMA, weekly RSI above 50 and a MACD crossover.",
     "Fundamentals look good but the price trend is negative: price is below its 50- and 200-day averages, weekly RSI is below 50 and MACD has not turned."),
    ("Good business at a rich price with an unconvincing trend. Wait for a pullback or a trend upgrade.", "Good business at a rich price with an unconvincing trend."),
    ("Neither side is convincing. Revisit next month.", "Neither side is convincing."),
    ("Trend is strong but fundamentals have gaps (listed below). Keep the position moderate.", "Trend is strong but fundamentals have gaps (listed below)."),
    # call explanations (investor view)
    ("There is not enough reported financial data to judge the business, so no investment call is made. Check again after the next results.",
     "There is not enough reported financial data to judge the business, so no call is made."),
    ("The price is rising but the business numbers are weak. That is not an investment case. If you trade it, use the Trade Planner with a strict exit line.",
     "The price is rising but the business numbers are weak. The Trade Planner covers shorter horizons."),
    ("does not offer a reason to override that. Revisit after the next results.", "does not offset that."),
    ("A good business at a rich price. Keep the position modest and add on pullbacks rather than paying up now.", "A good business at a rich price."),
    ("Strong business; the weak trend only affects timing. Build the position slowly in small tranches and expect short-term volatility.",
     "Strong business; the weak price trend affects timing, not the business quality."),
    (" Valuation is on the high side, so keep tranches small.", " Valuation is on the high side."),
    ("Strong business, but the price has run ahead of its averages. Wait for a dip, then build in tranches.", "Strong business, but the price has run ahead of its averages."),
    (" Staged buy zones: ", " Buy-zone reference levels: "),
    ("Strong business, but the price trend is broken. Wait for a weekly close back above the long-term average before buying.",
     "Strong business; the price trend is weak (price is below its long-term average)."),
    ("Strong business, but today is a poor entry point. Wait for a dip toward the pullback zone or a breakout, then build in tranches.",
     "Strong business; most of today's entry checks do not pass."),
    ("Good time to start: price is near support and the fall to the exit line is limited.", "Most entry checks pass: price is near support."),
    ("Fair time to start: buy in stages rather than all at once.", "Some entry checks pass and others do not."),
]

_RE = [
    (r"EXTENDED: price stretched \(RSI > (\d+) or > (\d+)% above long DMA\); don't chase, wait for a pullback",
     r"EXTENDED: price is stretched (RSI above \1, or more than \2% above its long-term average)"),
    (r"(ILLIQUID: median traded value Rs [\d.,]+ Cr/day); use limit orders, small size", r"\1"),
    (r"Poor time to start: the long-term trend is broken\. Wait for a weekly close back above the (\d+)-DMA \(Rs ([\d,]+)\)\.",
     r"Price is below its \1-DMA (Rs \2)."),
    (r"Poor time to start: wait for .*?\.$", "Most entry checks do not pass today."),
    (r"Trend supports a buy, but this is a poor entry point\. .*? Confirm valuation and fundamentals\.",
     "Price trend is strong, but most of today's entry checks do not pass."),
    (r"^poor entry point today: .*", "most of today's entry checks do not pass"),
    (r"Good business, but the price trend is broken\. Buy only after a weekly close above the (\d+)-DMA \(Rs ([\d,]+)\)\.",
     r"Good business; the price is below its \1-DMA (Rs \2)."),
    (r"Good business, but the price trend is broken\. Buy only after the price recovers above its long-term average\.",
     "Good business; the price is below its long-term average."),
    (r"A good business at a rich price\. Buy only at or below Rs ([\d,]+), where the valuation becomes acceptable\.",
     r"A good business at a rich price. At Rs \1 the P/E would be within the sector's acceptable range."),
    (r"Strong chart, unproven business: start small, or wait for the results\. Business quality is mixed, so the full position waits for a business score of (\d+)\+ at the next results\.",
     "Price trend is strong; business quality is mixed."),
    (r"Strong business, but today is a poor entry point\. Buy only on a dip to Rs ([\d,]+)-([\d,]+)\.",
     r"Strong business; most of today's entry checks do not pass. Reference zone: Rs \1-\2."),
    (r"Business quality is mixed but (.*?)\. If you buy, keep the position small and review after each result\.", r"Business quality is mixed and \1."),
    (r"(Business quality is mixed and .*?)\. Not compelling for a long-term portfolio yet; watch the next results\.", r"\1."),
    (r"(A good business, but the price is rich and .*?)\. Waiting for a lower entry improves the long-term return\.", r"\1."),
    (r"(Strong business and .*?)\. Build the position in 2-3 tranches(?: over a few months)?\.", r"\1."),
    # holding summary
    (r"^NO CALL ON YOUR HOLDING (\(.*?\)): financial data is not sufficient\. Do not add fresh money until it is\.",
     r"POSITION SUMMARY \1: financial data is not sufficient to assess the business."),
    (r"^HOLD, AND ADD GRADUALLY (\(.*?\)): the business is strong\. Review at each quarterly result; a drop in profit or cash flow is the signal to reassess, "
     r"not a price dip\.(?: Add only near Rs ([\d,.]+) or lower\.)?$",
     lambda m: f"POSITION SUMMARY {m.group(1)}: the business scores strong. Quarterly profit and cash flow are the figures to track.{_ref(m, 2)}"),
    (r"^HOLD (\(.*?\)): good business at a rich price\. Do not add at today's price\.(?: Add only near Rs ([\d,.]+) or lower\.)? "
     r"Consider booking part of a large gain if the valuation keeps stretching\.$",
     lambda m: f"POSITION SUMMARY {m.group(1)}: a good business at a rich price.{_ref(m, 2)}"),
    (r"^HOLD AND REVIEW (\(.*?\)): quality is mixed\. Do not add fresh money; decide after the next results\.", r"POSITION SUMMARY \1: business quality is mixed."),
    (r"^REDUCE GRADUALLY (\(.*?\)): business numbers are weak and you are in profit\. Consider selling in stages and moving to stronger businesses\.",
     r"POSITION SUMMARY \1: business numbers are weak and the position is in profit."),
    (r"^REVIEW YOUR HOLDING (\(.*?\)): business numbers are weak\. Do not average down\. Consider exiting in stages, for example on a bounce toward your average price\.",
     r"POSITION SUMMARY \1: business numbers are weak and the position is below your average cost."),
]
_COMPILED = [(re.compile(p, re.S), r) for p, r in _RE]


def neutral_text(s):
    if not isinstance(s, str) or len(s) < 8:
        return s
    for a, b in _PLAIN:
        if a in s:
            s = s.replace(a, b)
    for rx, rep in _COMPILED:
        s = rx.sub(rep, s)
    return s


def neutral(obj):
    """Copy of a result (dicts, lists, strings) with every advisory sentence reworded."""
    if isinstance(obj, dict):                       # the buy / wait / exit decision is advice: Standard accounts do not receive it
        return {k: neutral(v) for k, v in obj.items() if k != "decision"}
    if isinstance(obj, (list, tuple)):
        return type(obj)(neutral(v) for v in obj)
    return neutral_text(obj)


# the Trade Planner's one-line help under each call
HELP_ADVISORY = {"BUY / ENTER": "The set-up meets your risk profile's threshold.", "ACCUMULATE": "The long-term case meets your risk profile's threshold.",
                 "WATCH / WAIT": "Not there yet: wait for a better score or better price.", "AVOID": "The set-up is weak for this horizon.",
                 "INSUFFICIENT DATA": "Too few checks could be evaluated."}
HELP_NEUTRAL = {"BUY / ENTER": "The set-up score meets this risk profile's threshold.", "ACCUMULATE": "The long-term score meets this risk profile's threshold.",
                "WATCH / WAIT": "The set-up score is below this risk profile's threshold.", "AVOID": "The set-up is weak for this horizon.",
                "INSUFFICIENT DATA": "Too few checks could be evaluated."}

READ_ADVISORY = ("BUY / ACCUMULATE", "strong business. Build the position in stages.", "WAIT / HOLD / SMALL", "not compelling yet. Keep it small or wait for a better price.",
                 "AVOID", "the business numbers are weak.")
READ_NEUTRAL = ("BUY / ACCUMULATE", "the business scores strong.", "WAIT / HOLD / SMALL", "the numbers are mixed or the price is rich.",
                "AVOID", "the business numbers score weak.")
