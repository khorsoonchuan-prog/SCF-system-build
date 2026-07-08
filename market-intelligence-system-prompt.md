# Build Prompt: "SCF Command" — Twice-Daily Market Intelligence & Decision-Support System

Copy everything below this line into Claude Code as your kickoff prompt.

---

## Role & Objective

You are building me a production-grade, locally-run market intelligence system in Python. It runs twice daily on a schedule (8:00 AM SGT post-US-close digest, 9:00 PM SGT pre-market briefing), pulls news, fundamentals, technicals, and derivatives data for a configurable watchlist, and outputs a structured decision-support briefing. It does NOT auto-trade. Its job is to compress everything that happened into a briefing I can read in 5 minutes, with clearly-reasoned long/short theses, risk flags, and "do nothing" as a legitimate default recommendation.

Build this as a proper project: modular code, config-driven, logged, testable, and resumable if an API fails mid-run.

## Tech Stack & Scheduling

- Python 3.11+, managed with a virtualenv, `requirements.txt` pinned.
- Scheduling: generate both (a) crontab entries and (b) a GitHub Actions workflow YAML as alternatives. Cron times in SGT: `0 8 * * 2-6` (post-close digest, Tue–Sat SGT to match US Mon–Fri) and `0 21 * * 1-5` (pre-market briefing). Handle US DST: the 9PM run is 30 min pre-open Mar–Nov and 90 min pre-open Nov–Mar; the briefing header must state minutes-to-open dynamically.
- All API keys in a `.env` file, never hardcoded. Create `.env.example` documenting every key needed.
- SQLite database for historical storage (prices, signals fired, briefings generated, my trade journal) so the system can reference "what did I flag last week and what happened."
- Each run produces: (1) a Markdown briefing file saved to `/briefings/YYYY-MM-DD-{AM|PM}.md`, (2) a Telegram message via bot API (concise version, <4096 chars), and (3) optional email via SMTP. Make Telegram the primary delivery channel.

## Data Sources (free/cheap tier, no enterprise licenses)

Use these, with graceful degradation if any single source fails:

1. **Prices & technicals**: yfinance as baseline; Polygon.io or Finnhub if key present (better intraday/pre-market data).
2. **Fundamentals & analyst data**: Financial Modeling Prep (FMP) — earnings, revenue/EPS estimates vs actuals, analyst ratings changes, price target changes, valuation ratios (P/S, EV/EBITDA, FCF yield, Rule of 40 for SaaS names).
3. **News**: Finnhub company news + Google News RSS per ticker + general market RSS (Reuters markets, CNBC, Yahoo Finance). Deduplicate by headline similarity.
4. **Filings & insiders**: SEC EDGAR full-text API — 8-Ks, insider Form 4 clusters (flag 2+ insider buys within 14 days), 13F changes for a configurable list of tracked funds.
5. **Macro**: FRED API (10Y yield, 2s10s spread, DXY, CPI/PCE prints), plus an economic calendar (FMP or Finnhub) for FOMC / CPI / NFP / PCE / OPEX dates.
6. **Derivatives**: per-name IV rank, put/call ratio, and days-to-earnings (yfinance options chains as baseline). VIX spot, VIX9D, VX front/second month futures for term-structure state (contango/backwardation %).
7. **Short interest & borrow**: FMP or Finnhub short interest; flag names >15% SI or rising borrow fees.
8. **Crypto**: BTC, ETH spot + funding rates (Binance/Coinbase public endpoints) + BTC dominance.
9. **Futures**: Gold (GC), Silver (SI), Crude (CL) front-month prices, and weekly CFTC COT positioning (commercials vs managed money net positions) parsed from the CFTC public files.

Do NOT attempt to integrate Koyfin, TIKR, AlphaSense, FactSet, or Bloomberg — no accessible APIs. Instead, replicate their analytical value: FMP covers the Koyfin/TIKR fundamentals layer; EDGAR + news dedup covers the AlphaSense layer.

## Watchlist (config-driven, `watchlist.yaml`)

Structure: each ticker has `sector`, `tier` (core = full analysis every run; monitor = news + price alerts only), and optional `thesis` (one-line standing view that the briefing evaluates news against).

Seed it with these sectors and representative names, and leave it trivially editable:

- **Indices/ETFs**: SPY, QQQ, DIA, IWM
- **Volatility**: UVXY, VIX complex (^VIX, VIX9D)
- **Semiconductors**: NVDA, AMD, AVGO, TSM, MU, SMCI, ASML, SOXX/SOXL
- **AI / infra**: (leave slots; I'll add names — include CBRS/Cerebras and BE/Bloom Energy trackers)
- **SaaS / software**: CRM, NOW, DDOG, SNOW, MDB, NET, PLTR
- **Fintech**: SQ, PYPL, COIN, HOOD, SOFI
- **Healthcare / biotech**: XBI, LLY, NVO, ABVX (special handling: catalyst-driven, track trial/PDUFA dates)
- **Financials**: JPM, GS, XLF
- **Energy**: XLE, CL futures proxy (USO), SCO
- **Materials / miners**: GLD, SLV, GDX, SIL, ZSL
- **Industrials / defense**: XLI, LMT, RTX
- **Consumer discretionary**: AMZN, XLY, EXPE
- **Uranium / nuclear**: URA, CCJ, OKLO
- **Crypto**: BTC-USD, ETH-USD, MSTR, IBIT

## Analysis Modules (each is a separate Python module, composable)

### 1. Technical State Engine
For every core ticker compute and store: RSI(14) with overbought/oversold flags, Bollinger Bands (20,2) with band-touch/squeeze detection (BB width percentile <10% = squeeze flag), 200EMA and 50EMA with price position and slope, MACD state, 20-day relative strength vs SPY, ATR(14) for stop-distance suggestions, volume vs 20-day average, and distance from 52-week high/low. Output a compact "technical posture" line per ticker, e.g. `NVDA: above rising 200EMA, RSI 71 (overbought), BB upper touch, RS vs SPY +8% (20d), vol 1.4x avg`.

### 2. Fundamental Snapshot Engine
Per core ticker: next earnings date + days remaining (RED FLAG banner if <7 days), last quarter beat/miss, revenue growth trend (3 quarters), forward P/S vs sector median, FCF yield, net analyst rating changes and price target moves in last 24h, and any guidance revisions. For SaaS names add Rule of 40. For biotech (ABVX-type) replace with catalyst calendar: trial readouts, PDUFA dates, cash runway from last 10-Q.

### 3. News Synthesis Engine
Pull last-12h news per ticker + macro headlines, deduplicate, then use the Anthropic API (claude-sonnet, key from .env) to synthesize into: (a) 3-bullet market summary, (b) per-ticker one-liners ONLY for tickers with materially new information, (c) a "narrative shift" section flagging where the story changed vs the standing thesis in watchlist.yaml. Instruct the synthesis prompt to be skeptical, cite source names, distinguish confirmed facts from speculation, and explicitly say "no material news" rather than padding.

### 4. Volatility & Decay Monitor (standing edge module)
Every run: VIX term structure state (contango/backwardation, front-month roll yield annualized), UVXY decay estimate, and a dedicated **inverse/leveraged ETF decay scanner** covering ZSL, SCO, SOXL/SOXS, and any 2x/3x product on the watchlist. For each: 20-day realized volatility of the underlying, estimated daily rebalancing drag, and borrow availability/fee if shortable. Surface "decay short" candidates when underlying realized vol is elevated AND the product is in a high-drag regime — this is my standing edge (shorting inverse leveraged ETFs to harvest volatility decay + rebalancing drag without direct commodity exposure), so treat it as a first-class signal category, with borrow cost and squeeze risk always stated alongside.

### 5. Macro & Regime Dashboard
One block per briefing: SPY/QQQ vs 200DMA, % of S&P 500 above 200DMA (breadth), 2s10s spread, DXY trend, 10Y yield 5-day change, upcoming macro events within 7 days with dates in SGT, gold/silver with COT positioning summary (weekly), BTC funding rate state. Classify the regime into one of: risk-on / risk-off / chop / event-pending, with one sentence of reasoning.

### 6. Signal & Thesis Generator
Combine modules 1–5 into ranked ideas. Rules:
- A ticker only becomes an "idea" when at least TWO independent factor categories align (e.g. technical + news catalyst, or fundamental revision + relative strength). Single-indicator triggers (RSI alone, BB touch alone) are noted in the technical table but NEVER promoted to ideas.
- Every idea must state: direction (long/short), the specific thesis in one sentence, entry zone, invalidation level (derived from ATR or structure, not arbitrary %), 2:1 minimum reward/risk target, position size suggestion via the risk module, days-to-earnings, and a confidence tag (speculative / moderate / high-conviction) with the reason for the tag.
- Cap at 3 ideas per briefing. If nothing qualifies, output "No qualifying setups — flat is a position." verbatim.

### 7. Risk Gate & Portfolio Sync (build this FIRST, it is the most important module)
- Pull current positions from IBKR via `ib_insync` (TWS/Gateway API) or, fallback, a manually-maintained `positions.yaml`.
- Hard rules the briefing must check before surfacing any idea: max 5 concurrent open theses; no single position >10% of account NAV at entry; no new position in a name reporting earnings within 5 days unless explicitly tagged as an earnings play with defined-risk options structure; total options premium at risk <15% of NAV; flag any existing position down >20% from entry with a forced "reassess or exit" line.
- Weekly (Saturday 8AM run): portfolio review section — P&L by position, comparison against SPY benchmark, and a list of what the system flagged vs what I actually did (pulled from the trade journal table).
- Trade journal: a simple CLI command (`python journal.py add ...`) to log entries/exits with thesis, so the system learns my hit rate by signal category over time and reports it monthly.

### 8. Special Situations Tracker
Configurable list for non-standard theses I'm running: e.g. NAV arbitrage plays (SATS-type), lockup expiry dates (CBRS-type), leveraged single-stock ETF structural issues (deep-ITM problems in 2x products). Each entry has a thesis, key dates, and a kill condition; the briefing surfaces countdown alerts at T-14, T-7, T-3, T-1.

## Briefing Output Format (Markdown, both runs)

```
# {AM Post-Close | PM Pre-Market} Briefing — {date} SGT ({X} min to US open)
## 1. Regime & Macro (5 lines max)
## 2. Market Summary (3 bullets)
## 3. Portfolio Status & Risk Flags (from IBKR sync)
## 4. Ideas (max 3, or "No qualifying setups")
## 5. Volatility & Decay Watch
## 6. Watchlist Movers (>3% moves or news-flagged only — no full table spam)
## 7. Upcoming Catalysts (7-day window, SGT dates)
```
The Telegram version compresses this to sections 1, 3, 4, 5 only.

## Build Order & Quality Bar

1. Scaffold project structure + config + .env.example + SQLite schema.
2. Module 7 (risk gate + positions) first, then Module 1 (technicals), then 3 (news), then 5 (macro), then 2 (fundamentals), then 4 (decay), then 6 (ideas), then 8 (special situations).
3. Write a `--dry-run` mode that runs everything against 5 tickers and prints the briefing to stdout, so I can test without waiting for scheduled runs.
4. Every external API call: retry with backoff, timeout, and a per-source failure note in the briefing footer ("FMP unavailable this run") instead of crashing.
5. After building, run the dry-run yourself, show me the sample briefing, and list every API key I need to obtain with the signup URL and expected monthly cost.

## Explicit Non-Goals
- No auto-execution of trades. Ever.
- No backtesting engine in v1 (note where hooks would go).
- No scraping of Koyfin/TIKR/AlphaSense/Bloomberg.
- No padding briefings to look busy; brevity and "nothing to do today" are features.
