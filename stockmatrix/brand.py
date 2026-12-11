"""One place for the product name and address."""
NAME = "StockMatrix"
DOMAIN = "stockmatrix.in"
URL = "https://stockmatrix.in"
TAGLINE = "Clear stock research for Indian investors"
SUPPORT_EMAIL = "support@stockmatrix.in"

# Section names in the top bar: change them here and everywhere follows.
NAV_RESEARCH, NAV_MARKET, NAV_WATCH, NAV_PLANNER, NAV_ADMIN, NAV_SECTORS = "Stock Research", "Market", "Watch List", "Trade Planner", "Admin", "Sectors"
NAV_JOURNAL = "Trade Journal"
HEADLINE = "Every great stock pick starts with the business."
SUBLINE = "Cut through market noise with one clear read on quality, valuation, and long-term trend."


# ---- never reveal where the data comes from (user-facing text only)
import re as _re

_VENDORS = _re.compile(r"(upstox|yahoo(?:\s+finance)?|screener(?:\.in)?)", _re.I)
_HIDDEN_KEYS = {"data_source", "data_note", "price_source", "source_attrs", "source"}


def scrub(text):
    """Replace any data-vendor name in a user-facing string with a neutral phrase."""
    return _VENDORS.sub("our data provider", text) if isinstance(text, str) else text


def public(obj):
    """Copy of a result with vendor names scrubbed from every string and source-describing keys removed."""
    if isinstance(obj, dict):
        return {k: public(v) for k, v in obj.items() if k not in _HIDDEN_KEYS}
    if isinstance(obj, (list, tuple)):
        return type(obj)(public(v) for v in obj)
    return scrub(obj)


# Regulatory-style disclaimer, shown on every page, the landing page, the consent screen and the PDF report
DISCLAIMER_RISK = "Investments in the securities market are subject to market risks. Read all related documents carefully before investing."
DISCLAIMER_EDU = ("Content on this site is for educational and informational purposes only and is not investment advice, a recommendation or a solicitation "
                  "to buy or sell any security. Past performance does not guarantee future results. Scores are rule-based and use public data that may be "
                  "delayed or incomplete.")
DISCLAIMER_REG = (f"{NAME} is not registered with SEBI as an Investment Adviser or Research Analyst. Please consult a SEBI-registered investment adviser "
                  "before making any investment decision.")
DISCLAIMER = f"{DISCLAIMER_RISK} {DISCLAIMER_EDU} {DISCLAIMER_REG}"
