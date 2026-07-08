"""Module 6 — Signal & thesis generator.

Combines the factor outputs of modules 1-5 into at most N ranked ideas.

Promotion rule: a ticker becomes an idea only when >= 2 INDEPENDENT factor
categories align (technical composite, news catalyst, fundamental revision,
decay regime). Single-indicator triggers stay in the technical table.

Every idea carries: direction, one-sentence thesis, entry zone, ATR-derived
invalidation, >= 2:1 target, risk-module position size, days-to-earnings and
a confidence tag with its reason. Ideas must then survive the risk gate.
"""

from __future__ import annotations

import pandas as pd

from . import risk_gate

NO_SETUPS = "No qualifying setups — flat is a position."


def generate(watchlist: list[dict], tech: dict[str, dict],
             fund: dict[str, dict], news_flags: dict[str, dict],
             decay: dict, regime: str, histories: dict[str, pd.DataFrame],
             portfolio, settings) -> tuple[list[dict], list[str]]:
    """Returns (ideas, rejected_notes)."""
    candidates = []
    decay_by_symbol = {c["symbol"]: c for c in decay.get("candidates", [])}
    tradeable = {t["symbol"]: t for t in watchlist
                 if "no_trade" not in t.get("tags", [])}

    for sym, t in tradeable.items():
        factors: list[tuple[str, int, str]] = []  # (category, direction, reason)

        tt = tech.get(sym)
        if tt and tt["bias"] != 0:
            factors.append(("technical", tt["bias"], tt["bias_reason"]))

        nf = news_flags.get(sym)
        if nf and nf.get("catalyst"):
            # news direction rides the technical/fundamental direction; a
            # narrative shift against the standing thesis is treated as bearish
            direction = -1 if nf.get("shift") else (tt["bias"] if tt and tt["bias"] else 1)
            factors.append(("news", direction, nf["note"][:140]))

        ff = fund.get(sym)
        if ff and ff.get("bias"):
            factors.append(("fundamental", ff["bias"], ff.get("bias_reason", "")))

        dc = decay_by_symbol.get(sym)
        if dc:
            factors.append(("decay", -1, dc["reason"]))

        if len(factors) < 2:
            continue

        # dominant direction must be shared by >= 2 categories
        for direction in (1, -1):
            aligned = [f for f in factors if f[1] == direction]
            if len(aligned) >= 2:
                candidates.append(_build_idea(sym, t, direction, aligned, tt,
                                              ff, dc, histories.get(sym)))
                break

    # rank: more aligned factors first, then |RS|
    candidates = [c for c in candidates if c is not None]
    candidates.sort(key=lambda c: (-len(c["factors"]),
                                   -abs(c.get("rs", 0))))

    max_ideas = settings.param("ideas", "max_per_briefing", default=3)
    ideas, rejected = [], []
    for idea in candidates:
        risk_gate.position_size(idea, portfolio, settings)
        ok, notes = risk_gate.vet_idea(idea, portfolio, settings)
        idea["risk_notes"] = notes
        if ok and len(ideas) < max_ideas:
            ideas.append(idea)
        elif not ok:
            rejected.append(f"{idea['symbol']} {idea['direction']}: {notes[0]}")
    return ideas, rejected


def _build_idea(sym: str, ticker: dict, direction: int, aligned: list,
                tt: dict | None, ff: dict | None, dc: dict | None,
                df: pd.DataFrame | None) -> dict | None:
    if tt is None or df is None or df.empty:
        return None
    px = tt["price"]
    atr = tt["atr"] or px * 0.02
    side = "long" if direction > 0 else "short"
    sgn = 1 if direction > 0 else -1

    # entry zone: around last close, half an ATR of leeway
    entry_low = round(px - 0.5 * atr, 2)
    entry_high = round(px + 0.5 * atr, 2)

    # invalidation from structure where nearby, else 1.5 ATR
    stop = px - sgn * 1.5 * atr
    recent = df.tail(20)
    if side == "long":
        swing = float(recent["Low"].min())
        if px * 0.90 < swing < px:
            stop = min(stop, swing * 0.995)
    else:
        swing = float(recent["High"].max())
        if px < swing < px * 1.10:
            stop = max(stop, swing * 1.005)
    stop = round(stop, 2)

    risk = abs(px - stop)
    target = round(px + sgn * 2.0 * risk, 2)  # 2:1 minimum

    n = len(aligned)
    if n >= 3:
        confidence, why = "high-conviction", f"{n} independent factor categories aligned"
    elif any(f[0] == "decay" for f in aligned):
        confidence, why = "moderate", "structural decay edge + confirming factor"
    elif tt["bias"] == direction:
        confidence, why = "moderate", "trend-aligned with second factor confirmation"
    else:
        confidence, why = "speculative", "counter-trend or news-led setup"

    thesis_bits = [f"{cat}: {reason}" for cat, _, reason in aligned]
    thesis = f"{'; '.join(thesis_bits)}"
    if dc and side == "short":
        thesis = dc["reason"]

    idea = {
        "symbol": sym, "direction": side,
        "thesis": thesis[:300],
        "entry_low": entry_low, "entry_high": entry_high,
        "invalidation": stop, "target": target,
        "reward_risk": round(abs(target - px) / risk, 1) if risk else None,
        "ref_price": px,
        "confidence": confidence, "confidence_reason": why,
        "factors": [f[0] for f in aligned],
        "days_to_earnings": (ff or {}).get("days_to_earnings"),
        "rs": tt.get("rs_vs_spy_20d", 0),
        "instrument": "stock",
        "caveat": dc["caveat"] if dc else None,
    }
    return idea
