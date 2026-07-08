"""Pure-pandas technical indicators (no TA-lib dependency)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # pure uptrend (no losses) => RSI 100; flat => 50
    out[(avg_loss == 0) & (avg_gain > 0)] = 100.0
    out[(avg_loss == 0) & (avg_gain == 0)] = 50.0
    return out.fillna(50.0)


def ema(close: pd.Series, period: int) -> pd.Series:
    return close.ewm(span=period, adjust=False).mean()


def bollinger(close: pd.Series, period: int = 20, num_std: float = 2.0):
    mid = close.rolling(period).mean()
    std = close.rolling(period).std(ddof=0)
    upper = mid + num_std * std
    lower = mid - num_std * std
    width = (upper - lower) / mid
    return mid, upper, lower, width


def bb_width_percentile(width: pd.Series, lookback: int = 252) -> float:
    """Percentile (0-100) of the latest BB width vs its own history."""
    w = width.dropna().tail(lookback)
    if len(w) < 30:
        return 50.0
    latest = w.iloc[-1]
    return float(100.0 * (w < latest).mean())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["High"], df["Low"], df["Close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period).mean()


def realized_vol(close: pd.Series, period: int = 20) -> float:
    """Annualized realized volatility of daily log returns."""
    rets = np.log(close / close.shift(1)).dropna().tail(period)
    if len(rets) < 5:
        return float("nan")
    return float(rets.std(ddof=0) * np.sqrt(252))


def relative_strength(close: pd.Series, benchmark: pd.Series, period: int = 20) -> float:
    """% return of `close` minus % return of `benchmark` over `period` days."""
    if len(close) <= period or len(benchmark) <= period:
        return 0.0
    r1 = close.iloc[-1] / close.iloc[-1 - period] - 1
    r2 = benchmark.iloc[-1] / benchmark.iloc[-1 - period] - 1
    return float((r1 - r2) * 100)


def slope_pct(series: pd.Series, period: int = 20) -> float:
    """% change of a (smoothed) series over `period` bars — cheap trend slope."""
    s = series.dropna()
    if len(s) <= period or s.iloc[-1 - period] == 0:
        return 0.0
    return float((s.iloc[-1] / s.iloc[-1 - period] - 1) * 100)
