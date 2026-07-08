"""Crypto: BTC/ETH spot + funding rates (Binance, Coinbase fallback) and
BTC dominance (CoinGecko)."""

from __future__ import annotations

from ..http_client import request_json


def spot(symbol: str = "BTC") -> dict | None:
    """24h ticker via Binance; Coinbase spot fallback."""
    data = request_json(
        "https://api.binance.com/api/v3/ticker/24hr",
        params={"symbol": f"{symbol}USDT"}, source="binance:spot")
    if data and data.get("lastPrice"):
        return {"price": float(data["lastPrice"]),
                "change_pct": float(data.get("priceChangePercent", 0)),
                "src": "binance"}
    data = request_json(
        f"https://api.coinbase.com/v2/prices/{symbol}-USD/spot",
        source="coinbase:spot")
    if data and data.get("data", {}).get("amount"):
        return {"price": float(data["data"]["amount"]), "change_pct": None,
                "src": "coinbase"}
    return None


def funding_rate(symbol: str = "BTC") -> float | None:
    """Latest perp funding rate (8h) from Binance futures, as a decimal."""
    data = request_json(
        "https://fapi.binance.com/fapi/v1/premiumIndex",
        params={"symbol": f"{symbol}USDT"}, source="binance:funding")
    if data and data.get("lastFundingRate") is not None:
        try:
            return float(data["lastFundingRate"])
        except (TypeError, ValueError):
            return None
    return None


def btc_dominance() -> float | None:
    data = request_json("https://api.coingecko.com/api/v3/global",
                        source="coingecko:global")
    try:
        return float(data["data"]["market_cap_percentage"]["btc"])
    except (TypeError, KeyError, ValueError):
        return None
