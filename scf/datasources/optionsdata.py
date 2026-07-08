"""Per-name derivatives snapshot from yfinance options chains:
ATM IV, IV rank proxy, put/call open-interest ratio."""

from __future__ import annotations

import numpy as np

from ..failures import note_failure
from ..utils.indicators import realized_vol
from . import prices


def options_snapshot(symbol: str) -> dict | None:
    """Nearest-expiry chain stats. Returns None for unoptionable symbols."""
    try:
        import yfinance as yf
        tk = yf.Ticker(symbol)
        expiries = tk.options
        if not expiries:
            return None
        chain = tk.option_chain(expiries[0])
        calls, puts = chain.calls, chain.puts
        if calls.empty or puts.empty:
            return None
        spot = prices.latest_close(symbol)
        if not spot:
            return None
        # ATM IV: mean IV of the 3 strikes nearest spot, calls+puts
        def atm_iv(df):
            df = df.dropna(subset=["impliedVolatility"])
            if df.empty:
                return np.nan
            idx = (df["strike"] - spot).abs().nsmallest(3).index
            return float(df.loc[idx, "impliedVolatility"].mean())
        iv = np.nanmean([atm_iv(calls), atm_iv(puts)])
        pc_oi = float(puts["openInterest"].sum() / max(calls["openInterest"].sum(), 1))
        # IV rank proxy: IV vs 20d/60d realized vol band (true IV history needs a
        # paid feed; this flags rich/cheap vol adequately for a briefing)
        hist = prices.get_history(symbol)
        rv20 = realized_vol(hist["Close"], 20) if hist is not None else np.nan
        iv_premium = (iv / rv20 - 1) * 100 if rv20 and not np.isnan(rv20) else np.nan
        return {
            "expiry": expiries[0],
            "atm_iv": round(iv * 100, 1) if not np.isnan(iv) else None,
            "put_call_oi": round(pc_oi, 2),
            "rv20": round(rv20 * 100, 1) if not np.isnan(rv20) else None,
            "iv_vs_rv_pct": round(iv_premium, 0) if not np.isnan(iv_premium) else None,
        }
    except Exception as e:
        note_failure(f"options:{symbol}", str(e))
        return None
