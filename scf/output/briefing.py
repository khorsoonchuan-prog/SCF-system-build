"""Markdown briefing renderer (full version, saved to briefings/)."""

from __future__ import annotations

from ..config import BRIEFINGS_DIR
from ..failures import get_failures
from ..modules.ideas import NO_SETUPS
from ..utils.timeutil import briefing_filename, minutes_to_open, now_sgt


def _fmt_idea(i: dict, n: int) -> list[str]:
    lines = [f"### {n}. {i['direction'].upper()} {i['symbol']} — {i['confidence']}"]
    lines.append(f"- **Thesis:** {i['thesis']}")
    lines.append(f"- **Entry zone:** {i['entry_low']} – {i['entry_high']} "
                 f"(last {i['ref_price']})")
    lines.append(f"- **Invalidation:** {i['invalidation']} "
                 f"| **Target:** {i['target']} (R:R {i.get('reward_risk', '?')}:1)")
    if i.get("size_usd"):
        lines.append(f"- **Size suggestion:** ~${i['size_usd']:,.0f} "
                     f"({i.get('size_shares', '?')} sh) — {i.get('size_note', '')}")
    elif i.get("size_note"):
        lines.append(f"- **Size:** {i['size_note']}")
    dte = i.get("days_to_earnings")
    lines.append(f"- **Days to earnings:** {dte if dte is not None else 'n/a'}"
                 + (" ⚠️ INSIDE BLACKOUT" if dte is not None and dte <= 5 else ""))
    lines.append(f"- **Confidence:** {i['confidence']} — {i['confidence_reason']} "
                 f"(factors: {', '.join(i['factors'])})")
    for note in i.get("risk_notes", []):
        lines.append(f"- ⚠️ {note}")
    if i.get("caveat"):
        lines.append(f"- 🧨 {i['caveat']}")
    return lines


def build(ctx: dict) -> str:
    now = ctx.get("now") or now_sgt()
    run_label = ctx["run_label"]
    mto = minutes_to_open(now)
    title = "AM Post-Close" if run_label == "AM" else "PM Pre-Market"
    L: list[str] = []
    L.append(f"# {title} Briefing — {now:%Y-%m-%d %H:%M} SGT "
             f"({mto} min to US open)")
    L.append("")

    # 1. Regime & Macro (5 lines max)
    m = ctx.get("macro") or {}
    L.append("## 1. Regime & Macro")
    L.append(f"**Regime: {m.get('regime', '?').upper()}** — {m.get('regime_reason', '')}")
    macro_lines = []
    if m.get("spy"):
        s, q = m["spy"], m.get("qqq")
        line = f"SPY {s['price']:.0f} ({s['pct']:+.1f}% vs 200DMA)"
        if q:
            line += f" · QQQ {q['price']:.0f} ({q['pct']:+.1f}%)"
        macro_lines.append(line)
    fr = m.get("fred", {})
    if fr.get("ten_year"):
        line = f"10Y {fr['ten_year']['value']:.2f}%"
        if fr["ten_year"].get("chg_5d") is not None:
            line += f" ({fr['ten_year']['chg_5d']:+.2f} 5d)"
        if fr.get("two_ten"):
            line += f" · 2s10s {fr['two_ten']['value']:+.2f}"
        if fr.get("dxy"):
            line += f" · DXY {fr['dxy']['value']:.1f}"
        macro_lines.append(line)
    vt = ctx.get("decay", {}).get("term_structure")
    if vt:
        line = f"VIX {vt['vix']:.1f}"
        if vt.get("state"):
            line += f" · term structure {vt['state']} {vt.get('contango_pct', 0):+.1f}%"
        macro_lines.append(line)
    cr = m.get("crypto", {})
    if cr.get("btc"):
        line = f"BTC ${cr['btc']['price']:,.0f}"
        if cr.get("btc_funding_8h_pct") is not None:
            line += f" · funding {cr['btc_funding_8h_pct']:+.3f}%/8h"
        if cr.get("btc_dominance"):
            line += f" · dominance {cr['btc_dominance']:.1f}%"
        macro_lines.append(line)
    cot = m.get("cot", {})
    if cot:
        bits = [f"{k}: comm {v['commercials_net']:+,} / MM {v['managed_money_net']:+,}"
                for k, v in cot.items()]
        macro_lines.append("COT (wk): " + " · ".join(bits))
    L += [f"- {x}" for x in macro_lines[:4]]
    L.append("")

    # 2. Market Summary
    L.append("## 2. Market Summary")
    synth = ctx.get("news_synthesis", {})
    for b in (synth.get("market_summary") or ["no material news"])[:3]:
        L.append(f"- {b}")
    for shift in synth.get("narrative_shifts") or []:
        L.append(f"- 🔄 **Narrative shift:** {shift}")
    L.append("")

    # 3. Portfolio Status & Risk Flags
    L.append("## 3. Portfolio Status & Risk Flags")
    pf = ctx["portfolio"]
    L.append(f"Source: {pf.source} · NAV ${pf.nav:,.0f} · "
             f"{pf.open_theses} open theses · options premium at risk "
             f"${pf.options_premium_at_risk:,.0f}")
    flags = ctx.get("portfolio_flags") or []
    L += [f"- {f}" for f in flags] if flags else ["- No risk flags."]
    if ctx.get("weekly_review"):
        L.append("")
        L += ctx["weekly_review"]
    L.append("")

    # 4. Ideas
    L.append("## 4. Ideas")
    ideas = ctx.get("ideas") or []
    if not ideas:
        L.append(NO_SETUPS)
    else:
        for n, i in enumerate(ideas, 1):
            L += _fmt_idea(i, n)
            L.append("")
    if ctx.get("rejected_ideas"):
        L.append("<details><summary>Risk-gate rejections</summary>")
        L.append("")
        L += [f"- {r}" for r in ctx["rejected_ideas"]]
        L.append("</details>")
    L.append("")

    # 5. Volatility & Decay Watch
    L.append("## 5. Volatility & Decay Watch")
    d = ctx.get("decay") or {}
    if vt:
        roll = vt.get("roll_yield_ann_pct")
        v9 = f"{vt['vix9d']:.1f}" if vt.get("vix9d") else "?"
        v3m = f"{vt['vix3m']:.1f}" if vt.get("vix3m") else "?"
        L.append(f"- VIX {vt['vix']:.1f} / 9D {v9} / 3M {v3m} — "
                 f"**{vt.get('state', '?')}**"
                 + (f", roll yield ≈ {roll:+.0f}%/yr" if roll is not None else ""))
    for row in d.get("table") or []:
        L.append(f"- {row['symbol']} ({row['leverage']}x {row['underlying']}): "
                 f"underlying vol {row['underlying_vol_ann_pct']:.0f}%, "
                 f"rebalance drag ≈ {row['drag_daily_bps']:.1f} bps/day "
                 f"({row['drag_ann_pct']:.0f}%/yr)"
                 + (f", roll decay ≈ {row['roll_decay_ann_pct']:.0f}%/yr"
                    if row.get("roll_decay_ann_pct") else ""))
    cands = d.get("candidates") or []
    if cands:
        L.append("")
        L.append("**Decay-short candidates (standing edge):**")
        for c in cands:
            L.append(f"- SHORT {c['symbol']}: {c['reason']}")
            L.append(f"  - {c['caveat']}")
    L.append("")

    # 6. Watchlist Movers
    L.append("## 6. Watchlist Movers")
    movers = ctx.get("movers") or []
    if not movers:
        L.append("- Nothing moved >3% and nothing news-flagged. Good.")
    for mv in movers:
        L.append(f"- **{mv['symbol']}** {mv['move_1d']:+.1f}%"
                 + (f" — {mv['note']}" if mv.get("note") else "")
                 + (f" · {mv['posture']}" if mv.get("posture") else ""))
    L.append("")

    # 7. Upcoming Catalysts
    L.append("## 7. Upcoming Catalysts (7 days, SGT)")
    cats = []
    for e in (m.get("events") or [])[:8]:
        cats.append(f"- 🏛 {e['when']}: {e['event']}")
    for sym, f in (ctx.get("fundamentals") or {}).items():
        dte = f.get("days_to_earnings")
        if dte is not None and 0 <= dte <= 7:
            flag = " 🚨" if f.get("earnings_red_flag") else ""
            cats.append(f"- 📊 {sym} earnings {f.get('next_earnings')} (T-{dte}){flag}")
    for sit in ctx.get("special_situations") or []:
        for a in sit["alerts"]:
            cats.append(f"- ⏳ {sit['name']} — {a['label'] or a['date']} T-{a['days']} "
                        f"(kill: {sit['kill_condition']})")
    for f13 in ctx.get("filings_13f") or []:
        cats.append(f"- 🗂 {f13['fund']} filed {f13['form']} on {f13['date']}")
    L += cats if cats else ["- No catalysts inside the window."]
    L.append("")

    # insider clusters / 8-K flags
    insider = ctx.get("insider_flags") or {}
    if insider:
        L.append("### Filings watch")
        for sym, info in insider.items():
            L.append(f"- {sym}: {info['count']} Form 4 filings in {info['days']}d "
                     f"(latest {info['latest']}) — verify buy/sell direction on EDGAR")
        L.append("")

    # footer
    failures = get_failures()
    L.append("---")
    if failures:
        L.append("**Source issues this run:** "
                 + " · ".join(f"{k} unavailable ({v})" for k, v in sorted(failures.items())))
    else:
        L.append("All data sources OK this run.")
    engine = synth.get("engine", "")
    if engine:
        L.append(f"*News synthesis: {engine}. Decision support only — no auto-execution, ever.*")
    return "\n".join(L)


def save(markdown: str, run_label: str, now=None) -> str:
    BRIEFINGS_DIR.mkdir(parents=True, exist_ok=True)
    path = BRIEFINGS_DIR / briefing_filename(run_label, now)
    path.write_text(markdown)
    return str(path)
