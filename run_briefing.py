#!/usr/bin/env python3
"""SCF Command — main entrypoint.

Usage:
    python run_briefing.py                     # full run, auto AM/PM by SGT clock
    python run_briefing.py --run-type pm       # force PM pre-market briefing
    python run_briefing.py --dry-run           # 5 tickers, print to stdout, no delivery
    python run_briefing.py --dry-run --send    # dry-run but still deliver
    python run_briefing.py --tickers NVDA,ZSL  # override ticker set
"""

from __future__ import annotations

import argparse
import logging
import sys

from scf import db, failures
from scf.config import load_settings, load_watchlist
from scf.datasources import edgar, news, optionsdata, prices
from scf.modules import (fundamentals, ideas, macro_regime, news_synthesis,
                         risk_gate, special_situations, technicals, vol_decay)
from scf.output import briefing, emailer, telegram
from scf.utils.timeutil import infer_run_label, is_weekly_review, now_sgt

log = logging.getLogger("scf.run")

DRY_RUN_TICKERS = ["SPY", "NVDA", "ZSL", "UVXY", "BTC-USD"]
# always fetched: benchmarks + vol complex + decay underlyings
CONTEXT_SYMBOLS = ["SPY", "QQQ", "^VIX", "^VIX9D", "^VIX3M", "SOXX", "SLV", "USO"]


def _step(name: str, fn, default):
    """Run a module; a failure becomes a footer note, never a crash."""
    try:
        return fn()
    except Exception as e:
        log.exception("module %s failed", name)
        failures.note_failure(name, str(e))
        return default


def main() -> int:
    ap = argparse.ArgumentParser(description="SCF Command briefing runner")
    ap.add_argument("--dry-run", action="store_true",
                    help="5 tickers, print briefing to stdout, skip delivery")
    ap.add_argument("--send", action="store_true",
                    help="force delivery even in --dry-run")
    ap.add_argument("--run-type", choices=["am", "pm", "auto"], default="auto")
    ap.add_argument("--tickers", help="comma-separated override of the ticker set")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    failures.reset()
    db.init_db()

    now = now_sgt()
    run_label = args.run_type.upper() if args.run_type != "auto" else infer_run_label(now)
    settings = load_settings()
    watchlist = load_watchlist()

    if args.tickers:
        wanted = {s.strip().upper() for s in args.tickers.split(",")}
    elif args.dry_run:
        wanted = set(DRY_RUN_TICKERS)
    else:
        wanted = {t["symbol"] for t in watchlist}
    active = [t for t in watchlist if t["symbol"] in wanted]
    # ensure overrides not in watchlist still run as bare core tickers
    for sym in wanted - {t["symbol"] for t in active}:
        active.append({"symbol": sym, "sector": "adhoc", "tier": "core",
                       "tags": [], "thesis": ""})
    core = [t for t in active if t["tier"] == "core"]
    log.info("run=%s tickers=%d (core=%d)", run_label, len(active), len(core))

    # ---- prices (context symbols + everything active) ----
    symbols = sorted({t["symbol"] for t in active} | set(CONTEXT_SYMBOLS))
    histories = _step("prices", lambda: prices.get_histories(symbols), {})

    # ---- Module 7 first: portfolio & risk ----
    portfolio = _step("risk_gate", lambda: risk_gate.load_portfolio(settings),
                      risk_gate.Portfolio())
    last_prices = {s: float(df["Close"].iloc[-1]) for s, df in histories.items()}
    pf_flags = _step("portfolio_flags",
                     lambda: risk_gate.portfolio_flags(portfolio, last_prices, settings), [])

    # ---- Module 1: technicals (core only) ----
    core_hist = {t["symbol"]: histories[t["symbol"]] for t in core
                 if t["symbol"] in histories}
    if "SPY" in histories:
        core_hist.setdefault("SPY", histories["SPY"])
    tech = _step("technicals", lambda: technicals.analyze_all(core_hist), {})

    # ---- Module 4: vol & decay (needs full watchlist for leverage tags) ----
    decay = _step("vol_decay", lambda: vol_decay.scan(watchlist, histories, settings),
                  {"term_structure": None, "table": [], "candidates": []})

    # ---- Module 5: macro & regime ----
    macro = _step("macro", lambda: macro_regime.build(
        settings, histories, decay.get("term_structure")), {"regime": "chop",
                                                            "regime_reason": "macro module failed"})

    # ---- Module 3: news + synthesis ----
    hours = settings.param("news", "lookback_hours", default=12)
    market_items = _step("market_news", lambda: news.market_headlines(hours), [])
    ticker_items = {}
    for t in active:
        sym = t["symbol"]
        if sym.startswith("^"):
            continue
        items = _step(f"news:{sym}", lambda s=sym: news.ticker_news(settings, s, hours), [])
        if items:
            ticker_items[sym] = items
    theses = {t["symbol"]: t.get("thesis", "") for t in active}
    synth = _step("news_synthesis", lambda: news_synthesis.synthesize(
        settings, market_items, ticker_items, theses),
        {"market_summary": ["news unavailable"], "ticker_notes": {},
         "narrative_shifts": [], "engine": "failed"})
    news_flags = news_synthesis.news_bias(ticker_items, synth)

    # ---- Module 2: fundamentals (core, non-index, non-crypto) ----
    fund: dict = {}
    for t in core:
        sym = t["symbol"]
        if sym.startswith("^") or sym.endswith("-USD") or "index" in t.get("tags", []):
            continue
        fund[sym] = _step(f"fundamentals:{sym}",
                          lambda t=t: fundamentals.snapshot(settings, t),
                          {"symbol": sym, "available": False})

    # ---- filings: insider clusters on core single names ----
    insider_flags = {}
    if not args.dry_run or True:  # cheap; runs in dry-run too
        for t in core:
            sym = t["symbol"]
            if sym.startswith("^") or sym.endswith("-USD") or "index" in t.get("tags", []):
                continue
            flag = _step(f"edgar:{sym}",
                         lambda s=sym: edgar.insider_cluster(settings, s), None)
            if flag:
                insider_flags[sym] = flag
    funds_cfg = settings.param("tracked_funds", default=[]) or []
    filings_13f = _step("edgar_13f",
                        lambda: edgar.tracked_funds_13f(settings, funds_cfg), [])

    # ---- derivatives snapshot feeds technical table (core, optionable) ----
    for sym, tt in tech.items():
        if sym.startswith("^") or sym.endswith("-USD"):
            continue
        snap = _step(f"options:{sym}",
                     lambda s=sym: optionsdata.options_snapshot(s), None)
        if snap:
            tt["options"] = snap
            if snap.get("atm_iv"):
                tt["posture"] += f", IV {snap['atm_iv']:.0f}% (P/C {snap['put_call_oi']})"

    # ---- Module 6: ideas through the risk gate ----
    idea_list, rejected = _step("ideas", lambda: ideas.generate(
        active, tech, fund, news_flags, decay, macro.get("regime", "chop"),
        histories, portfolio, settings), ([], []))
    for i in idea_list:
        db.record_idea(run_label, i)
        db.record_signal(run_label, i["symbol"], "+".join(i["factors"]),
                         i["direction"], i["thesis"][:200])

    # ---- Module 8: special situations ----
    specials = _step("special_situations", special_situations.check, [])

    # ---- movers: >3% or news-flagged ----
    min_move = settings.param("movers", "min_abs_move_pct", default=3.0)
    movers = []
    for t in active:
        sym = t["symbol"]
        df = histories.get(sym)
        if df is None or len(df) < 2:
            continue
        move = prices.pct_move_1d(df)
        flagged = sym in news_flags
        if abs(move) >= min_move or flagged:
            movers.append({
                "symbol": sym, "move_1d": move,
                "note": news_flags.get(sym, {}).get("note", ""),
                "posture": tech.get(sym, {}).get("posture", ""),
            })
    movers.sort(key=lambda m: -abs(m["move_1d"]))

    # ---- weekly review (Saturday AM) ----
    weekly = None
    if is_weekly_review(now):
        spy_df = histories.get("SPY")
        spy_1w = (float(spy_df["Close"].iloc[-1] / spy_df["Close"].iloc[-6] - 1) * 100
                  if spy_df is not None and len(spy_df) > 6 else None)
        weekly = _step("weekly_review", lambda: risk_gate.weekly_review(
            portfolio, last_prices, spy_1w, db.journal_list(7),
            db.recent_ideas(7)), None)
        stats = db.journal_hit_rate(365)
        if weekly is not None and stats:
            weekly.append("- Hit rate by signal category (12m): "
                          + " · ".join(f"{k}: {v['win_rate']:.0f}% ({v['trades']} trades)"
                                       for k, v in stats.items()))

    # ---- render, save, deliver ----
    ctx = {
        "now": now, "run_label": run_label, "macro": macro,
        "news_synthesis": synth, "portfolio": portfolio,
        "portfolio_flags": pf_flags, "weekly_review": weekly,
        "ideas": idea_list, "rejected_ideas": rejected, "decay": decay,
        "movers": movers[:12], "fundamentals": fund,
        "special_situations": specials, "insider_flags": insider_flags,
        "filings_13f": filings_13f, "tech": tech,
    }
    md = briefing.build(ctx)

    sent = False
    if args.dry_run and not args.send:
        print(md)
        print("\n[dry-run] delivery skipped (use --send to deliver)", file=sys.stderr)
        path = briefing.save(md, run_label, now)
        print(f"[dry-run] briefing also saved to {path}", file=sys.stderr)
    else:
        path = briefing.save(md, run_label, now)
        log.info("briefing saved: %s", path)
        sent = telegram.send(settings, md)
        emailer.send(settings, f"SCF {run_label} briefing {now:%Y-%m-%d}", md)
        db.record_briefing(run_label, path, sent, failures.get_failures())
    return 0


if __name__ == "__main__":
    sys.exit(main())
