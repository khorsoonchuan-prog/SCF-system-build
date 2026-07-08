"""SEC EDGAR: recent 8-Ks, Form 4 insider clusters, 13F changes for tracked
funds. No API key needed — SEC requires a descriptive User-Agent."""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path

from ..config import DATA_DIR
from ..failures import note_failure
from ..http_client import request_json

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
_TICKER_CACHE = DATA_DIR / "company_tickers.json"
_CACHE_MAX_AGE = 7 * 86400  # refresh weekly


def _headers(settings) -> dict:
    ua = settings.edgar_user_agent or "SCF-Command research@example.com"
    return {"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}


def _ticker_to_cik(settings) -> dict[str, int]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _TICKER_CACHE.exists() and time.time() - _TICKER_CACHE.stat().st_mtime < _CACHE_MAX_AGE:
        try:
            return json.loads(_TICKER_CACHE.read_text())
        except json.JSONDecodeError:
            pass
    data = request_json(TICKER_MAP_URL, headers=_headers(settings), source="EDGAR:tickers")
    if not isinstance(data, dict):
        return {}
    mapping = {v["ticker"].upper(): int(v["cik_str"]) for v in data.values()}
    try:
        _TICKER_CACHE.write_text(json.dumps(mapping))
    except OSError:
        pass
    return mapping


def recent_filings(settings, symbol: str, forms: tuple[str, ...] = ("8-K", "4"),
                   days: int = 14) -> list[dict]:
    """Recent filings of the given form types for a ticker."""
    cik = _ticker_to_cik(settings).get(symbol.upper())
    if cik is None:
        return []
    data = request_json(SUBMISSIONS_URL.format(cik=cik), headers=_headers(settings),
                        source=f"EDGAR:{symbol}")
    if not data:
        return []
    try:
        recent = data["filings"]["recent"]
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        out = []
        for form, fdate, accno in zip(recent["form"], recent["filingDate"],
                                      recent["accessionNumber"]):
            if form in forms and fdate >= cutoff:
                out.append({"form": form, "date": fdate, "accession": accno})
        return out
    except (KeyError, TypeError) as e:
        note_failure(f"EDGAR:{symbol}", f"schema: {e}")
        return []


def insider_cluster(settings, symbol: str, days: int = 14, min_count: int = 2) -> dict | None:
    """Flag clusters of Form 4 activity (>= min_count filings within `days`).
    v1 counts Form 4 filings without parsing buy/sell direction — treat as an
    attention flag, verify direction manually."""
    form4s = [f for f in recent_filings(settings, symbol, forms=("4",), days=days)]
    if len(form4s) >= min_count:
        return {"count": len(form4s), "days": days,
                "latest": max(f["date"] for f in form4s)}
    return None


def eightk_flags(settings, symbol: str, days: int = 3) -> list[dict]:
    return recent_filings(settings, symbol, forms=("8-K",), days=days)


def tracked_funds_13f(settings, funds: list[dict]) -> list[dict]:
    """Latest 13F-HR filing date per tracked fund (from settings.yaml)."""
    out = []
    for fund in funds or []:
        cik = fund.get("cik")
        if not cik:
            continue
        data = request_json(SUBMISSIONS_URL.format(cik=int(cik)),
                            headers=_headers(settings),
                            source=f"EDGAR:13F:{fund.get('name', cik)}")
        if not data:
            continue
        try:
            recent = data["filings"]["recent"]
            for form, fdate in zip(recent["form"], recent["filingDate"]):
                if form.startswith("13F"):
                    out.append({"fund": fund.get("name", str(cik)),
                                "form": form, "date": fdate})
                    break
        except (KeyError, TypeError):
            continue
    return out
