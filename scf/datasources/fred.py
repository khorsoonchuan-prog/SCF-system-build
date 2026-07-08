"""FRED macro series: 10Y yield, 2s10s spread, DXY, CPI/PCE prints."""

from __future__ import annotations

from datetime import date, timedelta

from ..http_client import request_json

BASE = "https://api.stlouisfed.org/fred/series/observations"

SERIES = {
    "ten_year": "DGS10",       # 10Y treasury yield
    "two_ten": "T10Y2Y",       # 10Y-2Y spread
    "dxy": "DTWEXBGS",         # broad dollar index (daily)
    "cpi": "CPIAUCSL",         # CPI (monthly)
    "pce": "PCEPI",            # PCE price index (monthly)
}


def get_series(settings, series_id: str, days: int = 180) -> list[tuple[str, float]]:
    if not settings.fred_api_key:
        return []
    data = request_json(BASE, params={
        "series_id": series_id,
        "api_key": settings.fred_api_key,
        "file_type": "json",
        "observation_start": (date.today() - timedelta(days=days)).isoformat(),
    }, source=f"FRED:{series_id}")
    if not data or "observations" not in data:
        return []
    out = []
    for o in data["observations"]:
        if o.get("value") not in (None, "", "."):
            try:
                out.append((o["date"], float(o["value"])))
            except ValueError:
                pass
    return out


def snapshot(settings) -> dict:
    """Latest values + 5-day changes for the macro dashboard."""
    out = {}
    for name, sid in SERIES.items():
        obs = get_series(settings, sid)
        if not obs:
            continue
        latest = obs[-1]
        entry = {"date": latest[0], "value": latest[1]}
        if len(obs) >= 6:
            entry["chg_5d"] = round(latest[1] - obs[-6][1], 3)
        if name in ("cpi", "pce") and len(obs) >= 13:
            entry["yoy_pct"] = round((latest[1] / obs[-13][1] - 1) * 100, 2)
        out[name] = entry
    return out
