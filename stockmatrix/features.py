"""Visibility switches for every tab and component, per role.

From Admin > Visibility the admin chooses, for Premium and for Standard users separately, which tabs and components are shown.  Premium sees
everything by default; Standard (the public) starts with DEFAULT_HIDDEN switched off; a switched-off component is stored in the cache database (so it survives restarts) and is not drawn for that role.
Admins always see everything, unless they use "Preview as" to see the app the way a Premium or Standard user does.

This hides what is shown on screen.  It is not a security boundary: the numbers are still computed.  The PDF report contains the call,
the price levels and the plan, so it is offered only when all three are visible.

Adding a component: add one Feature(...) line to REGISTRY, then wrap the drawing code in `if vis("<id>"):` in app.py.
"""
from dataclasses import dataclass

KEY = "features:hidden"                      # before roles existed: one list for everybody; still honoured until a role list is saved
ROLES = ("premium", "standard")
FOREVER = 10 * 365 * 86400


@dataclass(frozen=True)
class Feature:
    id: str
    group: str
    title: str
    about: str = ""


GROUPS = ["Tabs", "Market tab", "Stock Research page", "Trade Planner page", "Watch List page"]

REGISTRY = [
    Feature("tab.market", "Tabs", "Market", "The market overview page."),
    Feature("tab.research", "Tabs", "Stock Research", "Search and the full analysis of one stock."),
    Feature("tab.sectors", "Tabs", "Sectors", "Browse sectors, industries and their companies."),
    Feature("tab.planner", "Tabs", "Trade Planner", "Horizon-based buy zones, trims and exit lines."),
    Feature("tab.watch", "Tabs", "Watch List", "Each user's own watchlists."),
    Feature("tab.journal", "Tabs", "Trade Journal", "A private record of the user's trades with R-multiples and win rate. Off for Standard users by default."),

    Feature("market.indices", "Market tab", "Index tiles", "Nifty, Sensex and the other index tiles."),
    Feature("market.movers", "Market tab", "Top gainers and losers"),
    Feature("market.sectors", "Market tab", "Sector performance", "Leading and lagging sectors today."),
    Feature("market.breadth", "Market tab", "Market breadth", "Advances against declines."),
    Feature("market.golden_cross", "Market tab", "Golden crossover list", "Best 10 per size group."),
    Feature("market.momentum", "Market tab", "Momentum breakouts list", "Decoded patterns, breakout trigger, invalidation, score and the top-3 breakdown."),
    Feature("market.reclaim", "Market tab", "200-day reclaim list"),
    Feature("market.reversal", "Market tab", "Early reversal list (50-day reclaim)", "Below the 200-day, just back above the 50-day, with room to the 200-day."),
    Feature("market.volume", "Market tab", "Volume gainers list", "Stocks that closed higher on volume well above their 20-day average. Best 15 per size group."),
    Feature("market.structure", "Market tab", "Higher top, higher bottom list", "Swing-structure uptrends with volume, trend and momentum behind them. Best 10 per size group."),
    Feature("market.trader", "Market tab", "Chart setups list (short-term)", "Candlestick patterns, 20-day breakouts and pullbacks, each at a meaningful level. Standard users see the pattern only: no score, stop or targets."),
    Feature("market.trader_warn", "Market tab", "Weakness signals list (short-term)", "Bearish candlestick patterns on stocks, as warnings. Standard users see the pattern only."),
    Feature("market.smc", "Market tab", "Smart-money setups list (short-term)", "Break of structure with a liquidity sweep, order block or price gap, ranked by how many agree. Standard users see the elements only: no score, stop or targets."),
    Feature("market.garp", "Market tab", "Quality at a reasonable price (GARP) list", "Filters by size group and sector, research notes and value-trap rejects."),
    Feature("market.checklist", "Market tab", "All 5 Yes screen", "Stocks where the entry plan's five pre-buy questions are all yes, per plan period and size group, with near misses."),

    Feature("research.call", "Stock Research page", "The call", "The Buy / Accumulate / Hold / Avoid verdict and its explanation, and the My holding advice."),
    Feature("research.facts", "Stock Research page", "Key facts and number tiles", "The facts strip in the header and the tiles under it."),
    Feature("research.watch", "Stock Research page", "Watchlist star"),
    Feature("research.report", "Stock Research page", "PDF report button", "The report contains the call, price levels and plan, so it also needs those three visible."),
    Feature("research.tab.fundamental", "Stock Research page", "Fundamental tab"),
    Feature("research.tab.technical", "Stock Research page", "Technical tab"),
    Feature("research.tab.shareholding", "Stock Research page", "Shareholding tab"),
    Feature("research.tab.quarterly", "Stock Research page", "Quarterly results tab"),
    Feature("research.tab.ai", "Stock Research page", "AI summary tab"),
    Feature("research.ai_research", "Stock Research page", "AI research (Claude searches the web: bull / bear case, what the scorecard misses)"),
    Feature("research.chart", "Stock Research page", "Price chart and 52-week range"),
    Feature("research.fairvalue", "Stock Research page", "Fair value", "One per-share value, with the method chosen for the kind of company (cyclical, steady, asset-heavy, bank or growth), with confidence, where today's price sits and a what-if panel. Standard users see only the multiples (P/E against sector and own history)."),
    Feature("research.levels", "Stock Research page", "Price levels", "Support, resistance and buy-zone levels card."),
    Feature("research.plan", "Stock Research page", "Your plan", "The staged buy, trim and exit plan card."),

    Feature("planner.call", "Trade Planner page", "The call", "The verdict badge and its explanation in the planner header."),
    Feature("planner.levels", "Trade Planner page", "Levels chart and table", "Buy zones, trims and the exit line."),
    Feature("planner.plan", "Trade Planner page", "Your plan", "The plan card under the levels."),
    Feature("planner.charts", "Trade Planner page", "Charts", "Weekly (1 year) and daily (6 months) candlestick charts with the chart pattern, candlestick patterns, levels, the plan's stop and target lines, and a summary. Off for Standard users by default; if switched on they see patterns and levels without a lean."),
    Feature("planner.entry", "Trade Planner page", "Entry plan", "What to do today and which two triggers to wait for, for a stock the user does not hold or holds, over 1, 3 or 6 months. Off for Standard users by default."),
    Feature("planner.signals", "Trade Planner page", "Signals tab"),
    Feature("planner.orderflow", "Trade Planner page", "Order flow tab", "Volume profile (POC, VAH, VAL, HVN, LVN), footprint, delta and order-flow signals (stacked imbalance, absorption, exhaustion, delta divergence), live where the recorder runs."),
    Feature("planner.fundamentals", "Trade Planner page", "Fundamentals tab"),
    Feature("planner.sip", "Trade Planner page", "SIP plan tab"),
    Feature("planner.ai", "Trade Planner page", "AI summary tab"),

    Feature("watch.price", "Watch List page", "Price and 52-week range", "Also used by the watchlist card on the Stock Research home page."),
    Feature("watch.fundamental", "Watch List page", "Fundamental score"),
    Feature("watch.technical", "Watch List page", "Technical score"),
    Feature("watch.call", "Watch List page", "The call", "The Buy / Accumulate / Hold / Avoid column."),
    Feature("watch.add", "Watch List page", "Add a stock", "The search box that adds a stock to a list."),
    Feature("watch.manage", "Watch List page", "Manage watchlists", "Create, rename and delete lists."),
    Feature("watch.refresh", "Watch List page", "Refresh now button"),
]
BY_ID = {f.id: f for f in REGISTRY}

# Off for Standard users until an admin switches them on: per-stock verdicts, entry/target/exit levels and the Trade Planner, curated per-stock
# lists, AI commentary and the live-price components (public education should not read as a recommendation or a research report).
DEFAULT_HIDDEN = {
    "standard": [
        "research.call", "watch.call", "planner.call",
        "tab.planner", "tab.journal", "planner.levels", "planner.plan", "planner.entry", "planner.charts", "planner.signals", "planner.orderflow", "planner.fundamentals", "planner.sip", "planner.ai",
        "research.levels", "research.plan", "research.report", "research.fairvalue",
        "market.golden_cross", "market.momentum", "market.reclaim", "market.reversal", "market.volume", "market.structure", "market.trader", "market.trader_warn", "market.smc", "market.garp", "market.checklist",
        "research.tab.ai", "research.ai_research",
        "market.indices", "market.movers", "market.sectors", "market.breadth", "watch.price", "research.chart",
    ],
}


def _key(role):
    return f"{KEY}:{role}"


def hidden(cache, role):
    """Set of feature ids switched off for this role.  Admin (or an unknown role) hides nothing."""
    if role not in ROLES:
        return frozenset()
    ids = cache.get(_key(role))
    if ids is None:
        legacy = cache.get(KEY)
        ids = legacy if legacy is not None else DEFAULT_HIDDEN.get(role, [])
    return frozenset(i for i in ids if i in BY_ID)


def set_visible(cache, fid, role, visible):
    if fid not in BY_ID or role not in ROLES:
        return
    h = set(hidden(cache, role))
    h.discard(fid) if visible else h.add(fid)
    cache.set(_key(role), sorted(h), FOREVER)


def show_all(cache, role=None):
    for r in ([role] if role else ROLES):
        cache.set(_key(r), [], FOREVER)
    cache.set(KEY, [], FOREVER)


def restore_defaults(cache):
    """Back to the shipped settings: Premium sees everything, Standard has DEFAULT_HIDDEN switched off."""
    for r in ROLES:
        cache.set(_key(r), sorted(DEFAULT_HIDDEN.get(r, [])), FOREVER)


def visible(fid, hidden_ids):
    """True if the component is shown to a viewer whose role hides `hidden_ids`.  Unknown ids are visible."""
    return fid not in BY_ID or fid not in hidden_ids


def report_allowed(vis):
    """The PDF holds the call, levels and plan, so every one of them must be visible."""
    return vis("research.report") and vis("research.call") and vis("research.levels") and vis("research.plan")
