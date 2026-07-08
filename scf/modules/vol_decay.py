"""Module 4 — Volatility & decay monitor (standing edge module).

Every run:
  * VIX term structure state (spot vs VIX9D vs VIX3M) — contango /
    backwardation with an annualized roll-yield estimate
  * UVXY decay estimate
  * Inverse / leveraged ETF decay scanner: for each 2x/3x product on the
    watchlist compute 20d realized vol of the underlying and the estimated
    daily rebalancing drag; surface "decay short" candidates when the
    underlying is hot AND the product is high-drag. Borrow cost / squeeze
    risk is always stated alongside.

Rebalancing drag approximation for an L-leveraged daily-rebalanced product:
    drag_per_day ≈ (L² − L)/2 · σ_daily²
"""

from __future__ import annotations

import math

import pandas as pd

from ..utils.indicators import realized_vol


def vix_term_structure(histories: dict[str, pd.DataFrame]) -> dict | None:
    def last(sym):
        df = histories.get(sym)
        return float(df["Close"].iloc[-1]) if df is not None and not df.empty else None

    vix, vix9d, vix3m = last("^VIX"), last("^VIX9D"), last("^VIX3M")
    if vix is None:
        return None
    out = {"vix": vix, "vix9d": vix9d, "vix3m": vix3m}
    if vix3m:
        contango = (vix3m / vix - 1) * 100
        out["contango_pct"] = round(contango, 1)
        out["state"] = "contango" if contango > 0 else "backwardation"
        # roll yield a short-vol position harvests, annualized over the ~3m curve
        out["roll_yield_ann_pct"] = round(contango * (365 / 90), 1)
    if vix9d:
        out["front_kink_pct"] = round((vix / vix9d - 1) * 100, 1)
    return out


def leveraged_drag(underlying_close: pd.Series, leverage: float) -> dict:
    sigma_ann = realized_vol(underlying_close, 20)
    sigma_d = sigma_ann / math.sqrt(252) if not math.isnan(sigma_ann) else float("nan")
    drag_daily = ((leverage ** 2 - abs(leverage)) / 2) * (sigma_d ** 2)
    return {
        "underlying_vol_ann_pct": round(sigma_ann * 100, 1),
        "drag_daily_bps": round(drag_daily * 10000, 1),
        "drag_ann_pct": round(drag_daily * 252 * 100, 1),
    }


def scan(watchlist: list[dict], histories: dict[str, pd.DataFrame],
         settings) -> dict:
    hot_vol = settings.param("decay", "hot_vol_threshold", default=0.40)
    min_lev = settings.param("decay", "min_abs_leverage", default=2)

    term = vix_term_structure(histories)
    rows, candidates = [], []

    for t in watchlist:
        lev = t.get("leverage")
        und = t.get("underlying")
        if not lev or not und:
            continue
        und_df = histories.get(und.upper()) if not und.startswith("^") else histories.get(und)
        if und_df is None or und_df.empty:
            continue
        stats = leveraged_drag(und_df["Close"], float(lev))
        row = {"symbol": t["symbol"], "underlying": und, "leverage": lev, **stats}
        # UVXY special case: decay dominated by futures roll, not just rebalancing
        if t["symbol"] == "UVXY" and term and term.get("roll_yield_ann_pct"):
            row["roll_decay_ann_pct"] = round(
                term["roll_yield_ann_pct"] * abs(float(lev)), 1)
        rows.append(row)

        vol_ok = (stats["underlying_vol_ann_pct"] or 0) / 100 >= hot_vol
        lev_ok = abs(float(lev)) >= min_lev
        if vol_ok and lev_ok:
            candidates.append({
                "symbol": t["symbol"],
                "direction": "short",
                "reason": (f"{und} 20d realized vol "
                           f"{stats['underlying_vol_ann_pct']:.0f}% (hot) with "
                           f"{lev}x daily rebalance → est. drag "
                           f"{stats['drag_ann_pct']:.0f}%/yr"),
                "caveat": ("CHECK BORROW: fee/availability not verified by this system. "
                           "Hard-to-borrow or squeeze-prone names can gap against you; "
                           "size for a 2x adverse move."),
            })
        # UVXY: contango regime alone is a decay setup
        elif t["symbol"] == "UVXY" and term and term.get("state") == "contango" \
                and term.get("contango_pct", 0) > 5:
            candidates.append({
                "symbol": "UVXY",
                "direction": "short",
                "reason": (f"VIX term structure in {term['contango_pct']:.0f}% contango — "
                           f"roll decay ≈ {row.get('roll_decay_ann_pct', '?')}%/yr"),
                "caveat": ("Short vol carries tail risk: a vol spike can multiply UVXY. "
                           "Defined-risk structures (put spreads / long puts on UVXY) "
                           "preferred over naked shorts."),
            })
    return {"term_structure": term, "table": rows, "candidates": candidates}
