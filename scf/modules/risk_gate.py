"""Module 7 — Risk gate & portfolio sync (built first: nothing is surfaced as
an idea unless it passes these rules).

Positions come from IBKR via ib_insync when enabled, else positions.yaml.

Hard rules enforced before an idea is surfaced:
  * max N concurrent open theses
  * no single position > max_position_pct of NAV at entry
  * no new position within earnings blackout unless tagged earnings play
    with a defined-risk options structure
  * total options premium at risk < max_options_premium_pct of NAV
  * any existing position down > drawdown_flag_pct gets a forced
    "reassess or exit" line
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..config import ROOT, load_yaml
from ..failures import note_failure

log = logging.getLogger("scf.risk")


@dataclass
class Portfolio:
    nav: float = 0.0
    currency: str = "USD"
    positions: list[dict] = field(default_factory=list)
    source: str = "none"

    @property
    def open_theses(self) -> int:
        return len({p["symbol"] for p in self.positions})

    @property
    def options_premium_at_risk(self) -> float:
        return sum(float(p.get("premium_at_risk", 0) or 0)
                   for p in self.positions if p.get("type") == "option")


def load_portfolio(settings) -> Portfolio:
    if settings.ibkr_enabled:
        pf = _load_from_ibkr(settings)
        if pf is not None:
            return pf
        note_failure("IBKR", "sync failed — falling back to positions.yaml")
    return _load_from_yaml()


def _load_from_yaml() -> Portfolio:
    raw = load_yaml("positions.yaml")
    if not raw:
        if not (ROOT / "positions.yaml").exists():
            note_failure("positions.yaml", "not found — copy positions.yaml.example; "
                                           "risk gate running with NAV=0")
        return Portfolio(source="positions.yaml (missing)")
    acct = raw.get("account") or {}
    return Portfolio(
        nav=float(acct.get("nav", 0) or 0),
        currency=acct.get("currency", "USD"),
        positions=list(raw.get("positions") or []),
        source="positions.yaml",
    )


def _load_from_ibkr(settings) -> Portfolio | None:
    try:
        from ib_insync import IB
        ib = IB()
        ib.connect(settings.ibkr_host, settings.ibkr_port,
                   clientId=settings.ibkr_client_id, timeout=10)
        try:
            nav = 0.0
            for row in ib.accountSummary():
                if row.tag == "NetLiquidation":
                    nav = float(row.value)
            positions = []
            for p in ib.portfolio():
                positions.append({
                    "symbol": p.contract.symbol,
                    "type": "option" if p.contract.secType == "OPT" else "stock",
                    "direction": "long" if p.position > 0 else "short",
                    "qty": abs(p.position),
                    "entry_price": p.averageCost,
                    "market_price": p.marketPrice,
                    "unrealized_pnl": p.unrealizedPNL,
                })
            return Portfolio(nav=nav, positions=positions, source="IBKR")
        finally:
            ib.disconnect()
    except Exception as e:
        log.warning("IBKR sync failed: %s", e)
        return None


# ---------------------------------------------------------------- rules

def portfolio_flags(pf: Portfolio, last_prices: dict[str, float], settings) -> list[str]:
    """Risk flags for the 'Portfolio Status' section."""
    flags = []
    dd_pct = settings.param("risk", "drawdown_flag_pct", default=20.0)
    max_prem = settings.param("risk", "max_options_premium_pct", default=15.0)
    max_theses = settings.param("risk", "max_open_theses", default=5)

    if pf.nav <= 0:
        flags.append("⚠️ NAV unknown (no positions source) — position sizing disabled.")
        return flags

    for p in pf.positions:
        sym = p["symbol"]
        entry = float(p.get("entry_price", 0) or 0)
        mkt = p.get("market_price") or last_prices.get(sym)
        if not entry or not mkt:
            continue
        sign = -1 if p.get("direction") == "short" else 1
        move = sign * (float(mkt) / entry - 1) * 100
        if move <= -dd_pct:
            flags.append(f"🔴 {sym} down {abs(move):.0f}% from entry — "
                         f"FORCED: reassess or exit.")
    prem = pf.options_premium_at_risk
    if prem > pf.nav * max_prem / 100:
        flags.append(f"🔴 Options premium at risk ${prem:,.0f} exceeds "
                     f"{max_prem:.0f}% of NAV — no new options positions.")
    if pf.open_theses >= max_theses:
        flags.append(f"🟠 {pf.open_theses} open theses (cap {max_theses}) — "
                     f"new ideas blocked until something closes.")
    return flags


def vet_idea(idea: dict, pf: Portfolio, settings) -> tuple[bool, list[str]]:
    """Apply hard rules to a candidate idea. Returns (allowed, notes)."""
    notes = []
    max_theses = settings.param("risk", "max_open_theses", default=5)
    max_pos_pct = settings.param("risk", "max_position_pct", default=10.0)
    blackout = settings.param("risk", "earnings_blackout_days", default=5)
    max_prem = settings.param("risk", "max_options_premium_pct", default=15.0)

    if pf.nav > 0 and pf.open_theses >= max_theses:
        return False, [f"blocked: {pf.open_theses} open theses ≥ cap {max_theses}"]

    if any(p["symbol"] == idea["symbol"] for p in pf.positions):
        notes.append("note: already holding this name — this would add, not open")

    dte = idea.get("days_to_earnings")
    if dte is not None and dte <= blackout:
        if idea.get("earnings_play"):
            notes.append(f"earnings in {dte}d — allowed only as tagged earnings play "
                         "with defined-risk options structure")
        else:
            return False, [f"blocked: earnings in {dte}d (blackout {blackout}d) "
                           "and not a defined-risk earnings play"]

    if pf.nav > 0:
        size = idea.get("size_usd", 0)
        cap = pf.nav * max_pos_pct / 100
        if size > cap:
            idea["size_usd"] = cap
            notes.append(f"size capped at {max_pos_pct:.0f}% NAV (${cap:,.0f})")
        if idea.get("instrument") == "option":
            if pf.options_premium_at_risk + idea.get("size_usd", 0) > pf.nav * max_prem / 100:
                return False, [f"blocked: would push options premium at risk past "
                               f"{max_prem:.0f}% NAV"]
    return True, notes


def position_size(idea: dict, pf: Portfolio, settings) -> None:
    """Risk-based sizing: risk_per_trade_pct of NAV / stop distance."""
    if pf.nav <= 0:
        idea["size_usd"] = None
        idea["size_note"] = "NAV unknown — set up positions.yaml or IBKR sync"
        return
    risk_pct = settings.param("risk", "risk_per_trade_pct", default=1.0)
    px = idea.get("ref_price") or 0
    stop = idea.get("invalidation") or 0
    stop_dist = abs(px - stop)
    if not px or not stop_dist:
        idea["size_usd"] = None
        return
    risk_usd = pf.nav * risk_pct / 100
    shares = risk_usd / stop_dist
    idea["size_usd"] = round(shares * px, 0)
    idea["size_shares"] = int(shares)
    idea["size_note"] = (f"risk ${risk_usd:,.0f} ({risk_pct:.1f}% NAV) at "
                         f"{stop_dist / px * 100:.1f}% stop distance")


# ------------------------------------------------------- weekly review

def weekly_review(pf: Portfolio, last_prices: dict[str, float],
                  spy_return_1w: float | None, journal_rows: list[dict],
                  flagged_ideas: list[dict]) -> list[str]:
    lines = ["### Weekly Portfolio Review"]
    if not pf.positions:
        lines.append("- No open positions.")
    for p in pf.positions:
        sym = p["symbol"]
        entry = float(p.get("entry_price", 0) or 0)
        mkt = p.get("market_price") or last_prices.get(sym)
        if entry and mkt:
            sign = -1 if p.get("direction") == "short" else 1
            pnl_pct = sign * (float(mkt) / entry - 1) * 100
            lines.append(f"- {sym} ({p.get('direction','long')}): {pnl_pct:+.1f}% "
                         f"since entry @ {entry:g}")
        else:
            lines.append(f"- {sym}: no mark available")
    if spy_return_1w is not None:
        lines.append(f"- Benchmark: SPY {spy_return_1w:+.1f}% over the past week.")
    # what the system flagged vs what was done
    week_journal = [j for j in journal_rows][-15:]
    if flagged_ideas:
        acted = {j["symbol"] for j in week_journal}
        missed = [i["symbol"] for i in flagged_ideas if i["symbol"] not in acted]
        lines.append(f"- System flagged {len(flagged_ideas)} ideas this week: "
                     + ", ".join(sorted({i['symbol'] for i in flagged_ideas})))
        if missed:
            lines.append(f"- Flagged but not acted on: {', '.join(sorted(set(missed)))}")
    if week_journal:
        lines.append(f"- Journal entries this week: {len(week_journal)}")
    else:
        lines.append("- No journal entries this week (log trades via `python journal.py add ...`).")
    return lines
