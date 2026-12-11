# StockMatrix

Fundamental + technical checks for Indian stocks with a Streamlit front end.
Prices: Upstox (optional, official) with Yahoo as fallback. Fundamentals: screener.in. AI summary: Claude (optional).

## Run it
```bash
pip install -r requirements.txt
streamlit run app.py                 # works immediately with Yahoo + screener.in, no keys needed
```
Optional keys (see `.env.example`): `UPSTOX_ANALYTICS_TOKEN` for Upstox prices, `ANTHROPIC_API_KEY` for the AI summary.

Terminal version: `python -m stockmatrix.core NTPC` (flags: `--ai`, `--json`, `--watch`, `--compare`, `--backtest`).
Nightly cache warm-up (run after the 15:30 close): `python -m stockmatrix.prewarm --ai --file symbols.txt`.
Tests: `pip install -r requirements-dev.txt && pytest`.

## Layout
| File | Role |
|---|---|
| `app.py` | Streamlit UI: search box, verdict cards, chart, technical / fundamental / holding / AI tabs |
| `stockmatrix/service.py` | What the UI calls. Caching, validation, per-user holding advice, one AI summary per stock per day |
| `stockmatrix/cache.py` | SQLite cache with expiry, stale fallback, one-fetch-at-a-time lock |
| `stockmatrix/upstox_client.py` | Read-only Upstox client: instrument lookup, daily candles, batch quotes, rate limiter |
| `stockmatrix/provider.py` | Upstox first, Yahoo fallback, plugged into the engine through one hook |
| `stockmatrix/market.py` | NSE hours and cache lifetimes |
| `stockmatrix/prewarm.py` | Nightly job |
| `stockmatrix/auth.py` | Sign-in (Google, Microsoft, Facebook/Apple/GitHub via Auth0), admin check, guest mode |
| `stockmatrix/analytics.py` | Users + events store and every report query (volume, stocks, users, retention, capacity, projection) |
| `stockmatrix/admin_view.py` | Admin dashboard (6 tabs) |
| `stockmatrix/strategy_engine.py` | **Strategy lab**: four horizons (swing to multi-year), rule-based strategies, risk-profile verdicts, SIP zones |
| `stockmatrix/risk_zones.py` | Three staged buy zones, two trims and a hard exit line per horizon and risk profile |
| `stockmatrix/indicators.py` | RSI, MACD, EMA/SMA, Bollinger, ATR, session VWAP, swing pivots, resampling, fundamentals snapshot (native pandas, pandas-ta not required) |
| `stockmatrix/marketdata.py` | Candles at any timeframe: Upstox first, Yahoo daily fallback; minute data is Upstox-only |
| `stockmatrix/ai_summarizer.py` | Claude summary of a strategy result, tone matched to the risk profile |
| `stockmatrix/strategy_view.py` | Strategy-lab UI: levels chart and tables, signals, SIP plan, AI summary |
| `stockmatrix/core.py` | The analysis engine (technical + fundamental scoring, verdicts, CLI, AI prompt) |

## Honest status
* Tested offline with synthetic data and a fake Upstox: 182 tests, incl. 20 simultaneous requests causing one fetch,
  the full analysis through the Upstox path with Yahoo blocked, hand-checked analytics numbers, quotas, consent and the Streamlit pages.
* **Not tested against the live Upstox, Yahoo, screener.in, Anthropic or any real sign-in provider (Google/Microsoft/Auth0)** (the build sandbox cannot reach them).
  The Upstox response format follows its public docs; any mismatch raises a clear error and the app falls back to Yahoo.
  First run: try one stock with a token and check "System status" in the sidebar (provider counts show which source served it).
* Upstox historical candles may not include today's partial candle; after the close the newest bar can lag by a day until Upstox publishes it.
* `core.py` is still one 1,700-line file. Splitting it into indicators / technical / fundamental / conclusion is a safe next step now that tests exist.
* Not yet built: FastAPI layer, Dockerfile / deployment (Phase 3), user accounts. Holdings are entered per session and never stored.

## The long-term decision (Stock Research, 1 year+)
One decision, built once in `investor.decide()`, drives the **Verdict & plan** panel at the bottom of Stock Research (Admin and Premium):
headline and call, the three scores (business decides *if*, trend *when*, entry *how much*), *why* in plain words, **what you can do now** for a
new investor, an existing holder and a trader (with a Trade Planner link), the levels, and Your plan with risk profile, holding period and
average price. The stock header no longer carries a verdict. Standard accounts see a small call card with neutral wording instead. They cannot disagree. Each call holds until the next quarterly result (the expected date is worked out
from the latest quarter: 45 days after quarter end, 60 for the March quarter) and has one buy rule and one exit rule.

| Call | When | What it says |
|---|---|---|
| BUY NOW | business YES, trend healthy, entry fair or good | buy the first part now (15 / 25 / 40% by risk profile), the next on a dip to the add zone, the rest after the next results |
| BUY ON DIP | business YES but today's entry is poor, or business YES at a rich price | no purchase today; buy only at or below one price: the pullback zone, or the price where the P/E falls to 1.2x the sector's |
| WAIT FOR TREND | business YES, price below the 200-DMA or weak trend | buy only after a weekly close above the 200-DMA |
| WATCH · STARTER ONLY | business mixed, but trend strong and entry good | a starter of up to 10% (Conservative 0%, Aggressive 15%); sell it on a weekly close below the 200-DMA; build the rest only if the next result lifts the business score to 70+ |
| WATCH | business mixed, or rich and a fair price would sit below the exit line | no purchase; re-check after the next results |
| AVOID | business fails | no purchase for a 1-year holding; holders plan to sell |
| NO CALL | too little, or too old, financial data | no call |

Exit rule for BUY NOW / BUY ON DIP: a weekly close below the 200-DMA means stop buying and sell what was bought; the call becomes WAIT FOR TREND.
Rallies do not trigger anything ("do not chase"); there are no trims, trailing stops or breakout triggers in the investor view (those stay in the
Trade Planner). The Technical tab and the entry card now point to the Decision's timing answer instead of giving advice of their own.
`wording.neutral` removes the decision for Standard accounts and rewords the call sentence.

**Data protections**: results older than 200 days give NO CALL (the main source falls back to the second source when that one is fresher);
sector averages outside plausible ranges (e.g. a sector ROE of -7568%) are ignored; media and entertainment companies have their own profile.

## Scorecard additions (all sectors)
**Fundamental.** Every new check is scored against the stock's industry profile (`core.PROFILES`), is skipped where it does not apply
(banks, NBFCs, insurers and capital-market firms skip the industrial ones), and is left out when its data is missing. Nothing is estimated.

| Check | Key | Why |
|---|---|---|
| Cash conversion cycle vs the industry's normal | `ccc` | Bands per profile: FMCG <= 30 days good, IT <= 75, auto <= 45, cyclical / default <= 90, specialty chemicals <= 110, utilities <= 120, pharma / capital goods / infra <= 150 |
| Inventory days trend (vs 3 yrs ago) | `inv_trend` | Stock building up faster than sales; ignored when inventory is under ~2 weeks (services, IT) |
| Operating profit growth vs sales growth (TTM) | `op_lev` | Catches revenue growth that is not reaching operating profit (pricing, cost overruns, order mix) |
| Other income vs PBT | `other_inc` | Profit leaning on treasury gains or one-offs; a large negative figure usually means an exceptional charge |
| Operating cash flow vs profit, last 2 yrs | `cfo_recent` | A 5-year average can hide a recent slide in cash conversion |
| P/B per point of ROE vs sector | `pb_roe_sector` | A sector P/B lifted by high-ROE leaders makes a low-ROE company look cheap on raw P/B; when this fails, raw `pb_sector` is capped at partial |

New industry profile: **Specialty chemicals** (P/E 28/40, ROE 16/11, ROCE 18/12), so specialty chemicals are no longer scored as commodity cyclicals.

**Technical.**
* **Entry quality** (`technical["entry"]`): a separate 0-100 score for *today's* price, tuned for a 1-year holder (weekly signals, the 200-DMA as
  the exit line), so a strong trend under a tested ceiling or far above its exit line no longer reads as "buy now". Five checks: downside to the
  exit line (<= 10% good, <= 18% ok; weight 1.5, and a fail means the entry can never be GOOD), entry location (pullback near the 50-DMA / breakout on
  1.5x volume / mid-range / stretched / below the 200-DMA), the 30-week trend, weekly RSI (50-70) and earlier failed tests of the 52-week high.
  Returns a plan (exit line, pullback zone, breakout trigger and volume). The trend score itself is unchanged. Tunables are in `core.ENTRY`.
* **Sector-relative strength**: "6M vs <sector index>" in the Relative strength pillar when the sector index is available
  (`core.SECTOR_HOOK`, Upstox only, memoised 30 min). The sector map (`marketdata.SECTOR_RULES`) now also covers Defence, Healthcare, Consumer
  Durables, Media and Oil & Gas. The new Upstox index keys are not verified against the live instrument file; a miss simply drops the check.

## Index data (benchmarks and sectors)
Relative strength compares a stock with a size-matched index (Nifty Midcap 100 / Smallcap 100) and its sector index. Order: **Upstox first**,
then **Yahoo** (`NIFTY_MIDCAP_100.NS`, `^CNXMIDCAP`; `^CNXSC`, `NIFTY_SMLCAP_100.NS`, `^CNXSMALLCAP`); when both fail, the Nifty 50 is used and the
page says so. screener.in has no index price history, so it is not a fallback here. Upstox index keys are case-sensitive and their published
spellings vary, so every `NSE_INDEX|...` key is looked up in the instrument file by a normalised name (`UpstoxClient.resolve`) before use.
A benchmark is cached 30 minutes; a failed fetch is retried after 5. To see what your token gets: `python check_upstox.py` (step 6 lists
every index, the key Upstox uses for it and how many days came back).

## Deploying (Phase 3 notes)
Streamlit Community Cloud, Render or Railway all work. Set the env vars in the host's dashboard, mount a persistent disk
for `CACHE_DB_PATH`, and schedule `python -m stockmatrix.prewarm` at ~16:30 IST. A static IP is not needed for the Analytics
Token's market-data endpoints. With more than one server instance, replace `cache.py` with Postgres or Redis (same three methods).
Confirm Upstox's terms for a public commercial site in writing (api@upstox.com) before launch.

## Sign-in, tracking and admin analytics
* **Sign-in:** Streamlit's OpenID Connect login. Google and Microsoft connect directly. **Facebook is not plain OIDC**, so
  Facebook / Apple / GitHub / LinkedIn go through one Auth0 connection (steps in `.streamlit/secrets.toml.example`).
  No `[auth]` section = single-user guest mode for local work. Accounts from different providers are never auto-merged by email.
* **Admins:** emails in `ADMIN_EMAILS`, and only if the provider reports the email as verified.
* **What is recorded:** per person: provider, email, name, first/last seen, visit count, consent time. Per action: time, internal user id,
  type (visit / analysis / ai_summary / quota_block), stock, exchange, success, cache hit, response time, Upstox calls, AI generated, verdict, data source.
  **Not recorded:** the average buy price, passwords, or anything typed other than the symbol.
* **Consent and erasure:** new users must accept a notice before anything is tracked; "Erase my data" removes the person and anonymises their events.
  The consent text is a draft: have it reviewed against India's DPDP Act.
* **Quotas:** `DAILY_ANALYSIS_LIMIT` / `DAILY_AI_LIMIT` per user per IST day (admins exempt) protect Upstox and AI capacity. Failed analyses do not count.
* **Admin dashboard:** analyses, distinct users and visits per hour/day/week/month; DAU/WAU/MAU; new vs returning; weekly retention; most-analysed and
  trending stocks; verdict mix; data-source mix; weekday x hour heatmap; top users; sign-in provider mix; Upstox / AI / throughput utilisation gauges,
  estimated peak concurrency, AI spend, 7-day average, and a straight-line projection with days until the capacity you configured is reached; CSV export and retention purge.
* **Storage:** SQLite on disk. Use a persistent disk (Streamlit Community Cloud's disk is wiped on redeploy), or move `Analytics` to Postgres before running several instances.

## Strategy lab (multi-horizon)
Pick a horizon and a risk profile in the sidebar ("Strategy lab"). Each horizon runs its own bundle of rules on its own timeframe:

| Horizon | Candles | Rules |
|---|---|---|
| Swing (days to weeks) | daily | Volatility contraction (VCP), 20-EMA pullback, RSI divergence |
| 1–3 months | daily + weekly | 52-week-high breakout, Weinstein stage analysis |
| 3–6 months | weekly + results | Post-earnings drift (PEAD), sector rotation, weekly trend |
| Long-term (1 year+) | weekly + monthly + fundamentals | GARP, quality compounding, dynamic SIP zones |

Each rule is PASS / PART / FAIL / N/A; the score is the weighted share of earned points over rules that had data. Below 60% data coverage the verdict is
INSUFFICIENT DATA. The risk profile sets the score needed to buy (70 / 60 / 50), a fundamental-quality gate for non-minute horizons, the suggested position size,
and the shape of the price zones (conservative: deeper buy zones, tighter exit, earlier profit-taking, more capital in the deepest zone).

**Limits you should know about**
* The scores are rule-of-thumb heuristics. They have **not been backtested** and are not predictions.
* The Trade Planner uses daily candles and above only (scalping and intraday were removed: minute signals go stale faster than a cached, non-streaming app can serve them). Daily-and-above data falls back to Yahoo when there is no Upstox token.
* Upstox v3 minute/intraday endpoints and the sector index keys (`NSE_INDEX|Nifty Bank` ...) follow the public docs but are **unverified against the live API**.
* PEAD uses a proxy: the result date is estimated as quarter-end + 45 days (screener.in gives no dates) and "surprise" is profit growth versus the previous four quarters, not versus analyst estimates.
* Levels are mechanical (ATR + structure) and do not know about news, results or gap risk.
* Tests: 182, all offline (synthetic candles with hand-built VCP, sweep, breakout, opening-range and Weinstein cases; invariants on random markets; UI for all 18 horizon x profile combinations).

## Troubleshooting Upstox
Run `python check_upstox.py` (same terminal where you exported `UPSTOX_ANALYTICS_TOKEN`). It checks, in order: the token is visible, the instrument list downloads,
daily candles work, minute candles work, a live quote works, and says what to fix. In the Strategy lab the caption shows the real data source, and any Yahoo
fallback says why. Tick **Refresh data** to drop a result cached before you set the token.

Both views now state the real data source. If Upstox is configured but Yahoo served a request, the caption gives the reason
(e.g. "Upstox rejected the token (HTTP 401)"). Set `STOCKMATRIX_DEV_ADMIN=1` to see "System status" with provider counts and the last error.
Guest mode applies the normal daily quota (50 analyses); raise it with `export DAILY_ANALYSIS_LIMIT=500` or use `STOCKMATRIX_DEV_ADMIN=1` (admins are exempt).

## Why a result says "served from cache"
Results are reused to save Upstox / screener.in / AI calls and keep the app fast for many users: **15 minutes while the market is open (09:15-15:45 IST), and
until about 10 minutes before the next open (at most 12 hours) when it is closed**. The cache is a file (`~/.cache/stockmatrix/cache.db`, or `CACHE_DB_PATH`),
so it survives restarts. Cache keys include which data setup is active, so switching Upstox on or off never reuses results from the other setup.
Tick **Refresh data** (Analyze and Strategy lab) to bypass it for one request, or delete the file to clear everything: `rm -f ~/.cache/stockmatrix/cache.db*`.

## Fundamentals source
Fundamentals come from the Upstox Fundamentals API (4 years annual, 4 quarters, shareholding, sector ratios) and are scored by
`stockmatrix/fund_score.py`; nothing missing is estimated (borrowings, capex, EBITDA, P/E history are not provided).
`python check_fundamentals.py SYMBOL` shows what Upstox returns for a stock.
- `STOCKMATRIX_FUNDAMENTALS_SOURCE=screener` : use the old screener.in scraper instead.
- `STOCKMATRIX_SCREENER_FALLBACK=0` : never fall back to screener.in (recommended for a public deployment).


## Accounts, landing page and market data
- Visitors who are not signed in see the landing page with **Sign up** and **Log in**. Accounts are handled by your identity provider
  (Google, Microsoft, or Auth0 for e-mail + password and social logins), so StockMatrix never stores passwords. Each person's watchlists,
  quotas and history are tied to their own account. For a dedicated "Sign up" button add an `[auth.auth0_signup]` section (see
  `.streamlit/secrets.toml.example`).
- **Market** page: index levels, top gainers/losers, sector performance and breadth, computed from batch quotes of all NSE equities and cached
  for 15 minutes while the market is open. The index names in `marketboard.py` follow NSE naming; any that the data provider does not
  recognise are simply left out.
- Section names (Research, Market, Watchlists, Trade Planner) and the home headline live in `stockmatrix/brand.py`.

## Quarterly history for the post-earnings-drift check
That check needs 9 quarters but the main data source returns 4. Two things fill the gap:
- **Saved history** (always on): each stock's quarterly net profit is stored in the app database every time it is fetched, so the history grows by one quarter per quarter.
- **Second-source top-up** (`STOCKMATRIX_QUARTER_TOPUP=screener`, the default): fills older quarters from a second source, only when its figures match the main source on the quarters they share. Set `STOCKMATRIX_QUARTER_TOPUP=off` once the saved history is long enough (about two years).

## HTTP API (for the React and Flutter clients)
`api/` is a FastAPI service over the same `stockmatrix` package: `uvicorn api.asgi:app`. See `api/README.md` for sign-in, endpoints, errors and environment
variables, and `docs/openapi.json` for the schema. `python -m pytest` runs the Streamlit and API tests together.


## Admin inbox (error tickets)

Admin > **Inbox** collects every problem as a ticket: unhandled server errors and anything logged at ERROR level (the server console), failed scheduled jobs, and errors in visitors' browser consoles (uncaught errors, rejected promises, `console.error`, React render crashes). The same problem is one ticket with a count and first/last-seen times, and a resolved ticket re-opens by itself if the problem returns. Emails, sign-in tokens and query strings are removed before saving. Admins see an unread badge on the Admin tab. Browser reporting is on in production builds only (`npm run build`), to avoid noise from development warnings.


## Staircase Climbers (higher top, higher bottom) screen

Market > Screens > Staircase Climbers lists stocks whose confirmed swing highs and swing lows are both stepping up (H2 > H1, L2 > L1, pullback low above L2), with weekly structure, a stacked 20/50/200 trend, rising volume on the up-legs, ADX >= 20, RSI >= 45 and a stop within 10% of price. Rules and thresholds are the constants at the top of `stockmatrix/structure.py`. It is computed by the same nightly job as the other lists; after upgrading, run `python -m stockmatrix.crossscan --force` once (or let the nightly run) so every stock gets its structure record. The matching TradingView indicator is `hthb_screener.pine`.

## Trader mode: Chart Setups and Weakness Signals

Two short-term lists on Market > Screens (group "Short-term charts"), built from the same nightly scan as the other lists:

* **Chart Setups**: the 10 bullish and 10 bearish classic candlestick patterns, 20-day breakouts on volume, and pullbacks to a rising 20/50-day average. `stockmatrix/candles.py`.
* **Weakness Signals**: the bearish patterns, shown as warnings.

A pattern counts only with context: a 6%+ move into it, and (for reversals) at the 200-day or 50-day average or the prior 60-day low/high. Signals last 3 sessions and are Fresh until a later close confirms them. Bullish rows carry a reference stop (pattern low less half an ATR, max 10% away), 1R/2R levels and a 0-100 score; fundamentals blend in as for the other lists.

Roles: Admin and Premium see score, stop and targets. Standard accounts see the lists only when an admin switches them on (off by default) and then see the pattern, level, date and volume without any score, stop or targets.

Run `python -m stockmatrix.crossscan --force` once so every stock gets the new pattern record, or `--publish` to rebuild the lists from stored records.

**Trade Planner and minute data:** Scalping and Intraday are offered only while minute candles can be fetched (a one-day probe, cached 15 minutes; 3 minutes after a failure). Without minute data the planner lists Swing and longer horizons only.

**Plan this trade and position sizing:** each bullish row on Chart Setups (Admin and Premium) has a "Plan this trade" link that opens Trade Planner on the swing horizon with entry and stop filled into the new Position size card. The card works risk-first: `quantity = floor(capital x risk% / (entry - stop))`, capped by capital, with 1R/2R/3R reference targets and notes for wide stops, tiny budgets and oversized positions (`stockmatrix/sizing.py`, `POST /planner/size`). Charges are not included. Capital and risk per trade are remembered for the session.

## P/E history (derived)

Upstox reports only today's P/E, so `stockmatrix/pehistory.py` rebuilds the stock's own history: daily close divided by the annual EPS that was public that day (results counted as public 60 days after the year end). It covers about 3-4 years (the length of the annual EPS data), skips loss years, drops P/E above 300, and refuses to produce a history when the newest derived P/E is not within 0.6-1.7x of the P/E Upstox reports today (a sign of a split, bonus or basis mismatch). It feeds the Fundamental score's "P/E vs own N-yr median" check (weight 0.8, Valuation). It is fetched with the other fundamentals (one daily-candle request per stock analysed) and is cached with them.

## Smart-Money Setups (short-term)

`stockmatrix/smc.py`, shown as "Smart-Money Setups" in the Short-term charts group, with a Bullish / Bearish (warnings) switch. A setup needs a break of structure plus at least one zone (order block or price gap), with price inside the zone or at most 4 ATR above it; a liquidity sweep before the break adds to the rank. Definitions (3-bar pivots at least 1 ATR apart, break within 10 sessions, sweep 0.1 ATR, impulse 1 ATR, gap 0.5 ATR) are listed under the list and at the top of the module. The bearish side runs the same logic on mirrored prices. Bullish rows have a "Plan this trade" link into the Trade Planner. Roles work as for Chart Setups: Standard accounts see the list only when an admin switches it on, and then without score, stop or targets. Run `python -m stockmatrix.crossscan --force` once to fill it. Rule-based reads of the chart, not predictions.

## Fair value (switched off for now)

The fair value is **off by default** while its logic is finalised: nothing is calculated, stored or shown, and the what-if endpoint returns 404. Set `STOCKMATRIX_FAIR_VALUE=1` to turn it on; `python -m stockmatrix.fvdebug SYMBOL` always calculates it for diagnosis.

`stockmatrix/fairvalue.py` gives each stock **one** per-share fair value (not a price target), built on normalised, multi-year numbers so a peak year does not inflate it. Per-share anchors come from the statements (shares = annual profit / annual EPS; book value per share = equity / shares).

- The method depends on the kind of company (`kind`, chosen from the sector profile and the company's own numbers):
  - **Cyclical** (oil, metals, cement, chemicals): justified P/B 50% (BVPS x (average ROE - g) / (Ke - g); Ke 12.5%, g 5%), normalised P/E 35% (average EPS x own clean median P/E, capped at 10x), EV/EBITDA 15% (average EBITDA x 5.75 less debt).
  - **Steady** (default): P/B 40%, P/E 45% (average EPS brought forward at its own trend, never above TTM), EV/EBITDA 15% (9x).
  - **Asset-heavy** (utilities, infrastructure): P/B 40%, P/E 30%, EV/EBITDA 30% (8x).
  - **Bank / finance**: P/B 65%, P/E 35%.
  - **Growth** (EPS growing 12%+ a year over five years, ROE 15%+, not cyclical or financial): earnings three years out (TTM EPS grown at its own rate, 8-18%) x 85% of its own median P/E, discounted at Ke, 85%; P/B 15% as a floor.
  - No estimate for loss-makers, or when fewer than two methods can run (one is enough for a growth company).
- Upstox data has no borrowings or EBITDA, so the EV/EBITDA method is skipped and the weights renormalise (about 59% / 41%); a note says so. History is only 4-5 annual years; fewer than 4 lowers confidence.
- - A "worse" and "better" case (Ke +/-0.5pt, own P/E 25th/75th percentile, weaker/stronger ROE and EPS) is shown as a small spread. Confidence: High = methods within 1.25x and 4+ years; Medium = within 1.6x; otherwise Low.
- Admin and Premium see the value, methods table and a what-if panel (`GET /stocks/{symbol}/fair-value?rate=&roe=&terminal=`). Standard users see only the reported multiples.
- The thresholds are untested on real data; review a few known companies before relying on them.

## Candle Outlook (daily and weekly)

`stockmatrix/outlook.py` reads the last **6 months of daily candles** and the last **1 year of weekly candles** (built from the same 2-year daily fetch; Upstox supplies daily and weekly history) and reports, for each chart:

- the **direction**: Up / Down / Sideways, a score from -100 to +100 and a confidence label, from four parts (trend structure 30, candle pressure 25, patterns 25, momentum 20);
- the **chart pattern**: head and shoulders (and inverse), double top / bottom, ascending / descending / converging triangle, breakout or breakdown, uptrend / downtrend, or sideways range, with its status (forming or confirmed), the level that confirms it and a measured-move target;
- the **candlestick patterns** of the last 10 candles (the 20 in `candles.py`), plus support and resistance and what would change the reading.

The weekly chart is read first for the main direction, and the daily and weekly views are compared (aligned / mixed / opposed). API: `GET /planner/charts?symbol=`; shown in the **Trade Planner**, under the Entry plan (not in Stock Research), in React and Streamlit: the weekly candlestick chart, then the daily candlestick chart (each with volume, the two moving averages, swing points, support / resistance, the chart-pattern trigger level and candlestick-pattern markers, plus its pattern and lean), then a summary, with the Entry plan's stops and first targets drawn on the charts. Feature `planner.charts`, hidden for Standard by default.
Admin and Premium get the lean and the implication; Standard accounts get the pattern names, levels and facts only, with no direction, score, confidence or target.
It is a reading of what price has been doing, not a forecast. The thresholds are untested on real data.

## Trade journal (Premium and Admin)

A private record of each user's trades (`stockmatrix/journal.py`, `/journal` API, "Trade Journal" tab). Record the plan first (entry, stop, optional target, quantity, setup name and a one-line reason), then close the trade with the exit price.
The stop defines the risk (quantity x |entry - stop|), and each closed trade is scored in R: +2R means it made twice what it risked and -1R means the stop was hit. The summary shows win rate, average R, profit factor, total result, open risk and a per-setup table; under 20 closed trades it warns that the sample is too small. Long and short trades are supported, and the stop must be on the loss side of the entry.
The tab is the feature `tab.journal`, hidden for Standard users by default (an admin can switch it on). Every query is scoped to the signed-in user, and deleting an account deletes its journal. The Trade Planner's position-size card has a "Record this trade in the journal" link that pre-fills symbol, entry, stop and quantity. Results exclude brokerage, STT and other charges. The Streamlit app does not have a journal page.

## Entry plan (Trade Planner; Premium and Admin)

`stockmatrix/entryplan.py`, `GET /planner/entry-plan?symbol=&months=1|3|6&avg_cost=` and an "Entry plan" card at the top of the Trade Planner (React and Streamlit). Pick **Not holding** or **Holding** (with your average cost) and a 1, 3 or 6 month horizon.
From the daily chart's nearest swing support and resistance it gives:
- **Today's action**: Buy now (upside at least 2x the downside and the daily chart not leaning down), Wait for the retest (just broke out), Wait for a better entry, Do not buy at this price (upside under 1.5x the downside), or Do not buy now (both charts lean down), with the distances to resistance, support and the next floor.
- **Two triggers**: a breakout buy (a daily close above resistance, buy the retest, stop 1 ATR under it, targets 2x risk and the projected range, a time stop) and a dip buy (a green daily candle holding support, stop at least 1 ATR under the entry, target the resistance, a time stop). The dip buy is not offered when both charts lean down.
- **Skip rule** (do not force it if neither trigger comes within a fifth of the horizon), a **summary**, and the price levels to set alerts at.
- For a **holding**: hold / hold but do not add / reduce or exit, a stop, a trim level and the add rule, against your cost.
Levels come from the chart, not from analysts' targets, news or results. Feature `planner.entry` (hidden for Standard by default). In-app alerts are not built, so the levels are shown to set in a broker app. The thresholds are untested on real data.

## Trade Planner layout (single column)

The Trade Planner opens with the answer first. A control strip (stock, horizon, Not holding / Holding with average cost, risk profile; AI summary, SIP amount and Refresh data sit under Options) drives everything, and the plan runs by itself when you change a control. Each run counts against the daily analysis limit.

1. **Today card**: the action in one line, upside / downside / ratio, why, and a cross-check against the score verdict (Premium and Admin only). A warning shows when the chart plan and the score disagree.
2. **Tabs under the Today card**: Entry plan (Case A breakout, Case B dip, Case C neither; the price ladder is folded below), Chart (the weekly chart as the big picture, then the daily chart as the entry timing, one column, plan stops and targets on the daily chart only; the score checks are folded at the bottom), Evidence.
   Triggers carry a position size (capital and risk per trade, max 5%) and a journal link.
   Evidence holds Levels, Signals, Fundamentals, SIP plan and AI summary.

Horizons are Swing, 1-3 months, 3-6 months and Long-term. Scalping and Intraday were removed: they need minute data that is not reliably available. Without the `planner.entry` feature (Standard by default) the page falls back to the earlier score card and tabs.

Planner tabs: **Entry plan**, **Chart** (weekly then daily), **Signals**, **Fundamentals**, **SIP plan** (long-term) and **AI summary**. The older three-zone staged-buying levels are shown only when the entry plan feature is off for a role, because the two triggers replace them and the numbers differ.

## Relative strength rating, trend strength and two new swing signals

- **Relative strength rating (1-99)**: `stockmatrix/rsrank.py`. The nightly `crossscan` now saves each stock's 3-month, 6-month and 12-month-excluding-the-last-month returns, ranks them against every scanned stock, and weights them 40/30/30. The rating is shown as "RS 87" under the stock on the Market lists and the Watch List (Premium and Admin), and is a check in the Technical score ("Rank among all scanned stocks") and in the 1-3 month 52-week-high breakout strategy. It is published only once at least 50 stocks have returns, so it needs a full scan: run `python -m stockmatrix.crossscan` (records saved before this change are fetched again once, about an hour).
- **Trend strength (ADX)** is a check in the Technical score's Trend group and in the 1-3 month breakout strategy. The "50-DMA vs long DMA" check now says when a golden or death cross happened in the last 120 sessions.
- **Swing horizon**: the volatility-contraction strategy gains a Bollinger squeeze signal, and a **Mean reversion (dip in an uptrend)** strategy appears only when RSI has dropped to 35 or lower in the last 5 sessions while the price is above its 200-day average. When there is no such dip it is left out, so it does not pull the swing score down.

## Trade Planner command bar and the Stock Research plan

- **Trade Planner start screen**: one search bar with "Build plan", the four holding periods as cards, "Do you own this stock?" (No, I want to buy / Yes, I own it, with the average price when you own it), the risk profile as three buttons, and a "More options" fold (SIP amount, AI summary, refresh). Before a stock is chosen it shows a few popular symbols and what the plan will contain.
- **Stock Research "Your plan"** is now built from three answers: your **risk profile**, **how long you will hold** (1 year, 3 years or 5 years or more; never under a year) and, optionally, **your average buy price**. The risk profile sets the number of tranches, the share trimmed on a rally (33 / 25 / 15%) and how patient the stop is (Aggressive, or a 5-year plan, waits for two weekly closes under the trend line). The holding period sets how slowly you build and how often to review. With an average price, the plan shows your gain or loss, what the exit line would cost you against that average, and what adding at the next zone does to your average. It is served by `GET /stocks/{symbol}/plan` from the cached analysis, so changing an answer is not counted against the daily analysis limit.

## Data-source alerts (screener.in, Upstox, Yahoo)

StockMatrix keeps working when an outside source fails: it falls back or leaves a check out. So a breakage is silent to users. `stockmatrix/sourcehealth.py` makes it loud to you instead.

- **Every fetch reports its outcome.** For screener.in this means: 404 is an unknown company (not a fault); 403, 429 or a bot-check page means **blocked**; a page that loads without the parts the parser reads means **layout changed**; time-outs and 5xx mean **network**. Every parsed page is also checked for the headline ratios, P&L, balance sheet and quarterly tables.
- **An alert, not noise.** A source turns *failing* after 2 layout failures, 4 refusals, 5 network errors or 3 empty replies within 6 hours. You get **one** Inbox ticket (source "Data sources"), a reminder once a day while it stays broken, and a "Recovered" message (the ticket resolves itself) when it works again.
- **Daily check, 06:30 IST** (`source_check` job). It loads RELIANCE, TCS and HDFCBANK (a bank layout) from screener.in with a strict check of every part we read, plus the P/E chart, Upstox candles and Yahoo. It runs before the 07:00 GARP scan, so you hear about a breakage before the day's work uses it. Run it any time from **Admin > Data sources > Check sources now**, or with `python -m stockmatrix.sourcehealth`.
- **Copies outside the app** (optional, in `.env`): email (`ALERT_EMAIL_TO` + `ALERT_SMTP_*`; for Gmail use an App password), Telegram (`ALERT_TELEGRAM_BOT_TOKEN`, `ALERT_TELEGRAM_CHAT_ID`), or `ALERT_WEBHOOK_URL` (Slack, Discord, Google Chat, Teams, or `https://ntfy.sh/<secret-topic>` for a phone push with no account). Use **Send test alert** on the Data sources tab, or `python -m stockmatrix.notify`, to confirm.

Each alert says what broke, which features are affected, the last error, and what to do: fix the parser (`core.parse_screener`, `_get_screener`), slow down, or switch the feature off (`STOCKMATRIX_FUND_TOPUP=off`, `STOCKMATRIX_QUARTER_TOPUP=off`, `STOCKMATRIX_SCREENER_FALLBACK=0`).

## AI research (what the scorecard does not see)

The **AI summary** explains StockMatrix's own numbers and adds nothing else. **AI research** (`stockmatrix/ai_research.py`, AI summary tab → *Run AI research*) does the opposite job. It hands Claude the full scorecard as fixed fact, names what the scorecard does not measure, and has Claude research those areas with its web search tool:

- **Not measured by the scorecard:** management and governance, competitive position, growth pipeline (orders, capex, guidance), industry cycle, policy and regulation, recent results and call commentary, what moves the stock, upcoming events.
- **What it returns:** one line, business snapshot, **bull case** and **bear case** (3-5 points each with evidence and dates), where growth comes from, what moves the stock, each uncovered area, upcoming events, **thesis breakers**, research vs the scorecard (supports / weakens / mixed), questions to answer before acting, and sources.
- **Guard rails:** no buy / sell call, price target or size; it never re-scores. Every outside fact needs a source, and the code keeps only links that came back from Claude's searches in that run (an invented link is removed and its point marked *unverified*). Web pages are treated as data, not instructions.
- **Cost control:** one run per stock per day, shared by all users (the brief carries no personal data); opening the tab is free; `DAILY_AI_RESEARCH_LIMIT` fresh runs per user per day; `STOCKMATRIX_AI_SEARCHES` searches per run (default 8, so about $0.08 in searches plus tokens).
- **Without an API key:** *Copy prompt for Claude* gives the same brief as one prompt to paste into the Claude app with web search on.
- Feature `research.ai_research` is off for Standard users by default.

## Order flow (Trade Planner > Order flow)

**Volume profile** from Upstox 1-minute candles (5-minute for 20 days), for today, 5 or 20 sessions: **POC**, **VAH / VAL** (70% value area), **HVN** (heavy nodes: price slows and stalls) and **LVN** (thin nodes: price moves fast through them), the previous session's POC and value area, and a plain reading of where today's price sits.

**Footprint, delta and signals** for the latest session:
- **Live** where the recorder ran. `stockmatrix/flowrecorder.py` reads the Upstox Market Data Feed V3 (full mode). Each snapshot's new volume becomes a *print*, and its side comes from the quote rule against the previous best bid / ask (at or above the ask = aggressive buyer, at or below the bid = aggressive seller, in between = tick rule). The feed sends snapshots, not every trade, so a print can hold several trades.
- **Estimate** before that (or with no recorder), from 1-minute candles split by close location. It is labelled on every bar.
- **Signals:** stacked imbalance (3+ rows of 3:1 diagonal imbalance; buy stacks act as support, sell stacks as resistance), absorption (heavy aggression at an extreme that failed to move price), exhaustion (the extreme row trades almost nothing after a push), and delta divergence (a new high on negative delta, or a low on positive). The first three are only produced from **live** data. An estimate cannot see volume by side at each price, so they are left out rather than guessed.

**Running the recorder:** `pip install -r requirements-recorder.txt`, then `python -m stockmatrix.flowrecorder --daemon` (waits for 09:14 IST and stops at 15:31). Or set `STOCKMATRIX_FLOW_RECORDER=1` to run it inside the API server, on one instance only. What it records: `STOCKMATRIX_FLOW_SYMBOLS`, the Admin list (`PUT /admin/orderflow/symbols`), and any stock a user asks for with **Record this stock live**, up to `STOCKMATRIX_FLOW_MAX`. Prints are kept 30 days in `data/flow.db`.

## Before you buy: the 5-question checklist (Entry plan)

Every entry plan answers five questions from its own numbers, and buys only when all five are yes:

1. **Is the price in a buy zone?** Inside the dip-buy zone (support up to 1 ATR above it) or the breakout-retest zone. Between zones is a no.
2. **Is the stop clear?** A stop exists below the price, and no further than 8% (1 month), 12% (3 months) or 18% (6 months).
3. **Is reward:risk 2 or more?** (target - price) / (price - stop), worked out at today's price.
4. **Is RSI below 70?** Daily RSI. Below 30 counts as a **dip-buy signal only in an uptrend** (price above the 200-DMA or the weekly chart up) **or at weekly support**. Elsewhere it is a **falling knife**, and the answer is no.
5. **Am I buying without FOMO?** No if the stock is up 10% or more in five sessions, or today is a big green candle (1.5 ATR body or +5%). A FOMO run-up also turns a chart "Buy now" into "Wait for the pullback".

Also in the plan: **three supports and three resistances** (each a real step of at least 1 ATR from the next), and a choice of **profit booking**: half and half (half at target 1, stop to break-even, rest at target 2) or **30 / 30 / 40** (30% at target 1, 30% at target 2 or the next resistance, the last 40% held with a trailing stop).

## All 5 Yes screener (Market > Screens > Ready by the checklist)

Every stock where the entry plan's five pre-buy questions are all yes after the last close (`stockmatrix/checklistscan.py`). It runs inside the nightly market scan (16:30 IST, Mon-Fri) on the same daily candles the scan already loads, so it adds no data calls.

- One list per plan period (swing / 1-3 months / 3-6 months) and per size group (large / mid / small, with the usual liquidity floor).
- Each row shows the buy zone and its case (dip or breakout retest), the stop and its distance, the first target and reward:risk, daily RSI (marked when it is a dip-buy in an uptrend), and the 5-day move. Sorted by reward:risk.
- **Near misses** (4 of 5) list the one question that failed and why, so a stock one condition away is visible without being called a buy.
- Clicking a symbol opens its Trade Planner, where the set-up score and the trade call give the rest of the picture.

The first market scan after this update rescans every company once, because older stored records have no checklist. After that it runs at its usual pace.
# stockmatrix
