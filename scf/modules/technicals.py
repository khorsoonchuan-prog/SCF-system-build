"""Module 1 — Technical state engine.

Per core ticker: RSI(14), Bollinger (20,2) + squeeze, 50/200 EMA position &
slope, MACD state, 20d RS vs SPY, ATR(14), volume vs 20d avg, distance from
52w high/low — condensed into a one-line "technical posture".

Single-indicator observations stay in the technical table; only the composite
`bias` (trend + confirmation) is eligible to feed the idea engine.
"""

from __future__ import annotations

import pandas as pd

from ..utils import indicators as ta


def analyze(symbol: str, df: pd.DataFrame, spy_df: pd.DataFrame | None) -> dict | None:
    if df is None or len(df) < 60:
        return None
    close = df["Close"]
    px = float(close.iloc[-1])

    rsi = float(ta.rsi(close).iloc[-1])
    mid, upper, lower, width = ta.bollinger(close)
    bb_pct = ta.bb_width_percentile(width)
    squeeze = bb_pct < 10
    upper_touch = px >= float(upper.iloc[-1]) if not pd.isna(upper.iloc[-1]) else False
    lower_touch = px <= float(lower.iloc[-1]) if not pd.isna(lower.iloc[-1]) else False

    ema50 = ta.ema(close, 50)
    ema200 = ta.ema(close, 200)
    above200 = px > float(ema200.iloc[-1])
    above50 = px > float(ema50.iloc[-1])
    slope200 = ta.slope_pct(ema200, 20)
    slope50 = ta.slope_pct(ema50, 10)

    macd_line, signal_line, hist = ta.macd(close)
    macd_state = "bullish" if hist.iloc[-1] > 0 else "bearish"
    macd_cross = (hist.iloc[-1] > 0) != (hist.iloc[-2] > 0) if len(hist) > 2 else False

    rs20 = (ta.relative_strength(close, spy_df["Close"], 20)
            if spy_df is not None and symbol != "SPY" else 0.0)

    atr14 = float(ta.atr(df).iloc[-1]) if len(df) > 20 else px * 0.02
    vol20 = df["Volume"].rolling(20).mean().iloc[-1]
    vol_ratio = float(df["Volume"].iloc[-1] / vol20) if vol20 else 1.0

    yr = df.tail(252)
    hi52, lo52 = float(yr["High"].max()), float(yr["Low"].min())
    from_hi = (px / hi52 - 1) * 100
    from_lo = (px / lo52 - 1) * 100

    move_1d = float((close.iloc[-1] / close.iloc[-2] - 1) * 100) if len(close) > 1 else 0.0

    # composite bias for the idea engine: trend + at least one confirmation
    bias, reason = 0, ""
    if above200 and slope200 > 0 and (rs20 > 3 or (macd_state == "bullish" and above50)):
        bias, reason = 1, "above rising 200EMA with momentum/RS confirmation"
    elif not above200 and slope200 < 0 and (rs20 < -3 or (macd_state == "bearish" and not above50)):
        bias, reason = -1, "below falling 200EMA with momentum/RS confirmation"

    notes = []
    if rsi >= 70:
        notes.append(f"RSI {rsi:.0f} (overbought)")
    elif rsi <= 30:
        notes.append(f"RSI {rsi:.0f} (oversold)")
    if squeeze:
        notes.append(f"BB squeeze (width {bb_pct:.0f}th pct)")
    if upper_touch:
        notes.append("BB upper touch")
    if lower_touch:
        notes.append("BB lower touch")
    if macd_cross:
        notes.append(f"MACD {macd_state} cross")

    posture = (
        f"{'above' if above200 else 'below'} "
        f"{'rising' if slope200 > 0 else 'falling'} 200EMA, "
        f"RSI {rsi:.0f}"
        f"{' (overbought)' if rsi >= 70 else ' (oversold)' if rsi <= 30 else ''}, "
        f"RS vs SPY {rs20:+.1f}% (20d), vol {vol_ratio:.1f}x avg, "
        f"{from_hi:+.0f}% from 52w high"
    )
    if squeeze:
        posture += ", BB SQUEEZE"
    elif upper_touch:
        posture += ", BB upper touch"
    elif lower_touch:
        posture += ", BB lower touch"

    return {
        "symbol": symbol, "price": round(px, 2), "move_1d": round(move_1d, 2),
        "rsi": round(rsi, 1), "squeeze": squeeze,
        "bb_width_pct": round(bb_pct, 0),
        "above_200ema": above200, "slope_200": round(slope200, 2),
        "above_50ema": above50, "slope_50": round(slope50, 2),
        "macd_state": macd_state, "macd_cross": macd_cross,
        "rs_vs_spy_20d": round(rs20, 1), "atr": round(atr14, 2),
        "vol_ratio": round(vol_ratio, 2),
        "pct_from_52w_high": round(from_hi, 1), "pct_from_52w_low": round(from_lo, 1),
        "bias": bias, "bias_reason": reason,
        "single_indicator_notes": notes,
        "posture": posture,
    }


def analyze_all(histories: dict[str, pd.DataFrame]) -> dict[str, dict]:
    spy = histories.get("SPY")
    out = {}
    for sym, df in histories.items():
        res = analyze(sym, df, spy)
        if res:
            out[sym] = res
    return out
