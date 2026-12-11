"""Small presentation helpers for the Analyze page: CSS, verdict card, KPI tiles, 52-week range bar, check cards.
Everything returns an HTML string (all dynamic text is escaped) so it is easy to unit test; app.py renders it with st.markdown(..., unsafe_allow_html=True)."""
from html import escape as _e

GOOD, WARN, BAD, MUTED, ACCENT = "var(--sm-good)", "var(--sm-warn)", "var(--sm-bad)", "var(--sm-mu)", "var(--sm-ac)"

# All colours are CSS variables resolved with light-dark(), so the same markup follows the app theme (system / light / dark).
CSS = """
<style>
.stApp{font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1,"cv05" 1,"cv08" 1;--sm-bg:light-dark(#F6F8FC,#0B1220);--sm-card:light-dark(#FFFFFF,#121A2B);--sm-raised:light-dark(#FFFFFF,#0F1727);
--sm-bd:light-dark(#D7DFEC,#223049);--sm-tx:light-dark(#0F172A,#E6EDF7);--sm-mu:light-dark(#4B5A75,#9AA8C2);
--sm-ac:light-dark(#0F766E,#2DD4BF);--sm-on-ac:light-dark(#FFFFFF,#04201C);--sm-good:light-dark(#047857,#34D399);
--sm-warn:light-dark(#B45309,#F5B544);--sm-bad:light-dark(#B91C1C,#F87171);--sm-row:light-dark(#E6ECF5,#1B263B);--sm-ac2:light-dark(#4338CA,#8AA4FF);--sm-onac:light-dark(#FFFFFF,#04201C)}
.sm-card{background:var(--sm-card);border:1px solid var(--sm-bd);border-radius:14px;padding:16px 18px;margin:0 0 12px 0;color:var(--sm-tx)}
.sm-hero{display:flex;flex-wrap:wrap;gap:16px;align-items:center;justify-content:space-between}
.sm-name{font-size:1.25rem;font-weight:650;line-height:1.2}
.sm-sub{color:var(--sm-mu);font-size:.85rem;margin-top:2px}
.sm-price{font-size:1.9rem;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
.sm-verdict{display:inline-block;padding:6px 14px;border-radius:999px;font-weight:700;font-size:.95rem;letter-spacing:.02em}
.sm-facts{display:flex;flex-wrap:wrap;gap:12px 28px;border-top:1px solid var(--sm-bd);margin-top:14px;padding-top:12px}
.sm-fact{flex:1;min-width:110px}
.sm-fact .fl{font-size:.7rem;letter-spacing:.04em;text-transform:uppercase;color:var(--sm-mu)}
.sm-fact .fv{font-size:1.15rem;font-weight:700;color:var(--sm-tx)}
.sm-fact .fs{font-size:.75rem;color:var(--sm-mu)}
.sm-plan{}
.sm-plan .pb{font-size:.78rem;color:var(--sm-mu);margin:2px 0 6px}
.sm-plan .pi{font-size:.92rem;margin:6px 0 4px}
.sm-step{display:flex;gap:12px;padding:10px 0;border-top:1px solid var(--sm-bd)}
.sm-step .sb{width:4px;border-radius:2px;flex:none;background:var(--c)}
.sm-step .st{font-weight:700;font-size:.9rem}
.sm-step .sx{font-size:.86rem;color:var(--sm-mu);margin-top:2px;line-height:1.45}
.sm-plan .pd{font-size:.76rem;color:var(--sm-mu);margin-top:8px}
.sm-sp{display:flex;gap:12px;align-items:center}
.sm-sp .sw{font-size:1.15rem;font-weight:800;letter-spacing:.03em}
.sm-pb{margin-top:10px}
.sm-pb .pl{display:flex;justify-content:space-between;font-size:.82rem}
.sm-pb .pl span:last-child{color:var(--sm-mu)}
.sm-pb .pt{height:7px;border-radius:4px;background:var(--sm-row);margin-top:3px;overflow:hidden}
.sm-pb .pt div{height:7px;border-radius:4px}
.sm-mc{display:inline-flex;gap:6px;align-items:center;border:1px solid var(--sm-bd);border-radius:999px;padding:3px 11px 3px 4px;font-size:.8rem;margin:3px 6px 3px 0}
.sm-more summary{cursor:pointer;color:var(--sm-ac);font-weight:600;font-size:.85rem;margin-top:4px}
.sm-thead{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.sm-ret{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:12px 0}
.sm-rt{overflow-x:auto;border:1px solid var(--sm-bd);border-radius:12px;background:var(--sm-raised)}
.sm-rt table{border-collapse:collapse;width:100%;font-size:.86rem}
.sm-rt th,.sm-rt td{padding:9px 14px;text-align:right;border-top:1px solid var(--sm-row);white-space:nowrap}
.sm-rt thead th{color:var(--sm-mu);font-size:.72rem;letter-spacing:.05em;border-top:none;background:var(--sm-bg)}
.sm-rt th.rl{text-align:left;font-weight:600;position:sticky;left:0;background:inherit;min-width:170px}
.sm-rt tbody th.rl{background:var(--sm-raised)}
.sm-badges{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}
.sm-badge{display:inline-flex;align-items:center;gap:9px;border:1px solid var(--bc);border-radius:999px;padding:4px 14px 4px 5px;background:color-mix(in srgb,var(--bc) 10%,transparent)}
.sm-badge .bt{display:flex;flex-direction:column;line-height:1.15}
.sm-badge .bk{font-size:.7rem;color:var(--sm-mu)}
.sm-badge .bw{font-size:.82rem;font-weight:700;letter-spacing:.04em;color:var(--bc)}
.sm-ring{display:inline-flex;flex-direction:column;align-items:center;gap:2px}
.sm-ring .rw{font-size:.68rem;font-weight:700;letter-spacing:.04em}
.sm-legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:.78rem;color:var(--sm-mu);margin-top:8px}
.sm-legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}
.sm-tag{display:inline-flex;align-items:center;gap:5px;background:var(--sm-bg);border:1px solid var(--sm-bd);border-radius:6px;padding:3px 10px;font-size:.8rem;color:var(--sm-tx)}
.sm-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.sm-chip{background:var(--sm-bg);border:1px solid var(--sm-bd);border-radius:999px;padding:3px 11px;font-size:.8rem;color:var(--sm-tx)}
.sm-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:0 0 12px 0}
.sm-tile{background:var(--sm-card);border:1px solid var(--sm-bd);border-radius:12px;padding:10px 14px;color:var(--sm-tx)}
.sm-tl{color:var(--sm-mu);font-size:.75rem;text-transform:uppercase;letter-spacing:.05em}
.sm-tv{font-size:1.25rem;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.sm-ts{color:var(--sm-mu);font-size:.78rem}
.sm-bar{position:relative;height:8px;border-radius:6px;background:linear-gradient(90deg,#F87171,#F5B544,#34D399);margin:22px 4px 6px 4px}
.sm-dot{position:absolute;top:-5px;width:4px;height:18px;border-radius:3px;background:var(--sm-tx);box-shadow:0 0 0 2px var(--sm-card)}
.sm-rl{display:flex;justify-content:space-between;color:var(--sm-mu);font-size:.8rem}
.sm-grp{font-weight:650;margin-bottom:6px}
.sm-row{display:flex;justify-content:space-between;gap:12px;padding:5px 0;border-top:1px solid var(--sm-row);font-size:.88rem}
.sm-row:first-of-type{border-top:none}
.sm-rv{color:var(--sm-mu);text-align:right}
.sm-ic{display:inline-grid;place-items:center;flex:none;border-radius:50%;background:var(--c);color:var(--sm-onac);font-weight:800;line-height:1}
.sm-ck{display:flex;gap:10px;align-items:center}
.sm-gh{display:flex;justify-content:space-between;align-items:baseline}
.sm-gh small{color:var(--sm-mu);font-size:.76rem}
.sm-pill{display:inline-block;min-width:44px;text-align:center;border-radius:6px;padding:0 6px;font-size:.72rem;font-weight:700;margin-right:8px}
.sm-sig{display:flex;align-items:center;gap:12px;margin-bottom:6px}
.sm-sig .st{font-weight:700;font-size:1rem}.sm-sig small{display:block;color:var(--sm-mu);font-weight:400;font-size:.76rem}
.sm-sr{display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-top:1px solid var(--sm-bd)}
.sm-sr .sn{font-weight:600;font-size:.9rem}.sm-sr .sd{color:var(--sm-mu);font-size:.8rem;margin-top:1px}
.sm-sr .sm-ic{flex:none;margin-top:1px}
.sm-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-bottom:12px}
.sm-tile{background:var(--sm-card);border:1px solid var(--sm-bd);border-radius:14px;padding:14px 16px}
.sm-tile .tl{font-size:.7rem;letter-spacing:.04em;text-transform:uppercase;color:var(--sm-mu)}
.sm-tile .tv{font-size:1.5rem;font-weight:700;font-variant-numeric:tabular-nums;margin:2px 0}
.sm-tile .th{font-size:.76rem;color:var(--sm-mu)}
.sm-tile.big{display:flex;align-items:center;gap:14px}
.sm-ph{display:flex;flex-wrap:wrap;gap:10px 24px;align-items:center;justify-content:space-between}
.sm-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.sm-brand svg{flex-shrink:0}
.sm-word{letter-spacing:-.02em;white-space:nowrap;line-height:1}
.sm-w1{font-weight:500}
.sm-w2{font-weight:700;color:var(--sm-ac)}
.sm-brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:1.25rem;color:var(--sm-tx)}
.sm-auth{max-width:460px;margin:6vh auto 0 auto}
.sm-list{margin:8px 0 0 0;padding-left:18px;color:var(--sm-tx);font-size:.9rem}
.sm-list li{margin:4px 0}
.sm-seg{display:flex;gap:4px;background:var(--sm-bg);border:1px solid var(--sm-bd);border-radius:10px;padding:3px}
.sm-seg a{flex:1;text-align:center;padding:7px 4px;border-radius:8px;color:var(--sm-mu)!important;font-size:.85rem;text-decoration:none!important}
.sm-seg a.on{background:var(--sm-ac);color:var(--sm-on-ac)!important;font-weight:700}
.sm-callpill{display:inline-block;white-space:nowrap;padding:2px 12px;border-radius:999px;font-weight:700;font-size:.78rem}

/* ---- app shell: no sidebar, top bar like the design ---- */
[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="collapsedControl"]{display:none!important}
[data-testid="stHeader"]{background:transparent;height:0}
[data-testid="stMain"]{overflow-x:hidden!important}
.block-container{padding-top:0!important;max-width:1240px}
.st-key-topbar{background:var(--sm-raised);border-bottom:1px solid var(--sm-bd);width:100vw!important;max-width:100vw!important;position:relative;left:50%;margin:0 0 18px -50vw;padding:10px max(1rem,calc(50vw - 540px));box-sizing:border-box}
.st-key-topbar{padding-bottom:0!important}
.st-key-topbar [data-testid="stHorizontalBlock"]{align-items:center}
.st-key-nav{margin-top:6px}
.st-key-mk_view{border-bottom:1px solid var(--sm-bd);margin-bottom:10px}
.st-key-nav [data-testid="stButtonGroup"],.st-key-mk_view [data-testid="stButtonGroup"]{display:flex;flex-wrap:wrap;gap:0!important;width:100%}
.st-key-nav button,.st-key-mk_view button{background:transparent!important;border:none!important;border-bottom:3px solid transparent!important;border-radius:0!important;box-shadow:none!important;
 padding:.55rem 1.15rem!important;color:var(--sm-mu)!important;font-weight:600!important;font-size:.95rem!important;white-space:nowrap}
.st-key-nav button:hover,.st-key-mk_view button:hover{color:var(--sm-tx)!important;background:var(--sm-bg)!important}
.st-key-nav button[aria-checked="true"],.st-key-mk_view button[aria-checked="true"]{color:var(--sm-ac)!important;border-bottom-color:var(--sm-ac)!important}
.sm-usage{display:inline-block;font-size:.78rem;color:var(--sm-mu);border:1px solid var(--sm-bd);border-radius:999px;padding:4px 12px;white-space:nowrap}
.sm-mkt{font-size:.8rem;color:var(--sm-mu);white-space:nowrap}
.sm-mkt i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
.sm-h1{font-size:2.3rem;font-weight:700;line-height:1.15;text-align:center;margin:28px 0 6px 0;color:var(--sm-tx)}
.sm-lead{text-align:center;color:var(--sm-mu);max-width:640px;margin:0 auto 18px auto}
.sm-h2{font-size:1.05rem;font-weight:650;margin:0 0 8px 0;color:var(--sm-tx)}
.sm-lv{display:flex;justify-content:space-between;padding:7px 0;border-top:1px solid var(--sm-row);font-size:.9rem}
.sm-lv:first-of-type{border-top:none}
.sm-lv b{font-variant-numeric:tabular-nums}
.sm-lv small{color:var(--sm-mu);margin-left:6px}
.sm-prog{height:8px;border-radius:5px;background:var(--sm-row);overflow:hidden;margin:6px 0 12px 0}
.sm-prog>div{height:100%;background:var(--sm-ac)}
.sm-ub{display:flex;justify-content:space-between;font-size:.88rem}
.st-key-avatar button,.st-key-acct button{border-radius:999px}
button[kind="tertiary"]{color:var(--sm-ac)!important;font-weight:700;padding:0!important;min-height:0!important;justify-content:flex-start}
button[kind="tertiary"]:hover{text-decoration:underline}
button[kind="tertiary"] p{font-weight:700}
.sm-sc{min-width:110px}
.sm-scr{display:flex;align-items:center;gap:8px}
.sm-scr b{min-width:24px;font-size:.95rem;font-variant-numeric:tabular-nums}
.sm-scr .sm-prog{flex:1;margin:0;height:7px}
.sm-sl{font-size:.68rem;font-weight:650;margin-top:3px;white-space:nowrap;letter-spacing:.02em}
.sm-mr{min-width:120px}
.sm-mr .sm-bar{margin:12px 3px 4px 3px;height:6px}
.sm-mr .sm-dot{top:-4px;height:14px;width:3px}
.sm-mr .sm-rl{font-size:.7rem}
.sm-th{color:var(--sm-mu);font-size:.72rem;text-transform:uppercase;letter-spacing:.05em}
.sm-px{font-weight:650;font-variant-numeric:tabular-nums}
.sm-px{white-space:nowrap}
.sm-callpill{font-size:.7rem!important;padding:2px 10px!important}
/* ---- landing page ---- */
.st-key-lpbar{background:var(--sm-raised);border-bottom:1px solid var(--sm-bd);width:100vw!important;max-width:100vw!important;position:relative;left:50%;margin:0 0 8px -50vw;padding:10px max(1rem,calc(50vw - 540px));box-sizing:border-box}
.st-key-lpbar [data-testid="stHorizontalBlock"]{align-items:center}
.lp-links a{color:var(--sm-mu);text-decoration:none;margin-right:22px;font-size:.92rem}
.lp-links a:hover{color:var(--sm-tx)}
.lp-badge{display:inline-block;border:1px solid var(--sm-bd);border-radius:999px;padding:5px 14px;font-size:.8rem;color:var(--sm-ac);background:color-mix(in srgb,var(--sm-ac) 10%,transparent)}
.lp-h1{font-size:3.1rem;font-weight:750;line-height:1.08;margin:14px 0 12px 0;color:var(--sm-tx);letter-spacing:-.02em}
.lp-acc{background:linear-gradient(90deg,var(--sm-ac),var(--sm-ac2));-webkit-background-clip:text;background-clip:text;color:transparent}
.lp-sub{font-size:1.08rem;color:var(--sm-mu);max-width:560px;line-height:1.55}
.lp-ticks{margin:16px 0 0 0;padding:0;list-style:none;color:var(--sm-mu);font-size:.9rem}
.lp-ticks li::before{content:"✓";color:var(--sm-good);font-weight:700;margin-right:8px}
.lp-sec{margin:54px 0 6px 0;font-size:1.7rem;font-weight:700;text-align:center;color:var(--sm-tx)}
.lp-sec2{text-align:center;color:var(--sm-mu);margin-bottom:22px}
.lp-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.lp-feat{background:var(--sm-card);border:1px solid var(--sm-bd);border-radius:14px;padding:18px}
.lp-feat b{display:block;margin-bottom:6px;color:var(--sm-tx)}
.lp-feat span{color:var(--sm-mu);font-size:.9rem;line-height:1.5}
.lp-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:34px;padding:18px 8px;border:1px solid var(--sm-bd);border-radius:14px;background:var(--sm-card);text-align:center}
.lp-stats b{display:block;font-size:1.7rem;color:var(--sm-ac)}
.lp-stats span{color:var(--sm-mu);font-size:.85rem}
.lp-ico{width:40px;height:40px;border-radius:10px;display:flex;align-items:center;justify-content:center;color:var(--sm-ac);background:color-mix(in srgb,var(--sm-ac) 12%,transparent);margin-bottom:10px}
.lp-tabs{display:flex;flex-direction:column;gap:10px}
.lp-tab{border:1px solid var(--sm-bd);border-radius:10px;padding:10px 14px;background:var(--sm-card)}
.lp-tab b{display:block;color:var(--sm-tx)}
.lp-tab span{color:var(--sm-mu);font-size:.88rem;line-height:1.45}
.lp-row{display:grid;grid-template-columns:1.6fr 1fr 1.3fr .9fr;gap:10px;padding:9px 0;border-top:1px solid var(--sm-row);font-size:.9rem;align-items:center}
.lp-v{font-weight:650;font-variant-numeric:tabular-nums}
.lp-res{font-weight:650;font-size:.85rem}
.lp-cta{margin-top:56px;margin-bottom:16px;text-align:center;padding:26px 14px 10px;border:1px solid var(--sm-bd);border-radius:16px;background:linear-gradient(180deg,color-mix(in srgb,var(--sm-ac) 8%,transparent),transparent)}
.lp-step{display:flex;gap:14px;background:var(--sm-card);border:1px solid var(--sm-bd);border-radius:14px;padding:18px;height:100%}
.lp-n{flex:0 0 34px;height:34px;border-radius:50%;background:var(--sm-ac);color:var(--sm-onac);display:flex;align-items:center;justify-content:center;font-weight:700}
.lp-foot{margin-top:50px;padding-top:18px;border-top:1px solid var(--sm-bd);color:var(--sm-mu);font-size:.8rem;text-align:center;line-height:1.6}
.sm-disc{margin:36px 0 8px;padding:12px 14px;border:1px solid var(--sm-bd);border-radius:10px;color:var(--sm-mu);font-size:.78rem;line-height:1.55}
.lp-tag{font-size:.72rem;color:var(--sm-mu);text-transform:uppercase;letter-spacing:.06em;margin:0 0 6px 2px}
/* ---- market board ---- */
.mk-tile .sm-tv{font-size:1.45rem;font-weight:700;font-variant-numeric:tabular-nums;margin:2px 0}
.mk-chg{font-size:.85rem;font-weight:650;font-variant-numeric:tabular-nums}
.mk-sec{display:grid;grid-template-columns:minmax(90px,1.5fr) 2fr minmax(78px,.8fr);gap:10px;align-items:center;padding:6px 0;font-size:.9rem}
.mk-sn{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mk-st{height:8px;border-radius:6px;background:var(--sm-row);overflow:hidden}
.mk-st i{display:block;height:100%;border-radius:6px}
.mk-sv{text-align:right;font-weight:650;font-variant-numeric:tabular-nums}
.mk-split{display:flex;height:12px;border-radius:8px;overflow:hidden;background:var(--sm-row);margin:12px 0 8px}
.mk-split i{display:block;height:100%}
.mk-legend{display:flex;justify-content:space-between;font-size:.88rem;color:var(--sm-mu)}
.mk-status{display:inline-flex;align-items:center;gap:8px;font-size:.85rem;color:var(--sm-mu)}
.mk-status i{width:9px;height:9px;border-radius:50%;display:inline-block}
.mk-row{display:flex;justify-content:space-between;padding:7px 0;border-top:1px solid var(--sm-row);font-size:.92rem}
.mk-row:first-of-type{border-top:none}
.mk-chip{font-weight:650;font-variant-numeric:tabular-nums;border-radius:999px;padding:1px 9px;font-size:.82rem}
.mk-big{font-size:1.7rem;font-weight:700;font-variant-numeric:tabular-nums}
@media (max-width:900px){.lp-grid{grid-template-columns:1fr}.lp-stats{grid-template-columns:1fr 1fr}.lp-row{grid-template-columns:1fr 1fr}.lp-h1{font-size:2.2rem}}
@media (max-width:640px){.sm-price{font-size:1.5rem}.sm-tv{font-size:1.1rem}}
.sm-hist{display:flex;gap:12px;align-items:flex-start;border:1px solid var(--sm-warn);background:color-mix(in srgb,var(--sm-warn) 10%,var(--sm-card));border-radius:14px;padding:12px 14px;margin:8px 0}
.sm-hist.info{border-color:var(--sm-ac2);background:color-mix(in srgb,var(--sm-ac2) 8%,var(--sm-card))}
.sm-hist .ic{font-size:1.5rem;line-height:1}.sm-hist b{display:block}.sm-hist span{font-size:.9rem}
/* search and select boxes carry the logo green border */
[data-testid="stTextInput"] input,[data-testid="stSelectbox"] [data-baseweb="select"]>div,[data-testid="stTextInput"] [data-baseweb="input"]{border-color:var(--sm-ac)!important}
[data-testid="stTextInput"] [data-baseweb="input"],[data-testid="stSelectbox"] [data-baseweb="select"]>div{border:1.5px solid var(--sm-ac)!important}
</style>
"""

_STATUS = {"PASS": ("Meets the benchmark", GOOD, "✓"), "PART": ("Partly meets it", WARN, "!"),
           "FAIL": ("Misses the benchmark", BAD, "✕"), "N/A": ("Not enough data", MUTED, "–")}


def status_icon(status, size=20):
    """Round status icon: tick = meets the benchmark, ! = partly, cross = misses it, dash = no data."""
    label, col, glyph = _STATUS.get(status, _STATUS["N/A"])
    return (f'<span class="sm-ic" role="img" aria-label="{label}" title="{label}" style="--c:{col};width:{size}px;height:{size}px;'
            f'font-size:{size * 0.6:.0f}px">{glyph}</span>')


def status_legend():
    return ('<div class="sm-legend">' + "".join(f'<span>{status_icon(k, 14)}&nbsp;{_STATUS[k][0].lower()}</span>' for k in ("PASS", "PART", "FAIL", "N/A")) + '</div>')


def tone(action):
    """Colour for the overall call: buy-ish green, wait/hold amber, avoid red, no-data grey."""
    a = (action or "").upper()
    if a.startswith("AVOID"):
        return BAD
    if a.startswith("NOT ENOUGH") or a.startswith("NO CALL"):
        return MUTED
    if "ON DIP" in a:                                # a conditional buy: nothing is bought at today's price
        return WARN
    if any(a.startswith(k) for k in ("BUY", "ACCUMULATE")):
        return GOOD
    return WARN


def _tint(color, pct=14):
    return f"color-mix(in srgb, {color} {pct}%, transparent)"


def money(x):
    return "n/a" if x is None else f"Rs {x:,.2f}"


def band(pct):
    """(colour, word) for a 0-100 score: one rule used app-wide."""
    if pct is None:
        return MUTED, "N/A"
    pct = float(pct)
    return (GOOD, "STRONG") if pct >= 66 else (WARN, "MIXED") if pct >= 40 else (BAD, "WEAK")


def ring_svg(pct, size=44, stroke=5, fs=None):
    """Circular gauge: arc length = score, number inside; grey empty ring when pct is None."""
    col, _ = band(pct)
    fs = fs or round(size * 0.33)
    r = (size - stroke) / 2
    c = size / 2
    arc = ""
    txt = "–"
    if pct is not None:
        v = max(0.0, min(100.0, float(pct)))
        txt = f"{v:.0f}"
        arc = (f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{col}" stroke-width="{stroke}" stroke-linecap="round" '
               f'pathLength="100" stroke-dasharray="{v:.1f} 100" transform="rotate(-90 {c} {c})"/>')
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" aria-hidden="true">'
            f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="var(--sm-row)" stroke-width="{stroke}"/>{arc}'
            f'<text x="{c}" y="{c}" text-anchor="middle" dominant-baseline="central" font-size="{fs}" font-weight="700" fill="var(--sm-tx)">{txt}</text></svg>')


def ring_gauge(pct):
    """Watch List cell: ring with the band word underneath."""
    col, word = band(pct)
    now = "" if pct is None else f' aria-valuenow="{float(pct):.0f}"'
    return (f'<div class="sm-ring" role="meter" aria-valuemin="0" aria-valuemax="100"{now}>{ring_svg(pct)}'
            f'<span class="rw" style="color:{col}">{word}</span></div>')


def score_badge(kind, pct):
    """Verdict-header badge: small ring + caption + band word, pill border in the band colour."""
    col, word = band(pct)
    return (f'<span class="sm-badge" style="--bc:{col}">{ring_svg(pct, 30, 4, 10)}'
            f'<span class="bt"><span class="bk">{_e(kind)}</span><span class="bw">{word}</span></span></span>')


def score_legend(words=True):
    """words=False (Standard accounts): the colours are explained without Strong / Mixed / Weak labels."""
    items = ([(GOOD, "Strong 66–100"), (WARN, "Mixed 40–65"), (BAD, "Weak 0–39"), (MUTED, "Not enough data")] if words
             else [(GOOD, "Higher score"), (BAD, "Lower score"), (MUTED, "Not enough data")])
    dots = "".join(f'<span><i style="background:{c}"></i>{t}</span>' for c, t in items)
    return (f'<div class="sm-legend">{dots}<span>Fundamental = business quality and value · Technical = price trend</span></div>')


def verdict_card(name, symbol, exchange, price, change_pct, action, detail, chips=(), badges=(), facts=()):
    ch = ""
    if change_pct is not None:
        c = GOOD if change_pct >= 0 else BAD
        ch = f' <span style="color:{c};font-size:1rem;font-weight:600">{change_pct:+.2f}%</span>'
    col = tone(action)
    chip_html = "".join(f'<span class="sm-tag">{_e(str(c))}</span>' for c in chips if c)
    facts_html = "".join(f'<div class="sm-fact"><div class="fl">{_e(l)}</div><div class="fv">{_e(str(v))}</div>'
                         + (f'<div class="fs">{_e(str(sub))}</div>' if sub else "") + "</div>" for l, v, sub in facts)
    facts_html = f'<div class="sm-facts">{facts_html}</div>' if facts_html else ""
    badge_html = f'<div class="sm-badges">{"".join(badges)}</div>' if badges else ""
    return (f'<div class="sm-card"><div class="sm-hero"><div><div class="sm-name">{_e(str(name or symbol))}</div>'
            f'<div class="sm-sub">{_e(symbol)} · {_e(exchange)}</div></div>'
            f'<div class="sm-price">{_e(money(price))}{ch}</div>'
            f'<div><span class="sm-verdict" style="color:{col};background:{_tint(col)};border:1px solid {col}">{_e(str(action))}</span></div></div>'
            f'<div class="sm-sub" style="margin-top:10px;font-size:.92rem;color:var(--sm-tx)">{_e(str(detail or ""))}</div>'
            f'{badge_html}<div class="sm-chips">{chip_html}</div>{facts_html}</div>')


def hero_name(name, symbol, exchange):
    return f'<div class="sm-name">{_e(str(name or symbol))}</div><div class="sm-sub">{_e(symbol)} · {_e(exchange)}</div>'


def hero_price(price, change_pct):
    ch = ""
    if change_pct is not None:
        ch = f' <span style="color:{GOOD if change_pct >= 0 else BAD};font-size:1rem;font-weight:600">{change_pct:+.2f}%</span>'
    return f'<div class="sm-price">{_e(money(price))}{ch}</div>'


def hero_call(action):
    col = tone(action)
    return f'<span class="sm-verdict" style="color:{col};background:{_tint(col)};border:1px solid {col}">{_e(str(action))}</span>'


def tags_html(chips):
    return f'<div class="sm-chips">{"".join(f"<span class=sm-tag>{_e(str(c))}</span>" for c in chips if c)}</div>'


def facts_html(facts):
    out = "".join(f'<div class="sm-fact"><div class="fl">{_e(l)}</div><div class="fv">{_e(str(v))}</div>'
                  + (f'<div class="fs">{_e(str(sub))}</div>' if sub else "") + "</div>" for l, v, sub in facts)
    return f'<div class="sm-facts">{out}</div>' if out else ""


def _ring_css(key, pct, active):
    col, _ = band(pct)
    if pct is None:
        v, arc = "–", f"conic-gradient(var(--sm-row) 0 100%)"
    else:
        v = f"{max(0, min(100, float(pct))):.0f}"
        arc = f"conic-gradient({col} {v}%, var(--sm-row) 0)"
    glow = f"box-shadow:0 0 0 2px {col};" if active else ""
    return (f'.st-key-{key} button{{display:inline-flex;justify-content:flex-start;gap:0;border:1px solid {col};border-radius:999px;'
            f'padding:4px 16px 4px 5px;min-height:0;background:{_tint(col, 10)};{glow}}}'
            f'.st-key-{key} button{{white-space:nowrap}}.st-key-{key} button p{{font-size:.82rem;font-weight:700;margin:0;color:{col}}}'
            f'.st-key-{key} button::before{{content:"{v}";width:30px;height:30px;border-radius:50%;margin-right:9px;flex:none;display:inline-grid;'
            f'place-items:center;font-size:11px;font-weight:700;color:var(--sm-tx);'
            f'background:radial-gradient(closest-side,var(--sm-raised) 74%,transparent 77%),{arc}}}')


def verdict_header_css(action, fund_pct, tech_pct, active=None, in_wl=False):
    """Styles the keyed container 'vcard' as the verdict card and the two score buttons as ring badges."""
    col = tone(action)
    return ('<style>.st-key-vcard{background:var(--sm-raised);border:1px solid var(--sm-bd)'
            ';border-radius:14px;padding:18px 22px}.st-key-vcard [data-testid="stHorizontalBlock"]{align-items:center}'
            '.st-key-wl_toggle button,.st-key-dl_report button{border-radius:10px;min-width:0;padding:.35rem .55rem}'
            + ('.st-key-wl_toggle button{color:#f5b301}.st-key-wl_toggle button span[data-testid="stIconMaterial"]{font-variation-settings:"FILL" 1}' if in_wl else '')
            + _ring_css("vb_fund", fund_pct, active == "Fundamental") + _ring_css("vb_tech", tech_pct, active == "Technical") + '</style>')


def tiles(items):
    """items: [(label, value, sub|None)] -> responsive tile grid."""
    out = "".join(f'<div class="sm-tile"><div class="sm-tl">{_e(l)}</div><div class="sm-tv">{_e(str(v))}</div>'
                  + (f'<div class="sm-ts">{_e(str(s))}</div>' if s else "") + "</div>" for l, v, s in items)
    return f'<div class="sm-tiles">{out}</div>'


def range_position(low, high, price):
    """0..1 position of price inside [low, high]; None if it cannot be drawn."""
    if None in (low, high, price) or high <= low:
        return None
    return min(1.0, max(0.0, (price - low) / (high - low)))


def range_bar(low, high, price, title="52-week range"):
    pos = range_position(low, high, price)
    if pos is None:
        return ""
    return (f'<div class="sm-card"><div class="sm-tl">{_e(title)}</div><div class="sm-bar"><div class="sm-dot" style="left:calc({pos * 100:.1f}% - 2px)"></div></div>'
            f'<div class="sm-rl"><span>{_e(money(low))}</span><span>{pos * 100:.0f}% of the range</span><span>{_e(money(high))}</span></div></div>')


def history_card(note):
    """Little-price-history notice (from presenters.history_notice)."""
    if not note:
        return ""
    return (f'<div class="sm-hist {note["level"]}" role="note"><div class="ic" aria-hidden="true">⏳</div><div><b>{_e(note["title"])}</b>'
            f'<span>{_e(note["body"])}</span></div></div>')


def check_card(title, checks):
    rows, rated, ok = "", 0, 0
    for c in checks:
        st_ = c.get("status")
        rated += st_ in ("PASS", "PART", "FAIL")
        ok += st_ == "PASS"
        rows += (f'<div class="sm-row"><span class="sm-ck">{status_icon(st_)}<span>{_e(str(c.get("name", "")))}</span></span>'
                 f'<span class="sm-rv">{_e(str(c.get("value", "")))}</span></div>')
    summary = f"<small>{ok} of {rated} pass</small>" if rated else ""
    return f'<div class="sm-card"><div class="sm-gh"><span class="sm-grp">{_e(title)}</span>{summary}</div>{rows}</div>'


def check_cards(checks, order=("Valuation", "Quality", "Growth", "Cash", "Ownership")):
    groups = {}
    for c in checks:
        groups.setdefault(c.get("group", "Other"), []).append(c)
    names = [g for g in order if g in groups] + [g for g in groups if g not in order]
    return '<div class="sm-grid">' + "".join(check_card(g, groups[g]) for g in names) + "</div>"


def signal_card(name, score_pct, signals):
    """One strategy: ring with the score, 'x of y pass', then each check with an icon and its detail underneath."""
    rated = sum(g.get("status") in ("PASS", "PART", "FAIL") for g in signals)
    ok = sum(g.get("status") == "PASS" for g in signals)
    _, word = band(score_pct)
    sub = f"{ok} of {rated} checks pass" if rated else "not scored"
    rows = "".join(f'<div class="sm-sr">{status_icon(g.get("status"))}<div><div class="sn">{_e(str(g.get("name", "")))}</div>'
                   f'<div class="sd">{_e(str(g.get("detail", "")))}</div></div></div>' for g in signals)
    return (f'<div class="sm-card"><div class="sm-sig">{ring_svg(score_pct, 46, 5)}<div><div class="st">{_e(name)}</div>'
            f'<small>{sub}{"" if score_pct is None else " · " + word.title()}</small></div></div>{rows}</div>')


def signal_cards(strategies):
    return '<div class="sm-grid">' + "".join(signal_card(s["name"], s.get("score_pct"), s.get("signals", [])) for s in strategies) + "</div>"


def metric_tile(label, value, hint="", color=None):
    st_ = f' style="color:{color}"' if color else ""
    return f'<div class="sm-tile"><div class="tl">{_e(label)}</div><div class="tv"{st_}>{_e(str(value))}</div><div class="th">{_e(hint)}</div></div>'


def fundamentals_tiles(f):
    """Score + verdict first, then each ratio as a tile with a one-line meaning."""
    def n(k, fmt="{:g}", sfx=""):
        v = f.get(k)
        return "n/a" if v is None else fmt.format(v) + sfx
    pct = f.get("fund_pct")
    col, word = band(pct)
    head = (f'<div class="sm-tile big">{ring_svg(pct, 64, 7)}<div><div class="tl">Fundamental score</div>'
            f'<div class="tv" style="color:{col}">{word}</div><div class="th">business quality and value</div></div></div>')
    tiles = [("P/E", n("pe"), "Price vs yearly profit. Lower is cheaper."), ("PEG", n("peg"), "P/E relative to growth. Under 1 is cheap for its growth."),
             ("ROE", n("roe", sfx="%"), "Profit earned on shareholders' money."), ("ROCE", n("roce", sfx="%"), "Profit earned on all capital used."),
             ("Debt / equity", n("debt_to_equity"), "Borrowings vs own money. Lower is safer."),
             ("Earnings growth", n("growth_pct", sfx="% a year"), "Rate used for this verdict."),
             ("EPS growth 3y", n("eps_cagr_3y", sfx="%"), "Profit per share, 3-year average."),
             ("EPS growth 5y", n("eps_cagr_5y", sfx="%"), "Profit per share, 5-year average."),
             ("Profit growth 3y", n("profit_cagr_3y", sfx="%"), "Total profit, 3-year average.")]
    return '<div class="sm-tiles">' + head + "".join(metric_tile(*t) for t in tiles) + "</div>"


def compare_rows(rows):
    """Company vs sector. Colours the company value green/red by whether it beats the sector (direction depends on the metric)."""
    out = ""
    for r in rows:
        c, s = r.get("company"), r.get("sector")
        col = MUTED
        if c is not None and s:
            better = c <= s if r.get("lower_is_better") else c >= s
            col = GOOD if better else BAD
        sfx = "%" if r["metric"] in ("ROE", "ROCE", "ROA") else ""
        out += (f'<div class="sm-row"><span>{_e(r["metric"])}</span><span class="sm-rv"><b style="color:{col}">{c:g}{sfx}</b>'
                f' &nbsp;vs sector {"n/a" if s is None else f"{s:g}{sfx}"}</span></div>')
    return f'<div class="sm-card"><div class="sm-grp">Company vs sector</div>{out}</div>' if out else ""


LOGO = ('<svg width="{n}" height="{n}" viewBox="0 0 48 48" role="img" aria-label="StockMatrix"><rect width="48" height="48" rx="12" fill="#2DD4BF"/>'
        '<rect x="9" y="30" width="8" height="8" rx="2" fill="#04201C"/><rect x="20" y="30" width="8" height="8" rx="2" fill="#04201C"/>'
        '<rect x="20" y="19" width="8" height="8" rx="2" fill="#04201C"/><rect x="31" y="30" width="8" height="8" rx="2" fill="#0F766E"/>'
        '<rect x="31" y="19" width="8" height="8" rx="2" fill="#0F766E"/><rect x="31" y="8" width="8" height="8" rx="2" fill="#0F766E"/></svg>')


def brand_header(name="StockMatrix", size=28):
    """Logo mark plus the two-weight wordmark: 'Stock' regular, 'Matrix' bold in the accent colour."""
    word = _e(name)
    if word.endswith("Matrix"):
        word = f'<span class="sm-w1">{word[:-6]}</span><span class="sm-w2">Matrix</span>'
    return f'<div class="sm-brand">{LOGO.format(n=size)}<span class="sm-word">{word}</span></div>'


def call_pill(action):
    col = tone(action)
    return f'<span class="sm-callpill" style="color:{col};background:{_tint(col)};border:1px solid {col}">{_e(str(action))}</span>'


THEME_PARAM = {"Light": "light_theme", "Dark": "dark_theme"}


def theme_switch(active="System"):
    """System / Light / Dark links.  A link reloads the page with Streamlit's theme query parameter ('System' drops it, so the
    browser's own preference applies).  The sign-in cookie survives the reload."""
    parts = []
    for label in ("System", "Light", "Dark"):
        href = "?" + ("embed_options=" + THEME_PARAM[label] if label in THEME_PARAM else "")
        cls = ' class="on"' if label == active else ""
        parts.append(f'<a{cls} href="{href}" target="_self" aria-label="{label} theme">{label}</a>')
    return '<div class="sm-seg" role="group" aria-label="Theme">' + "".join(parts) + "</div>"


def active_theme(embed_options):
    """embed_options: list of values from the URL -> 'Light' | 'Dark' | 'System'."""
    opts = set(embed_options or [])
    return "Dark" if "dark_theme" in opts else "Light" if "light_theme" in opts else "System"


def decision_rows(d):
    """(label, price, tone) rows of the decision's levels, highest first: the buy level, today, the trend trigger, the exit line."""
    lv = (d or {}).get("levels") or {}
    px = lv.get("price")
    rows = []
    if lv.get("buy_zone"):
        rows.append((("Buy zone (top)" if d["call"] == "BUY ON DIP" else "Add zone (top)"), lv["buy_zone"][1], GOOD))
        rows.append((("Buy zone (bottom)" if d["call"] == "BUY ON DIP" else "Add zone (bottom)"), lv["buy_zone"][0], GOOD))
    elif lv.get("buy_at"):
        rows.append(("Buy at or below", lv["buy_at"], GOOD))
    if lv.get("trigger"):
        rows.append(("Buy after a weekly close above", lv["trigger"], WARN))
    if px:
        rows.append(("Today", px, None))
    if lv.get("exit_line") and not lv.get("trigger"):
        rows.append((f"Exit line (weekly close below the {lv.get('dma_label', 200)}-DMA)", lv["exit_line"], BAD))
    return sorted(rows, key=lambda r: -r[1])


def decision_levels_card(d):
    """Price levels for the long-term decision only: no trims or swing stops, so nothing here can contradict the call."""
    rows, px = decision_rows(d), ((d or {}).get("levels") or {}).get("price")
    out = ""
    for label, p_, col in rows:
        pct = "" if col is None or not px else f'<small style="color:{col}">{(p_ / px - 1) * 100:+.1f}%</small>'
        c = f' style="color:{col}"' if col else ""
        out += f'<div class="sm-lv"><span{c}>{_e(label)}</span><span><b>{_e(money(p_))}</b>{pct}</span></div>'
    return (f'<div class="sm-card sm-plan"><div class="sm-h2">Price levels · {_e(d["call"])}</div><div class="sm-sub">Valid until {_e(d.get("valid_until") or "the next quarterly result")}.</div>'
            f'{out}</div>')


def levels_card(tech, price):
    """Price levels as a ladder: trims above, today, buy zones, exit line below (rows are plain text, escaped)."""
    lv = tech.get("levels") or {}
    rows = []
    for label, key in (("Trim 2", "trim2"), ("Trim 1", "trim1")):
        if lv.get(key):
            rows.append((label, lv[key], WARN))
    rows.append(("Today", price, None))
    for i, e in enumerate(lv.get("entries") or [], 1):
        rows.append((f"Buy zone {i}", e["price"], GOOD))
    for label, key in (("Trailing stop", "trail"), ("Full exit line", "full_exit")):
        if lv.get(key):
            rows.append((label, lv[key], BAD))
    if len(rows) == 1:
        return '<div class="sm-card sm-plan"><div class="sm-h2">Price levels</div><div class="sm-sub">Not enough price history to compute levels.</div></div>'
    out = ""
    for label, px, col in rows:
        pct = "" if col is None else f'<small style="color:{col}">{(px / price - 1) * 100:+.1f}%</small>'
        c = f' style="color:{col}"' if col else ""
        out += f'<div class="sm-lv"><span{c}>{_e(label)}</span><span><b>{_e(money(px))}</b>{pct}</span></div>'
    return ('<div class="sm-card sm-plan"><div class="sm-h2">Price levels</div><div class="sm-sub" style="margin-bottom:6px">'
            'Staged zones from the trend rules, as distance from today\'s price.</div>' + out + '</div>')


def plan_card(plan):
    """Step-by-step plan from level_plan (plain text, escaped).  Not personal advice."""
    if not plan:
        return ""
    col = {"good": GOOD, "warn": WARN, "bad": BAD, "info": MUTED}
    steps = "".join(f'<div class="sm-step" style="--c:{col.get(t, MUTED)}"><div class="sb"></div><div><div class="st">{_e(a)}</div>'
                    f'<div class="sx">{_e(b)}</div></div></div>' for a, b, t in plan["steps"])
    return (f'<div class="sm-card sm-plan"><div class="sm-h2">{_e(plan["title"])}</div><div class="pb">{_e(plan["basis"])}</div>'
            f'<div class="pi">{_e(plan["intro"])}</div>{steps}'
            '<div class="pd">A rule-based reading of the levels above, not personal advice.</div></div>')


def _bar_colour(frac):
    return GOOD if frac >= 0.66 else WARN if frac >= 0.4 else BAD


def part_bar(label, got, mx):
    """One scorecard bar: how much of a group or pillar was earned."""
    frac = 0.0 if not mx else max(0.0, min(1.0, got / mx))
    g = f"{got:g}"
    return (f'<div class="sm-pb"><div class="pl"><span>{_e(label)}</span><span>{g} of {mx:g}</span></div>'
            f'<div class="pt"><div style="width:{frac * 100:.0f}%;background:{_bar_colour(frac)}"></div></div></div>')


def fund_parts(checks, order=("Valuation", "Quality", "Growth", "Cash", "Ownership")):
    """[(group, passed, rated)] from the fundamental checks; groups with nothing rated are skipped."""
    g = {}
    for c in checks:
        if c.get("status") in ("PASS", "PART", "FAIL"):
            t = g.setdefault(c.get("group", "Other"), [0, 0])
            t[0] += c["status"] == "PASS"
            t[1] += 1
    names = [n for n in order if n in g] + [n for n in g if n not in order]
    return [(n, g[n][0], g[n][1]) for n in names]


def score_panel(kind, pct, bars, note, words=True):
    """Overview scorecard: ring + word, then one bar per part.  bars = [(label, got, max)].  words=False hides the Strong / Mixed / Weak label."""
    col, word = band(pct)
    body = "".join(part_bar(*b) for b in bars) or '<div class="sm-sub">No breakdown available.</div>'
    label = f'<div class="sw" style="color:{col}">{word}</div>' if words else ""
    return (f'<div class="sm-card"><div class="sm-sp">{ring_svg(pct, 56, 6, 18)}<div><div class="sm-sub">{_e(kind)}</div>'
            f'{label}</div></div><div class="sm-sub" style="margin:8px 0 2px">{_e(note)}</div>{body}</div>')


def missed_chips(names):
    return "".join(f'<span class="sm-mc">{status_icon("FAIL", 16)}{_e(str(n))}</span>' for n in names)


def tech_head(pct, advice, benchmark, advisory=True):
    col, word = band(pct)
    if advisory:
        mid = (f'<div class="sw" style="color:{col};font-size:1.25rem;font-weight:800;letter-spacing:.03em">{word}</div>'
               f'<div style="font-size:.92rem;margin-top:2px">{_e(str(advice or ""))}</div>')
    else:                                           # Standard accounts: the score only, no Strong / Weak label or sentence
        mid = '<div style="font-size:.92rem;margin-top:2px">Score for trend, momentum, relative strength, participation and position.</div>'
    return (f'<div class="sm-card sm-thead">{ring_svg(pct, 64, 7, 20)}<div style="flex:1;min-width:220px"><div class="sm-sub">Technical · price trend</div>{mid}</div>'
            f'<div class="sm-sub">Compared with: {_e(str(benchmark or "n/a"))}</div></div>')


def return_cards(returns):
    out = ""
    for label, key in (("3-month", "r3"), ("6-month", "r6"), ("12-month", "r12")):
        v = (returns or {}).get(key)
        col = MUTED if v is None else GOOD if v >= 0 else BAD
        out += (f'<div class="sm-card"><div class="sm-tl">{label} return</div><div class="sm-tv" style="color:{col}">'
                f'{"n/a" if v is None else f"{v:+.1f}%"}</div></div>')
    return f'<div class="sm-ret">{out}</div>'


def pillar_card(name, points, mx, checks):
    frac = 0.0 if not mx else max(0.0, min(1.0, points / mx))
    col, _ = band(frac * 100)
    rows = "".join(f'<div class="sm-row"><span class="sm-ck">{status_icon(c.get("status"), 18)}<span>{_e(str(c.get("name", "")))}</span></span>'
                   f'<span class="sm-rv">{_e(str(c.get("value", "")))}</span></div>' for c in checks)
    return (f'<div class="sm-card"><div class="sm-sp">{ring_svg(frac * 100, 44, 5, 13).replace(f">{frac * 100:.0f}</text>", f">{points:g}</text>")}'
            f'<div><div class="sm-grp" style="margin:0">{_e(name)}</div><div class="sm-sub">{points:g} of {mx:g} points</div></div></div>{rows}</div>')


def verdict_panel(d, tech):
    """Verdict & plan (Option A) without the plan steps (the page adds those with its controls): headline, call, the three scores, why,
    what each kind of reader can do, and the levels.  '' when there is no decision."""
    if not d:
        return ""
    col = {"good": GOOD, "warn": WARN, "bad": BAD, "muted": MUTED}
    sc, lv = d.get("scores") or {}, d.get("levels") or {}

    def tile(head, v, word, tone_, text):
        return (f'<div class="sm-card" style="flex:1;min-width:220px"><div class="sm-tl">{_e(head)}</div><div style="color:{col.get(tone_, WARN)};'
                f'font-size:1.3rem;font-weight:800">{"n/a" if v is None else round(v)}{_e(" · " + word) if word else ""}</div><div class="sm-sub">{_e(text)}</div></div>')
    ent_t = "muted" if sc.get("entry") is None else "good" if sc["entry"] >= 70 else "warn" if sc["entry"] >= 45 else "bad"
    tr_t = "muted" if sc.get("trend") is None else "good" if sc["trend"] >= 66 else "warn" if sc["trend"] >= 40 else "bad"
    own_why = (d.get("own") or {}).get("why") or [""]
    tiles = (tile("Business · decides if", sc.get("business"), (d.get("own") or {}).get("answer"), (d.get("own") or {}).get("tone"), " · ".join(own_why[1:3]) or own_why[0])
             + tile("Trend · decides when", sc.get("trend"), sc.get("trend_word"), tr_t, ((d.get("timing") or {}).get("why") or [""])[0])
             + tile((d.get("entry_tile") or {}).get("head", "Entry today · decides how much"), sc.get("entry"), sc.get("entry_word"),
                    ent_t if (d.get("entry_tile") or {}).get("active", True) else "muted",
                    (d.get("entry_tile") or {}).get("note") or (((tech.get("entry") or {}).get("checks") or [{}])[0]).get("value", "")))
    you = d.get("you") or {}
    rows = "".join(f'<div class="sm-row"><b style="min-width:190px">{_e(l)}</b><span>{_e(you.get(k, ""))}</span></div>'
                   for l, k in (("New investor (1 year+)", "new"), ("Already own it", "own"), ("Trader (days to months)", "trade")))
    lvls = [("Today", lv.get("price"), None)] + ([("Buy zone", lv["buy_zone"][1], GOOD)] if lv.get("buy_zone") else [("Buy at or below", lv["buy_at"], GOOD)] if lv.get("buy_at") else []) \
        + ([("Buy if this week closes above" if (lv.get("price") or 0) > lv["trigger"] else "Buy after a weekly close above", lv["trigger"], WARN)]
           if lv.get("trigger") and lv.get("trigger") != lv.get("exit_line") else []) \
        + ([((f"{lv.get('dma_label', 200)}-DMA · weekly close above buys, below sells" if lv.get("trigger") == lv["exit_line"]
              else f"Exit line · weekly close below {lv.get('dma_label', 200)}-DMA"), lv["exit_line"], WARN if lv.get("trigger") == lv["exit_line"] else BAD)]
           if lv.get("exit_line") else [])
    lv_html = "".join(f'<div class="sm-card" style="flex:1;min-width:180px"><div class="sm-tl"{f" style=color:{c}" if c else ""}>{_e(l)}</div>'
                      f'<div style="font-size:1.15rem;font-weight:800">{_e(money(p_))}</div></div>' for l, p_, c in lvls if p_)
    change = d.get("change") or []
    return (f'<div class="sm-card"><div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap"><div>'
            f'<div class="sm-sub">Verdict &amp; plan · holding period 1 year · valid until {_e(d.get("valid_until") or "the next quarterly result")}</div>'
            f'<div class="sm-h2" style="font-size:1.4rem">{_e(d.get("headline") or "")}</div></div>'
            f'<div style="white-space:nowrap">{hero_call(d["call"])}</div></div>'
            f'<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">{tiles}</div>'
            f'<div class="sm-card" style="margin-top:10px"><b>{_e((d.get("why") or {}).get("title", ""))}</b><div style="margin-top:4px">{_e((d.get("why") or {}).get("text", ""))}</div></div>'
            f'<div class="sm-grp" style="margin-top:10px">What you can do now</div>{rows}'
            f'<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">{lv_html}</div>'
            + ('<div class="sm-grp" style="margin-top:8px">What would change the answer</div><ul style="margin:2px 0 0 18px">' + "".join(f"<li>{_e(c)}</li>" for c in change) + "</ul>" if change else "")
            + "</div>")


def decision_card(d):
    """Kept for callers outside Stock Research: the same content as the verdict panel's header."""
    return verdict_panel(d, {})


def entry_card(entry, advisory=True, timing=None):
    """'Entry quality' card: is today a good place to buy?  Separate from the trend score.  '' when there is no entry score."""
    if not entry or entry.get("pct") is None:
        return ""
    pl = entry.get("plan") or {}
    rows = "".join(f'<div class="sm-row"><span class="sm-ck">{status_icon(c.get("status"), 18)}<span>{_e(str(c.get("name", "")))}</span></span>'
                   f'<span class="sm-rv">{_e(str(c.get("value", "")))}</span></div>' for c in entry.get("checks", []))
    bits = [f"exit line Rs {pl['exit_line']:,.0f} (weekly close below the {pl.get('dma_label', 200)}-DMA)"] if pl.get("exit_line") else []
    if pl.get("pullback_zone"):
        bits.append(f"pullback zone Rs {pl['pullback_zone'][0]:,.0f}-{pl['pullback_zone'][1]:,.0f}")
    col, _ = band(entry["pct"])
    note = f"One input to the Decision's timing answer: {timing}." if timing else (entry.get("advice") or "")
    head = (f'<div style="color:{col};font-weight:800">{_e(entry.get("verdict") or "")}</div><div class="sm-sub">{_e(note)}</div>'
            if advisory else '<div class="sm-sub">Downside to the exit line, entry location, weekly trend, weekly RSI and earlier tests of the 52-week high.</div>')
    return (f'<div class="sm-card"><div class="sm-sp">{ring_svg(entry["pct"], 44, 5, 13)}<div><div class="sm-grp" style="margin:0">Entry quality · is now a good time to start? (1 year+)</div>{head}</div></div>'
            f'{rows}<div class="sm-sub" style="margin-top:6px">{_e(" · ".join(bits))}</div></div>')


def pillar_cards(pillars, checks):
    cards = "".join(pillar_card(p["name"], p["points"], p["max"], [c for c in checks if c.get("pillar") == p["name"]]) for p in pillars if p.get("max"))
    return f'<div class="sm-grid">{cards}</div>'


def _period_label(p):
    """'Sep 2026' -> "SEP'26"; anything else is shown as given."""
    parts = str(p).split()
    return f"{parts[0].upper()}'{parts[1][-2:]}" if len(parts) == 2 and parts[1].isdigit() else str(p).upper()


def results_table(periods, rows, start=0, size=6):
    """Quarterly results table showing `size` quarters from index `start` (periods are newest first).  Plain text, escaped."""
    cols = list(range(start, min(len(periods), start + size)))
    head = "".join(f'<th>{_e(_period_label(periods[i]))}</th>' for i in cols)
    body = ""
    for label, vals in rows:
        pct = "%" in label
        cells = ""
        for i in cols:
            v = vals[i] if i < len(vals) else None
            if v is None:
                txt, c = "–", ""
            else:
                txt = f"{v:,.0f}" if abs(v) >= 100 and not pct else f"{v:,.2f}" if not pct else f"{v:,.0f}%"
                c = f' style="color:{BAD}"' if v < 0 else ""
            cells += f"<td{c}>{txt}</td>"
        body += f'<tr><th class="rl">{_e(label)}</th>{cells}</tr>'
    return f'<div class="sm-rt"><table><thead><tr><th class="rl">In Rs. crore</th>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def usage_bar(label, used, limit):
    pct = 0 if not limit else min(100, round(used * 100 / limit))
    return (f'<div class="sm-ub"><span>{_e(label)}</span><b>{used} of {limit}</b></div>'
            f'<div class="sm-prog" role="progressbar" aria-valuenow="{used}" aria-valuemin="0" aria-valuemax="{limit}"><div style="width:{pct}%"></div></div>')


def market_status(now):
    """now: naive datetime in IST -> html chip.  Weekdays 09:15-15:30 count as open (exchange holidays are not modelled)."""
    open_ = now.weekday() < 5 and (9, 15) <= (now.hour, now.minute) < (15, 30)
    col = GOOD if open_ else MUTED
    txt = "Market open" if open_ else "Market closed · opens 09:15 IST"
    return f'<span class="sm-mkt"><i style="background:{col}"></i>{txt}</span>'


def score_bar(pct, label=None):
    """A 0-100 score drawn as a bar (green 66+, amber 40-65, red below): number and bar on one line, the label under it."""
    if pct is None:
        return '<div class="sm-sc"><span class="sm-sub">n/a</span></div>'
    pct = max(0, min(100, float(pct)))
    col = GOOD if pct >= 66 else WARN if pct >= 40 else BAD
    lab = f'<div class="sm-sl" style="color:{col}">{_e(str(label))}</div>' if label else ""
    return (f'<div class="sm-sc" role="meter" aria-valuenow="{pct:.0f}" aria-valuemin="0" aria-valuemax="100">'
            f'<div class="sm-scr"><b>{pct:.0f}</b><div class="sm-prog"><div style="width:{pct:.0f}%;background:{col}"></div></div></div>{lab}</div>')


def mini_range(low, high, price):
    """Compact 52-week low-high bar with a marker at today's price."""
    pos = range_position(low, high, price)
    if pos is None:
        return '<div class="sm-mr"><span class="sm-sub">n/a</span></div>'
    return (f'<div class="sm-mr"><div class="sm-bar"><div class="sm-dot" style="left:calc({pos * 100:.1f}% - 1px)"></div></div>'
            f'<div class="sm-rl"><span>{low:,.0f}</span><span>{high:,.0f}</span></div></div>')


def pct_html(p, chip=False):
    if p is None:
        return '<span class="sm-sub">n/a</span>'
    col = GOOD if p > 0 else BAD if p < 0 else MUTED
    txt = f"{p:+.2f}%"
    if chip:
        return f'<span class="mk-chip" style="color:{col};background:{_tint(col)}">{txt}</span>'
    return f'<span style="color:{col};font-weight:650;font-variant-numeric:tabular-nums">{txt}</span>'


def _arrow(p):
    return "▲" if p and p > 0 else "▼" if p and p < 0 else "–"


def index_tiles(indices):
    """Index levels as tiles (name, level, % change).  Direction is shown by an arrow and a coloured edge, not by colour alone."""
    if not indices:
        return ""
    def cell(i):
        p = i.get("pct")
        col = GOOD if p and p > 0 else BAD if p and p < 0 else MUTED
        chg = "n/a" if p is None else f"{_arrow(p)} {abs(p):.2f}%"
        return (f'<div class="sm-tile mk-tile" ><div class="sm-tl">{_e(i["name"])}</div><div class="sm-tv">{i["price"]:,.2f}</div>'
                f'<div class="mk-chg" style="color:{col}">{chg}</div></div>')
    return f'<div class="sm-tiles">{"".join(cell(i) for i in indices)}</div>'


def sector_bars(items, up=True):
    """Sector moves as bars scaled to the largest move in the list."""
    mx = max((abs(i["pct"] or 0) for i in items), default=0) or 1
    out = []
    for i in items:
        p = i["pct"] or 0
        col = GOOD if p > 0 else BAD if p < 0 else MUTED
        out.append(f'<div class="mk-sec"><span class="mk-sn">{_e(i["name"])}</span><span class="mk-st"><i style="width:{abs(p) / mx * 100:.0f}%;background:{col}"></i></span>'
                   f'<span class="mk-sv" style="color:{col}">{_arrow(p)} {abs(p):.2f}%</span></div>')
    return "".join(out)


def sector_rows(items):
    return "".join(f'<div class="mk-row"><span>{_e(i["name"])}</span>{pct_html(i["pct"], True)}</div>' for i in items)


def breadth_card(b):
    tone_col = {"Bullish": GOOD, "Bearish": BAD}.get(b.get("sentiment"), WARN)
    adv, dec = b.get("advances") or 0, b.get("declines") or 0
    tot = (adv + dec) or 1
    ratio = "n/a" if b.get("ratio") is None else f'{b["ratio"]:.2f}'
    return ('<div class="sm-card"><div class="sm-h2">Market health</div>'
            f'<div class="mk-split"><i style="width:{adv / tot * 100:.1f}%;background:{GOOD}"></i><i style="width:{dec / tot * 100:.1f}%;background:{BAD}"></i></div>'
            f'<div class="mk-legend"><span><b style="color:{GOOD}">▲ {adv:,}</b> advancing</span><span><b style="color:{BAD}">▼ {dec:,}</b> declining</span></div>'
            '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:18px;margin-top:14px">'
            f'<div><div class="sm-sub" style="margin:0">Advance / decline ratio</div><div class="mk-big">{ratio}</div></div>'
            f'<div><div class="sm-sub" style="margin:0">Sentiment</div><span class="sm-callpill" style="margin-top:6px;color:{tone_col};background:{_tint(tone_col)};border:1px solid {tone_col}">{_e(str(b.get("sentiment")))}</span></div>'
            '</div></div>')
