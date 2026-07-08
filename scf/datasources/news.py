"""News: Google News RSS per ticker + general market RSS + Finnhub company
news, deduplicated by headline similarity."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime

import feedparser

from ..http_client import request_text
from . import finnhub

MARKET_FEEDS = [
    ("CNBC Markets", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex"),
    ("Reuters Business (via Google)",
     "https://news.google.com/rss/search?q=markets+when:1d+source:reuters&hl=en-US&gl=US&ceid=US:en"),
]


def _parse_feed(url: str, source_name: str, hours: int) -> list[dict]:
    text = request_text(url, source=f"rss:{source_name}")
    if not text:
        return []
    parsed = feedparser.parse(text)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for e in parsed.entries:
        ts = None
        for key in ("published", "updated"):
            if getattr(e, key, None):
                try:
                    ts = parsedate_to_datetime(getattr(e, key))
                    break
                except (TypeError, ValueError):
                    pass
        if ts is not None and ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts is not None and ts < cutoff:
            continue
        title = getattr(e, "title", "").strip()
        if title:
            src = source_name
            if getattr(e, "source", None) and getattr(e.source, "title", None):
                src = e.source.title
            out.append({"headline": title, "source": src,
                        "url": getattr(e, "link", "")})
    return out


def google_news_for_ticker(symbol: str, hours: int = 12) -> list[dict]:
    q = symbol.replace("-USD", "").replace("^", "")
    url = (f"https://news.google.com/rss/search?q=%22{q}%22+stock+when:1d"
           "&hl=en-US&gl=US&ceid=US:en")
    items = _parse_feed(url, f"GoogleNews:{symbol}", hours)
    for it in items:
        it["symbol"] = symbol
    return items


def market_headlines(hours: int = 12) -> list[dict]:
    items = []
    for name, url in MARKET_FEEDS:
        items += _parse_feed(url, name, hours)
    return dedupe(items)


def ticker_news(settings, symbol: str, hours: int = 12, limit: int = 6) -> list[dict]:
    items = google_news_for_ticker(symbol, hours)
    items += finnhub.company_news(settings, symbol.replace("-USD", ""), hours)
    return dedupe(items)[:limit]


_norm_re = re.compile(r"[^a-z0-9 ]+")


def _norm(h: str) -> str:
    return _norm_re.sub("", h.lower()).strip()


def dedupe(items: list[dict], threshold: float = 0.78) -> list[dict]:
    """Drop near-duplicate headlines (same story from multiple outlets)."""
    kept: list[dict] = []
    for item in items:
        n = _norm(item["headline"])
        if not n:
            continue
        dup = any(SequenceMatcher(None, n, _norm(k["headline"])).ratio() >= threshold
                  for k in kept)
        if not dup:
            kept.append(item)
    return kept
