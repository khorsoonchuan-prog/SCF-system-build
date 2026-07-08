"""Financial Modeling Prep: earnings, estimates vs actuals, analyst actions,
valuation ratios, economic calendar, short interest. All calls degrade to
None + footer note when unkeyed or failing."""

from __future__ import annotations

from datetime import date, timedelta

from ..failures import note_failure
from ..http_client import request_json

BASE_V3 = "https://financialmodelingprep.com/api/v3"
BASE_V4 = "https://financialmodelingprep.com/api/v4"


def _get(settings, path: str, base: str = BASE_V3, **params):
    if not settings.fmp_api_key:
        return None
    params["apikey"] = settings.fmp_api_key
    return request_json(f"{base}{path}", params=params, source=f"FMP:{path.split('/')[1]}")


def next_earnings(settings, symbol: str) -> str | None:
    """Next confirmed earnings date (YYYY-MM-DD) or None."""
    data = _get(settings, f"/earnings-calendar-confirmed", base=BASE_V4,
                **{"from": date.today().isoformat(),
                   "to": (date.today() + timedelta(days=120)).isoformat(),
                   "symbol": symbol})
    if isinstance(data, list) and data:
        return data[0].get("date")
    # fallback: historical/next via v3 earning_calendar per symbol
    data = _get(settings, f"/historical/earning_calendar/{symbol}", limit=8)
    if isinstance(data, list):
        today = date.today().isoformat()
        future = sorted(d["date"] for d in data if d.get("date", "") >= today)
        if future:
            return future[0]
    return None


def earnings_surprises(settings, symbol: str, limit: int = 4) -> list[dict]:
    data = _get(settings, f"/earnings-surprises/{symbol}")
    return data[:limit] if isinstance(data, list) else []


def revenue_growth(settings, symbol: str) -> list[dict]:
    """Last few quarters of revenue for trend (3-quarter view)."""
    data = _get(settings, f"/income-statement/{symbol}", period="quarter", limit=5)
    return data if isinstance(data, list) else []


def ratios_ttm(settings, symbol: str) -> dict:
    data = _get(settings, f"/ratios-ttm/{symbol}")
    return data[0] if isinstance(data, list) and data else {}


def key_metrics_ttm(settings, symbol: str) -> dict:
    data = _get(settings, f"/key-metrics-ttm/{symbol}")
    return data[0] if isinstance(data, list) and data else {}


def analyst_actions_24h(settings, symbol: str) -> list[dict]:
    """Rating/price-target changes in the last 24h."""
    out = []
    cutoff = (date.today() - timedelta(days=1)).isoformat()
    grades = _get(settings, f"/grade/{symbol}", limit=15)
    if isinstance(grades, list):
        out += [g for g in grades if g.get("date", "")[:10] >= cutoff]
    pts = _get(settings, "/price-target", base=BASE_V4, symbol=symbol)
    if isinstance(pts, list):
        out += [p for p in pts[:15] if p.get("publishedDate", "")[:10] >= cutoff]
    return out


def economic_calendar(settings, days: int = 7) -> list[dict]:
    data = _get(settings, "/economic_calendar",
                **{"from": date.today().isoformat(),
                   "to": (date.today() + timedelta(days=days)).isoformat()})
    if not isinstance(data, list):
        return []
    keep = ("CPI", "PCE", "FOMC", "Fed", "Nonfarm", "Non-Farm", "Unemployment",
            "GDP", "PPI", "Retail Sales", "ISM", "Interest Rate")
    us = [d for d in data if d.get("country") in ("US", "United States")
          and any(k.lower() in (d.get("event") or "").lower() for k in keep)]
    return us[:20]


def short_interest(settings, symbol: str) -> dict | None:
    data = _get(settings, "/short-interest", base=BASE_V4, symbol=symbol)
    if isinstance(data, list) and data:
        return data[0]
    return None
