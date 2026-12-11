"""Public landing page shown to visitors who are not signed in, with sign-up and log-in.

Describes what the product does today in neutral terms (checks and scores, not recommendations).  Sample figures are labelled as samples.
"""
from . import auth, brand, ui

def _ic(path):
    return (f'<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{path}</svg>')


ICONS = {
    "research": _ic('<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>'),
    "market": _ic('<path d="M3 17l6-6 4 4 8-9"/><path d="M15 6h6v6"/>'),
    "screens": _ic('<path d="M4 6h16M7 12h10M10 18h4"/>'),
    "sectors": _ic('<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>'),
    "watch": _ic('<path d="M12 3l2.8 5.8 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.3l1.1-6.2L3 9.7l6.2-.9z"/>'),
    "planner": _ic('<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>'),
}

FEATURES = [
    ("research", "Stock Research", "Search any NSE-listed company by name or symbol. One page covers business quality and value, the price trend, who owns the company and the latest quarterly results."),
    ("market", "Today's market", "Index levels, top gainers and losers, sector performance and market breadth, with direction shown by arrows as well as colour."),
    ("screens", "Screens", "Five rule-based lists rebuilt after every close: golden crossover, momentum breakout, 200-day reclaim, early reversal, and quality at a reasonable price. Filter by size group and sector."),
    ("sectors", "Sectors", "Start from a sector, open its industries, and compare the companies inside it on the same checks."),
    ("watch", "Watch List", "Keep several named watchlists. Prices and scores refresh after the market closes, so each morning starts current."),
    ("planner", "Trade Planner", "For shorter horizons, from minutes to years, pick a risk profile and see the rule-based set-up, levels and position sizing the rules produce."),
]
REPORT = [
    ("Overview", "The company, its price, its 52-week range and the headline scores in one glance."),
    ("Fundamental", "22 checks on valuation, profitability, growth, cash flow and balance sheet, each compared with the company's own sector."),
    ("Technical", "Moving averages, momentum and volume, with the price shown against its 50-day and 200-day averages."),
    ("Shareholding", "How promoter, institutional and public holdings have moved over recent quarters."),
    ("Quarterly results", "Sales, profit and margins quarter by quarter, so a trend is easy to see."),
]
STEPS = [("Search", "Type a company name or NSE symbol."), ("Read the checks", "See the scores first, then each rule behind them."),
         ("Keep track", "Add the company to a watchlist and come back after the close.")]
PRINCIPLES = [
    ("The same rules for every stock", "Every company is tested against the same published rules, so two stocks can be compared fairly."),
    ("Always shows its reasons", "A score is never a black box. Each one opens into the individual checks, with the number and the line it was tested against."),
    ("Measured against the sector", "A bank and a steel maker are not judged on the same ratios. Valuation and quality are compared with the company's own sector."),
    ("No tips", "StockMatrix does not issue tips or recommendations to buy or sell. It shows what the rules find, and you decide."),
    ("Your holdings stay yours", "The average price you may type in is never stored or shared. You can erase your account data at any time."),
]
FAQ = [
    ("Is StockMatrix free?", "You can create a free account and start researching straight away. Daily analysis limits apply to keep the service running for everyone."),
    ("Is this investment advice?", "No. StockMatrix is an educational research tool. Scores come from fixed rules applied to public data and are not a recommendation to buy, hold or sell. "
                                   "StockMatrix is not registered with SEBI as an Investment Adviser or Research Analyst."),
    ("Which stocks are covered?", "NSE-listed Indian companies. Data for a very new or thinly traded company may be incomplete, and the page says so when it is."),
    ("How fresh is the data?", "Prices are delayed and refreshed through the day while the market is open. Screens and watchlist scores are rebuilt after the close. Every page shows when it was last updated."),
    ("Do you store my portfolio?", "No. The optional average buy price is used for that one analysis and is not stored."),
]


def _sample():
    rows = [("Return on equity", "00.0%", "At least 15%", True), ("Debt to equity", "0.00", "At most 1.0", True), ("Profit growth, 3 years", "00.0%", "Positive each year", False),
            ("P/E against sector", "00.0 vs 00.0", "At or below sector", False)]
    body = "".join(f'<div class="lp-row"><span>{ui._e(n)}</span><span class="lp-v">{ui._e(v)}</span><span class="sm-sub" style="margin:0">{ui._e(r)}</span>'
                   f'<span class="lp-res" style="color:{ui.GOOD if ok else ui.MUTED}">{"✓ Met" if ok else "– Not met"}</span></div>' for n, v, r, ok in rows)
    return ('<div class="sm-card"><div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between"><div><div class="sm-h2" style="margin:0">Sample Industries Ltd</div>'
            '<div class="sm-sub" style="margin:0">NSE: SAMPLE · Sample sector</div></div><div style="display:flex;gap:8px;flex-wrap:wrap">'
            + ui.score_badge("Technical · price trend", 78) + ui.score_badge("Fundamental · business & value", 72)
            + f'</div></div><div style="margin-top:12px">{body}</div><div class="sm-sub" style="margin-top:8px">Sample figures for illustration only.</div></div>')


def _auth_card(st, opts, can_login):
    mode = st.session_state.setdefault("lp_mode", "Sign up")
    with st.container(border=True):
        st.segmented_control("Account", ["Sign up", "Log in"], key="lp_mode", label_visibility="collapsed")
        mode = st.session_state.get("lp_mode") or "Sign up"
        st.markdown(f'<div class="sm-h2" style="font-size:1.25rem">{"Create your free account" if mode == "Sign up" else "Welcome back"}</div>',
                    unsafe_allow_html=True)
        st.caption("Your own account keeps your watchlists and settings private to you." if mode == "Sign up" else "Log in to see your watchlists.")
        if not can_login:
            st.warning("Sign-in is not configured on this server yet.")
        for key, label in opts["signup" if mode == "Sign up" else "login"]:
            if st.button(("Sign up with " if mode == "Sign up" else "Continue with ") + label, key=f"lp_{mode}_{key}", width="stretch",
                         type="primary" if key == opts["login"][0][0] else "secondary"):
                st.login(key)
        st.caption("We never see your password. By continuing you agree to the "
                   f"[Terms]({brand.URL}/terms) and [Privacy policy]({brand.URL}/privacy).")


def render(st, market=None):
    """market: the dict from service.market_today() or None.  The caller stops the script afterwards."""
    opts = auth.login_options(auth.provider_names(st))
    can = bool(opts["login"])
    with st.container(key="lpbar"):
        c = st.columns([1.5, 3.2, 0.9, 1.2], vertical_alignment="center")
        c[0].markdown(ui.brand_header(brand.NAME, 28), unsafe_allow_html=True)
        c[1].markdown('<div class="lp-links"><a href="#features">Features</a><a href="#how">How it works</a><a href="#market">Today\'s market</a></div>',
                      unsafe_allow_html=True)
        if c[2].button("Log in", key="lp_top_login", width="stretch") and can:
            st.session_state["lp_mode"] = "Log in"
            if len(opts["login"]) == 1:
                st.login(opts["login"][0][0])
            st.rerun()
        if c[3].button("Sign up free", key="lp_top_signup", type="primary", width="stretch") and can:
            st.session_state["lp_mode"] = "Sign up"
            if len(opts["signup"]) == 1:
                st.login(opts["signup"][0][0])
            st.rerun()

    left, right = st.columns([1.25, 1], gap="large")
    with left:
        st.markdown('<span class="lp-badge">Free to start · No card needed</span>'
                    '<div class="lp-h1">Understand a business <span class="lp-acc">before you own it.</span></div>'
                    '<div class="lp-sub">StockMatrix reads a company\'s numbers, its valuation and its price trend, and lays them out in plain English. '
                    'Built for people who research Indian stocks and think in years, not days.</div>'
                    '<ul class="lp-ticks"><li>NSE-listed Indian stocks</li><li>Plain English, with the reason behind every score</li>'
                    '<li>Private watchlists that refresh after the close</li></ul>', unsafe_allow_html=True)
    with right:
        _auth_card(st, opts, can)

    stats = [("22", "fundamental checks per company"), ("5", "rule-based screens"), ("6", "views, from market to single stock"), ("Daily", "refresh after the close")]
    st.markdown('<div class="lp-stats">' + "".join(f'<div><b>{ui._e(a)}</b><span>{ui._e(b)}</span></div>' for a, b in stats) + "</div>", unsafe_allow_html=True)

    st.markdown('<div id="features"></div><div class="lp-sec">Everything in one place</div>'
                '<div class="lp-sec2">Six views that work together, from the whole market down to a single company.</div>'
                '<div class="lp-grid">' + "".join(f'<div class="lp-feat"><div class="lp-ico">{ICONS[i]}</div><b>{ui._e(t)}</b><span>{ui._e(d)}</span></div>'
                                                  for i, t, d in FEATURES) + "</div>", unsafe_allow_html=True)

    st.markdown('<div class="lp-sec">What a company report looks like</div><div class="lp-sec2">Five tabs, each one answering a different question.</div>',
                unsafe_allow_html=True)
    l2, r2 = st.columns([1, 1.15], gap="large")
    with l2:
        st.markdown('<div class="lp-tabs">' + "".join(f'<div class="lp-tab"><b>{ui._e(t)}</b><span>{ui._e(d)}</span></div>' for t, d in REPORT) + "</div>", unsafe_allow_html=True)
    with r2:
        st.markdown(_sample(), unsafe_allow_html=True)

    if market and (market.get("gainers") or market.get("indices")):
        st.markdown('<div id="market"></div><div class="lp-sec">Today\'s market</div>'
                    f'<div class="lp-sec2">Updated {ui._e(market["as_of"])}</div>', unsafe_allow_html=True)
        st.markdown(ui.index_tiles(market["indices"]), unsafe_allow_html=True)
        a, b, c3 = st.columns(3)
        for col, title, items in ((a, "Top gainers", market["gainers"][:5]), (b, "Top losers", market["losers"][:5])):
            col.markdown('<div class="sm-card"><div class="sm-h2">' + title + "</div>" + "".join(
                f'<div class="mk-row"><span><b>{ui._e(r["symbol"])}</b></span><span>{ui.pct_html(r["pct"])}</span></div>' for r in items) + "</div>",
                unsafe_allow_html=True)
        c3.markdown(ui.breadth_card(market["breadth"]), unsafe_allow_html=True)

    st.markdown('<div id="how"></div><div class="lp-sec">How it works</div><div class="lp-sec2"></div>', unsafe_allow_html=True)
    for col, (i, (t, d)) in zip(st.columns(3), enumerate(STEPS, 1)):
        col.markdown(f'<div class="lp-step"><div class="lp-n">{i}</div><div><b>{ui._e(t)}</b><div class="sm-sub" style="margin:0">{ui._e(d)}</div></div></div>',
                     unsafe_allow_html=True)

    st.markdown('<div class="lp-sec">Why the numbers can be trusted</div><div class="lp-sec2">The principles every page is built on.</div>'
                '<div class="lp-grid">' + "".join(f'<div class="lp-feat"><b>{ui._e(t)}</b><span>{ui._e(d)}</span></div>' for t, d in PRINCIPLES) + "</div>",
                unsafe_allow_html=True)

    st.markdown('<div class="lp-sec">Questions people ask</div><div class="lp-sec2"></div>', unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 3, 1])
    with mid:
        for q, a_ in FAQ:
            with st.expander(q):
                st.markdown(a_)

    st.markdown('<div class="lp-cta"><div class="lp-sec" style="margin:0">Start with a company you already follow.</div>'
                '<div class="lp-sec2" style="margin:6px 0 0 0">Create a free account and run your first analysis in under a minute.</div></div>', unsafe_allow_html=True)
    _, cta, _ = st.columns([1.4, 1, 1.4])
    if cta.button("Sign up free", key="lp_bottom_signup", type="primary", width="stretch") and can:
        st.session_state["lp_mode"] = "Sign up"
        if len(opts["signup"]) == 1:
            st.login(opts["signup"][0][0])
        st.rerun()

    st.markdown(f'<div class="lp-foot"><b>Disclaimer:</b> {ui._e(brand.DISCLAIMER)}<br>'
                f'<a href="{brand.URL}/terms">Terms</a> · <a href="{brand.URL}/privacy">Privacy</a> · {brand.SUPPORT_EMAIL}</div>',
                unsafe_allow_html=True)
