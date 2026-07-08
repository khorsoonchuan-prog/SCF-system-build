"""Finnhub: company news, earnings calendar fallback. Free tier friendly."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from ..http_client import request_json

BASE = "https://finnhub.io/api/v1"


def _get(settings, path: str, **params):
    if not settings.finnhub_api_key:
        return None
    params["token"] = settings.finnhub_api_key
    return request_json(f"{BASE}{path}", params=params,
                        source=f"finnhub:{path.strip('/').split('/')[0]}")


def company_news(settings, symbol: str, hours: int = 12) -> list[dict]:
    frm = (date.today() - timedelta(days=2)).isoformat()
    data = _get(settings, "/company-news", symbol=symbol, **{"from": frm, "to": date.today().isoformat()})
    if not isinstance(data, list):
        return []
    cutoff = datetime.now(timezone.utc).timestamp() - hours * 3600
    out = []
    for item in data:
        if item.get("datetime", 0) >= cutoff and item.get("headline"):
            out.append({
                "headline": item["headline"],
                "source": item.get("source", "Finnhub"),
                "url": item.get("url", ""),
                "symbol": symbol,
            })
    return out[:10]


def earnings_calendar(settings, symbol: str) -> str | None:
    data = _get(settings, "/calendar/earnings",
                **{"from": date.today().isoformat(),
                   "to": (date.today() + timedelta(days=120)).isoformat(),
                   "symbol": symbol})
    if isinstance(data, dict):
        cal = data.get("earningsCalendar") or []
        if cal:
            return sorted(c.get("date", "") for c in cal if c.get("date"))[0] or None
    return None
