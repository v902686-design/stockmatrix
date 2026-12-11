"""Comprehensive stock report as a PDF (reportlab).  build_pdf(res, series, generated_at) -> bytes.

Everything comes from the analysis result already on screen, so the report can never disagree with the verdict.
No data source is named.  Text is made safe for the built-in PDF fonts (Latin-1), and every value is escaped.
"""
import io
import re
from datetime import datetime
from xml.sax.saxutils import escape

from stockmatrix import brand

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (HRFlowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

from . import level_plan

GOOD, WARN, BAD, MUTED = colors.HexColor("#0a8f5a"), colors.HexColor("#c77700"), colors.HexColor("#d0342c"), colors.HexColor("#6b7280")
def _mark(n):
    """The Matrix Steps logo mark as a small vector drawing."""
    from reportlab.graphics.shapes import Drawing, Rect
    d, k = Drawing(n, n), n / 48
    d.add(Rect(0, 0, n, n, rx=12 * k, ry=12 * k, fillColor=colors.HexColor("#2DD4BF"), strokeColor=None))
    for x, y, c in ((9, 30, "#04201C"), (20, 30, "#04201C"), (20, 19, "#04201C"), (31, 30, "#0F766E"), (31, 19, "#0F766E"), (31, 8, "#0F766E")):
        d.add(Rect(x * k, (48 - y - 8) * k, 8 * k, 8 * k, rx=2 * k, ry=2 * k, fillColor=colors.HexColor(c), strokeColor=None))
    return d


INK, LINE, SOFT, BRAND = colors.HexColor("#111827"), colors.HexColor("#e5e7eb"), colors.HexColor("#f3f4f6"), colors.HexColor("#0f9d8a")
STATUS = {"PASS": ("MEETS", GOOD), "PART": ("PARTLY", WARN), "FAIL": ("MISSES", BAD), "N/A": ("NO DATA", MUTED)}

S = {
    "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=INK),
    "sub": ParagraphStyle("s", fontName="Helvetica", fontSize=9, leading=12, textColor=MUTED),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12.5, leading=16, textColor=INK, spaceBefore=12, spaceAfter=5),
    "h3": ParagraphStyle("h3", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK, spaceBefore=6, spaceAfter=3),
    "body": ParagraphStyle("b", fontName="Helvetica", fontSize=9.2, leading=13, textColor=INK),
    "small": ParagraphStyle("sm", fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED),
    "cell": ParagraphStyle("c", fontName="Helvetica", fontSize=8.8, leading=11.5, textColor=INK),
    "lead": ParagraphStyle("ld", fontName="Helvetica", fontSize=8, leading=26, textColor=INK),
    "cellb": ParagraphStyle("cb", fontName="Helvetica-Bold", fontSize=8.8, leading=11.5, textColor=INK),
}


def clean(x):
    """Escaped text the standard PDF fonts can draw."""
    t = str(x if x is not None else "")
    t = t.replace("₹", "Rs ").replace("→", "->").replace("↑", "up ").replace("↓", "down ").replace("–", "-").replace("—", "-")
    t = t.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"').replace("…", "...").replace("·", "-")
    return escape(t.encode("cp1252", "replace").decode("cp1252"))


def P(x, style="body"):
    return Paragraph(clean(x), S[style])


def money(x):
    return "n/a" if x is None else f"Rs {x:,.2f}"


def band(pct):
    if pct is None:
        return MUTED, "N/A"
    return (GOOD, "STRONG") if pct >= 66 else (WARN, "MIXED") if pct >= 40 else (BAD, "WEAK")


def _hex(c):
    return "#" + c.hexval()[2:]


def _status_para(status):
    word, col = STATUS.get(status, STATUS["N/A"])
    return Paragraph(f'<font color="{_hex(col)}"><b>{word}</b></font>', S["cell"])


def _table(rows, widths, head=None, zebra=True):
    data = ([head] if head else []) + rows
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
          ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
    if head:
        st += [("BACKGROUND", (0, 0), (-1, 0), SOFT)]
    t.setStyle(TableStyle(st))
    return t


def _sma(vals, n):
    out = []
    for i in range(len(vals)):
        out.append(None if i + 1 < n else sum(vals[i + 1 - n:i + 1]) / n)
    return out


def price_drawing(series, width, height=190):
    """Close with 50- and 200-day averages over the last year.  series = [(date, close), ...] oldest first."""
    if not series or len(series) < 30:
        return None
    closes = [float(c) for _, c in series]
    s50, s200 = _sma(closes, 50), _sma(closes, 200)
    n = min(252, len(closes))
    xs = range(len(closes) - n, len(closes))
    pts = lambda vals: [(i - (len(closes) - n), vals[i]) for i in xs if vals[i] is not None]
    lines = [pts(closes), pts(s50), pts(s200)]
    lines = [ln for ln in lines if len(ln) > 1]
    d = Drawing(width, height)
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 44, 22, width - 56, height - 34
    lp.data = lines
    for i, col in enumerate((INK, BRAND, WARN)[:len(lines)]):
        lp.lines[i].strokeColor, lp.lines[i].strokeWidth = col, 1.3 if i == 0 else 1
        lp.lines[i].symbol = None
    allv = [v for ln in lines for _, v in ln]
    lo, hi = min(allv), max(allv)
    pad = (hi - lo) * 0.06 or 1
    lp.yValueAxis.valueMin, lp.yValueAxis.valueMax = lo - pad, hi + pad
    lp.yValueAxis.labelTextFormat = "%.0f"
    lp.yValueAxis.labels.fontSize = 7
    lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = 0, n - 1
    lp.xValueAxis.visibleLabels = 0 if False else 1
    lp.xValueAxis.labelTextFormat = lambda v: ""
    lp.xValueAxis.visibleTicks = 0
    for ax in (lp.xValueAxis, lp.yValueAxis):
        ax.strokeColor, ax.strokeWidth = LINE, 0.5
    lp.yValueAxis.gridStrokeColor = LINE
    lp.yValueAxis.visibleGrid = 1
    d.add(lp)
    first, last = str(series[len(closes) - n][0])[:10], str(series[-1][0])[:10]
    d.add(String(44, 8, first, fontSize=7, fillColor=MUTED))
    d.add(String(width - 12, 8, last, fontSize=7, fillColor=MUTED, textAnchor="end"))
    for x, (lab, col) in zip((width - 250, width - 170, width - 90), (("Price", INK), ("50-day average", BRAND), ("200-day average", WARN))):
        d.add(Line(x, height - 8, x + 14, height - 8, strokeColor=col, strokeWidth=2))
        d.add(String(x + 18, height - 11, lab, fontSize=7.5, fillColor=MUTED))
    return d


def _score_box(label, pct, extra, w):
    col, word = band(pct)
    t = Table([[Paragraph(f'<font size="8" color="{_hex(MUTED)}">{clean(label.upper())}</font>', S["cell"])],
               [Paragraph(f'<font size="20" color="{_hex(col)}"><b>{"n/a" if pct is None else f"{pct:.0f}%"}</b></font>', S["lead"])],
               [Paragraph(f'<font color="{_hex(col)}"><b>{word}</b></font> <font color="{_hex(MUTED)}" size="8">{clean(extra)}</font>', S["cell"])]],
              colWidths=[w])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t


def _checks_table(checks, w):
    rows = [[P(c.get("name"), "cell"), P(c.get("value"), "cell"), _status_para(c.get("status"))] for c in checks]
    return _table(rows, [w * 0.46, w * 0.38, w * 0.16])


def _md_to_paras(text):
    out = []
    for ln in str(text).splitlines():
        ln = ln.strip()
        if not ln:
            continue
        ln = re.sub(r"[*_`#]+", "", ln)
        bullet = ln[:2] in ("- ", "* ") or re.match(r"^\d+[.)] ", ln)
        out.append(P(("- " + ln.lstrip("-* ") if ln[:2] in ("- ", "* ") else ln), "body"))
        out.append(Spacer(1, 2))
    return out


def build_pdf(res, series=None, generated_at=None):
    tech, fund, con, meta = res["technical"], res["fundamental"], res["conclusion"], res.get("meta", {})
    ok = bool(fund.get("available"))
    name, sym = res.get("name") or res["symbol"], res["symbol"]
    price = tech.get("price")
    now = generated_at or datetime.now()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                            title=f"{name} - StockMatrix report", author="StockMatrix")
    W = A4[0] - 32 * mm
    el = []

    # ---- header
    head = Table([[Table([[_mark(20), Paragraph(f'<font color="{_hex(BRAND)}"><b>StockMatrix</b></font> <font color="{_hex(MUTED)}" size="9">Stock Research Report</font>', S["body"])]],
                         colWidths=[26, W * 0.6 - 26], style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]),
                   Paragraph(f'<para align="right"><font size="8" color="{_hex(MUTED)}">Generated {now:%d %b %Y, %H:%M} IST</font></para>', S["body"])]],
                 colWidths=[W * 0.6, W * 0.4])
    head.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 1.2, BRAND), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    el += [head, Spacer(1, 8), P(name, "title"),
           P(f"{sym} - {tech.get('exchange', 'NSE')}" + (f" - {fund['industry']}" if ok and fund.get("industry") else "") +
             f" - Price {money(price)} as of {tech.get('as_of', 'n/a')}", "sub"), Spacer(1, 8)]

    # ---- verdict
    vcol = {"avoid": BAD, "buy": GOOD, "wait": WARN}[level_plan.stance(con["action"])]
    box = Table([[P("VERDICT FOR A LONG-TERM INVESTOR (3+ YEARS)", "small")],
                [Paragraph(f'<font size="17" color="{_hex(vcol)}"><b>{clean(con["action"])}</b></font>', S["lead"])],
                [P(con.get("detail") or "", "body")]], colWidths=[W])
    box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, vcol), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fafafa")),
                             ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    el += [box, Spacer(1, 8)]
    fpct, tpct = (fund.get("pct") if ok else None), tech.get("pct")
    sc = Table([[_score_box("Fundamental score", fpct, "business and value", W / 2 - 4), _score_box("Technical score", tpct, "price trend", W / 2 - 4)]],
               colWidths=[W / 2, W / 2])
    sc.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el += [sc]
    for w in con.get("warnings", []):
        el += [Spacer(1, 4), P("Note: " + w, "small")]

    # ---- the business in brief (full text, as on the Overview tab)
    about = (fund.get("about") or "").strip() if ok else ""
    if about:
        el += [P("The business in brief", "h2"), P(about, "body")]

    # ---- key numbers
    sc_rows = {r["metric"]: r for r in fund.get("sector_compare") or []} if ok else {}
    facts = []
    for m, sfx in (("P/E", ""), ("P/B", ""), ("ROE", "%"), ("ROCE", "%"), ("EV/EBITDA", "")):
        r = sc_rows.get(m)
        if r:
            facts.append([P(m, "cellb"), P(f"{r['company']:g}{sfx}", "cell"), P("n/a" if r.get("sector") is None else f"{r['sector']:g}{sfx}", "cell")])
    rets = tech.get("returns") or {}
    closes = [float(c) for _, c in (series or [])[-252:]]
    if closes:
        facts.append([P("52-week range (closing)", "cellb"), P(f"{min(closes):,.2f} - {max(closes):,.2f}", "cell"), P("", "cell")])
    if facts:
        el += [P("Key numbers", "h2"), _table(facts, [W * 0.4, W * 0.3, W * 0.3], [P("Measure", "cellb"), P("Company", "cellb"), P("Sector", "cellb")])]

    # ---- chart + levels
    d = price_drawing(series, W)
    if d is not None:
        el += [P("Price, 50-day and 200-day averages (last 12 months)", "h2"), d]
    if rets:
        el += [Spacer(1, 4), _table([[P(f"{lab} return", "cell"), P("n/a" if rets.get(k) is None else f"{rets[k]:+.1f}%", "cellb")]
                                     for lab, k in (("3-month", "r3"), ("6-month", "r6"), ("12-month", "r12"))], [W * 0.5, W * 0.5])]

    lv = tech.get("levels") or {}
    if lv and price:
        rows = []
        for label, key, col in (("Trim 2", "trim2", WARN), ("Trim 1", "trim1", WARN)):
            if lv.get(key):
                rows.append((label, lv[key], col))
        rows.append(("Today", price, INK))
        for i, e in enumerate(lv.get("entries") or [], 1):
            rows.append((f"Buy zone {i}", e["price"], GOOD))
        for label, key in (("Trailing stop", "trail"), ("Full exit line", "full_exit")):
            if lv.get(key):
                rows.append((label, lv[key], BAD))
        lr = [[Paragraph(f'<font color="{_hex(c)}"><b>{clean(l)}</b></font>', S["cell"]), P(money(px), "cellb"),
               P("" if l == "Today" else f"{(px / price - 1) * 100:+.1f}%", "cell")] for l, px, c in rows]
        el += [KeepTogether([P("Price levels", "h2"), P("Staged zones from the trend rules, as distance from today's price.", "small"), Spacer(1, 3),
                             _table(lr, [W * 0.4, W * 0.35, W * 0.25])])]
    plan = level_plan.investor_plan(con["action"], price, lv) if price else None
    if plan:
        pr = [[P(a, "cellb"), P(b, "cell")] for a, b, _ in plan["steps"]]
        el += [KeepTogether([P("Your plan", "h2"), P(plan["basis"] + ". " + plan["intro"], "body"), Spacer(1, 3), _table(pr, [W * 0.38, W * 0.62])])]

    # ---- fundamental
    el += [PageBreak(), P("Fundamental analysis", "h2")]
    if not ok:
        el += [P(fund.get("reason") or "Fundamental data is not available for this stock.", "body")]
    else:
        el += [P(f"Scored against: {fund.get('profile', 'n/a')} - {str(fund.get('basis', 'n/a')).title()} financials - latest quarter {fund.get('latest_quarter') or 'n/a'}", "small")]
        groups = {}
        for c in fund.get("checks", []):
            groups.setdefault(c.get("group", "Other"), []).append(c)
        order = ("Valuation", "Quality", "Growth", "Cash", "Ownership")
        for g in [x for x in order if x in groups] + [x for x in groups if x not in order]:
            cs = groups[g]
            okn, rated = sum(c.get("status") == "PASS" for c in cs), sum(c.get("status") in ("PASS", "PART", "FAIL") for c in cs)
            el += [KeepTogether([P(f"{g}  ({okn} of {rated} pass)", "h3"), _checks_table(cs, W)])]
        if fund.get("sector_compare"):
            rows = [[P(r["metric"], "cell"), P(f"{r['company']:g}", "cellb"), P("n/a" if r.get("sector") is None else f"{r['sector']:g}", "cell")] for r in fund["sector_compare"]]
            el += [KeepTogether([P("Company vs sector", "h3"), _table(rows, [W * 0.5, W * 0.25, W * 0.25], [P("Measure", "cellb"), P("Company", "cellb"), P("Sector", "cellb")])])]
        fin = fund.get("financials") or {}
        if fin.get("years"):
            rows = [[P(y, "cell"), P(f"{r:,.0f}" if r is not None else "-", "cell"), P(f"{p:,.0f}" if p is not None else "-", "cell")]
                    for y, r, p in zip(fin["years"], fin["revenue"], fin["profit"])]
            el += [KeepTogether([P("Yearly revenue and net profit (Rs crore)", "h3"), _table(rows, [W * 0.34, W * 0.33, W * 0.33], [P("Year", "cellb"), P("Revenue", "cellb"), P("Net profit", "cellb")])])]
        for n in fund.get("notes", []):
            el += [P("Note: " + n, "small")]
        hold = fund.get("holders") or {}
        if hold.get("rows") and hold.get("periods"):
            per = hold["periods"][-4:]
            rows = [[P(k, "cell")] + [P("-" if v is None else f"{v:.2f}%", "cell") for v in vals[-4:]] for k, vals in hold["rows"].items()]
            n = len(per)
            el += [KeepTogether([P("Shareholding (% of company)", "h3"),
                                 _table(rows, [W * 0.3] + [W * 0.7 / n] * n, [P("Holder", "cellb")] + [P(p, "cellb") for p in per])])]

    # ---- technical
    el += [P("Technical analysis", "h2")]
    if tech.get("advice"):
        el += [P(tech["advice"], "body")]
    pil = [p for p in tech.get("pillars", []) if p.get("max")]
    for p in pil:
        cs = [c for c in tech.get("checks", []) if c.get("pillar") == p["name"]]
        el += [KeepTogether([P(f"{p['name']}  ({p['points']:g} of {p['max']:g} points)", "h3"), _checks_table(cs, W)])]
    k = tech.get("risk") or {}
    if k.get("atr"):
        el += [P(f"Typical daily range (ATR): {money(k['atr'])}, about {k['atr'] / price * 100:.1f}% of the price."
                 + ("" if k.get("value_cr") is None else f" Average daily turnover: Rs {k['value_cr']:,.1f} Cr."), "small")]
    for f in tech.get("flags", []):
        el += [P("Warning: " + f, "small")]

    # ---- AI summary
    ai = res.get("ai") or {}
    if ai.get("text"):
        el += [P("AI summary", "h2")] + _md_to_paras(ai["text"]) + [P("Written by an AI model from the numbers above. It explains the result; it does not change it.", "small")]

    el += [Spacer(1, 14), HRFlowable(width="100%", thickness=0.5, color=LINE), Spacer(1, 4),
           P("Disclaimer: " + brand.DISCLAIMER, "small")]

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 10 * mm, f"StockMatrix  |  {sym}  |  stockmatrix.in")
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(el, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
