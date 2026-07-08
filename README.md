# SCF Command

Twice-daily market intelligence & decision-support system. Runs at **8:00 SGT**
(post-US-close digest, Tue–Sat) and **21:00 SGT** (pre-market briefing, Mon–Fri),
pulls news / fundamentals / technicals / derivatives data for a configurable
watchlist, and produces a structured briefing readable in 5 minutes — with
clearly-reasoned long/short theses, risk flags, and **"do nothing" as a
legitimate default**.

**It does not auto-trade. Ever.**

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # fill in keys (all optional, see table below)
cp positions.yaml.example positions.yaml   # set your NAV / positions
python run_briefing.py --dry-run           # 5 tickers, prints to stdout
```

A full run: `python run_briefing.py` (auto-detects AM/PM from the SGT clock;
force with `--run-type am|pm`). Output goes to `briefings/YYYY-MM-DD-{AM|PM}.md`,
Telegram (compressed to sections 1/3/4/5, <4096 chars), and optionally email.

## Scheduling

* **cron** — see `scheduling/crontab.txt`
* **GitHub Actions** — `.github/workflows/briefing.yml` (put keys in repo
  secrets; briefings upload as artifacts)

The 21:00 SGT run lands 30 min before the US open in summer (EDT) and 90 min
in winter (EST); the briefing header states minutes-to-open dynamically.

## Architecture

```
run_briefing.py            orchestrator (--dry-run, --run-type, --tickers)
journal.py                 trade journal CLI (add / list / stats)
watchlist.yaml             tickers: tier core|monitor, thesis, leverage tags
positions.yaml             manual portfolio (or IBKR via ib_insync)
settings.yaml              risk-gate & engine parameters
special_situations.yaml    Module 8 entries (key dates, kill conditions)
scf/
  datasources/             prices (yfinance + chart-API fallback), FMP,
                           Finnhub, Google News RSS, EDGAR, FRED, CFTC COT,
                           Binance/Coinbase/CoinGecko, yfinance options
  modules/
    risk_gate.py           M7 — built first; every idea passes hard rules
    technicals.py          M1 — RSI/BB/EMA/MACD/RS/ATR posture lines
    fundamentals.py        M2 — earnings, beats, growth, Rule of 40, ratings
    news_synthesis.py      M3 — Anthropic API synthesis + narrative shifts
    vol_decay.py           M4 — VIX term structure + leveraged-ETF decay scan
    macro_regime.py        M5 — regime: risk-on / risk-off / chop / event-pending
    ideas.py               M6 — ≥2 independent factors or no idea; max 3
    special_situations.py  M8 — countdown alerts T-14/7/3/1
  output/                  markdown briefing, Telegram, SMTP
data/scf.db                SQLite: prices, signals, ideas, briefings, journal
```

Every external call retries with backoff and a timeout; a failing source
becomes a footer note ("FMP unavailable this run"), never a crash. Price
history falls back yfinance → Yahoo chart API → last stored SQLite history.

## The rules that matter

* An idea requires **≥ 2 independent factor categories** aligned (technical
  composite, news catalyst, fundamental revision, decay regime). RSI alone or
  a band-touch alone never becomes an idea.
* Max 3 ideas per briefing; otherwise: *"No qualifying setups — flat is a position."*
* Risk gate (checked before anything is surfaced): max 5 open theses; no
  position >10% NAV; earnings-blackout 5 days unless a tagged defined-risk
  earnings play; options premium at risk <15% NAV; positions down >20% get a
  forced "reassess or exit" line.
* Decay shorts (ZSL/SCO/SOXL/SOXS/UVXY…) are a first-class signal category —
  always with borrow-cost / squeeze-risk caveats attached.

## Trade journal

```bash
python journal.py add buy NVDA --qty 50 --price 118.4 --thesis "AI capex" --category technical+news
python journal.py add sell NVDA --qty 50 --price 131.0 --pnl 630 --category technical+news
python journal.py stats        # hit rate by signal category
```

The Saturday 8:00 SGT run appends a weekly portfolio review: P&L by position,
SPY benchmark, what the system flagged vs what you actually did, and hit-rate
by category.

## API keys — where to get them & cost

| Key | Sign-up | Cost | Unlocks |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | https://console.anthropic.com/ | ~US$3–6/mo at 2 runs/day (sonnet) | News synthesis, narrative-shift detection |
| `FMP_API_KEY` | https://site.financialmodelingprep.com/developer/docs | Free 250 req/day; Starter US$22/mo | Earnings, estimates, ratings, ratios, econ calendar, short interest |
| `FRED_API_KEY` | https://fred.stlouisfed.org/docs/api/api_key.html | Free | 10Y, 2s10s, DXY, CPI/PCE |
| `TELEGRAM_BOT_TOKEN` / `CHAT_ID` | @BotFather / @userinfobot | Free | Primary delivery channel |
| `FINNHUB_API_KEY` | https://finnhub.io/ | Free 60 req/min | Company news, earnings-date fallback |
| `EDGAR_USER_AGENT` | none (set "Name email") | Free | 8-Ks, Form 4 clusters, 13F watch |
| `POLYGON_API_KEY` | https://polygon.io/ | Free EOD; US$29/mo intraday | Better pre-market quotes (optional) |
| SMTP creds | your provider | — | Email delivery (optional) |

No key at all still produces a briefing: prices, technicals, decay scan,
COT, crypto, EDGAR and raw headlines all work unkeyed.

## Non-goals (v1)

* **No auto-execution of trades.**
* No backtesting engine — hooks: `data/scf.db` already stores every signal,
  idea and price snapshot; a backtester would replay `signals`/`ideas` tables
  against `prices`.
* No Koyfin/TIKR/AlphaSense/Bloomberg scraping — FMP covers the fundamentals
  layer, EDGAR + deduped news covers the AlphaSense layer.
* Briefings are never padded to look busy. Brevity is a feature.

## Known v1 limitations

* Form 4 clusters are counted, not parsed for buy/sell direction — verify on
  EDGAR before treating as insider *buying*.
* IV rank is proxied by IV vs 20d realized vol (true IV percentile history
  needs a paid feed).
* Borrow fees/availability are **not** verified — decay-short candidates always
  say so.
* US market holidays are not modelled in minutes-to-open.
