"""Price history: yfinance baseline, Polygon/Finnhub quote upgrade if keyed.

Histories are persisted to SQLite so past runs can be referenced even when a
source is down.
"""

from __future__ import annotations

import logging

import pandas as pd

from .. import db
from ..failures import note_failure
from ..http_client import request_json

log = logging.getLogger("scf.prices")

_CACHE: dict[str, pd.DataFrame] = {}


def get_history(symbol: str, period: str = "1y") -> pd.DataFrame | None:
    """Daily OHLCV via yfinance. Returns None (and notes failure) on error."""
    if symbol in _CACHE:
        return _CACHE[symbol]
    df = None
    try:
        import yfinance as yf
        raw = yf.Ticker(symbol).history(period=period, auto_adjust=True)
        if raw is not None and not raw.empty:
            df = raw[["Open", "High", "Low", "Close", "Volume"]].copy()
            df.index = pd.to_datetime(df.index).tz_localize(None)
    except Exception as e:
        log.debug("yfinance failed for %s: %s", symbol, e)
    if df is None:
        df = _yahoo_chart(symbol, period)  # plain-HTTP fallback
    if df is None:
        note_failure(f"prices:{symbol}", "yfinance and chart API both failed")
        return _load_from_db(symbol)
    _CACHE[symbol] = df
    try:
        db.save_prices(symbol, df.tail(30))
    except Exception as e:  # storage must never kill a run
        log.warning("db save failed for %s: %s", symbol, e)
    return df


def _yahoo_chart(symbol: str, period: str = "1y") -> pd.DataFrame | None:
    """Fallback when the yfinance scraper breaks: Yahoo's public chart API
    via plain requests (no cookie/crumb dance)."""
    data = request_json(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"range": period, "interval": "1d"},
        headers={"User-Agent": "Mozilla/5.0"},
        source=f"yahoo-chart:{symbol}")
    try:
        result = data["chart"]["result"][0]
        quote = result["indicators"]["quote"][0]
        idx = pd.to_datetime(result["timestamp"], unit="s").normalize()
        df = pd.DataFrame({
            "Open": quote["open"], "High": quote["high"], "Low": quote["low"],
            "Close": quote["close"], "Volume": quote["volume"],
        }, index=idx).dropna(subset=["Close"])
        return df if not df.empty else None
    except (TypeError, KeyError, IndexError):
        return None


def _load_from_db(symbol: str) -> pd.DataFrame | None:
    """Fallback: last stored history so a yfinance outage degrades gracefully."""
    try:
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT date, open, high, low, close, volume FROM prices "
                "WHERE symbol=? ORDER BY date", (symbol,)).fetchall()
        if not rows:
            return None
        df = pd.DataFrame(rows, columns=["date", "Open", "High", "Low", "Close", "Volume"])
        df["date"] = pd.to_datetime(df["date"])
        return df.set_index("date")
    except Exception:
        return None


def get_histories(symbols: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
    out = {}
    for sym in symbols:
        df = get_history(sym, period)
        if df is not None and not df.empty:
            out[sym] = df
    return out


def latest_close(symbol: str) -> float | None:
    df = get_history(symbol)
    if df is None or df.empty:
        return None
    return float(df["Close"].iloc[-1])


def pct_move_1d(df: pd.DataFrame) -> float:
    if df is None or len(df) < 2:
        return 0.0
    return float((df["Close"].iloc[-1] / df["Close"].iloc[-2] - 1) * 100)


def premarket_quote(symbol: str, settings) -> dict | None:
    """Real-time/pre-market quote via Finnhub (or Polygon) when keyed.
    yfinance daily bars remain the baseline."""
    if settings.finnhub_api_key:
        data = request_json(
            "https://finnhub.io/api/v1/quote",
            params={"symbol": symbol, "token": settings.finnhub_api_key},
            source="finnhub:quote")
        if data and data.get("c"):
            return {"price": data["c"], "change_pct": data.get("dp"), "src": "finnhub"}
    if settings.polygon_api_key:
        data = request_json(
            f"https://api.polygon.io/v2/aggs/ticker/{symbol}/prev",
            params={"apiKey": settings.polygon_api_key},
            source="polygon:prev")
        if data and data.get("results"):
            r = data["results"][0]
            return {"price": r.get("c"), "change_pct": None, "src": "polygon"}
    return None
