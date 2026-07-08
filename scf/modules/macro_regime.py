"""Module 5 — Macro & regime dashboard.

SPY/QQQ vs 200DMA, 2s10s, DXY trend, 10Y 5-day change, upcoming macro events
(SGT dates), gold/silver with weekly COT positioning, BTC funding state —
classified into risk-on / risk-off / chop / event-pending with one sentence
of reasoning.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from ..datasources import cftc, crypto, fmp, fred
from ..utils.indicators import ema

SGT = ZoneInfo("Asia/Singapore")


def _vs_200dma(df: pd.DataFrame | None) -> dict | None:
    if df is None or len(df) < 200:
        return None
    px = float(df["Close"].iloc[-1])
    dma = float(df["Close"].rolling(200).mean().iloc[-1])
    return {"price": px, "dma200": dma, "pct": round((px / dma - 1) * 100, 1)}


def build(settings, histories: dict[str, pd.DataFrame],
          vix_term: dict | None) -> dict:
    out: dict = {}
    out["spy"] = _vs_200dma(histories.get("SPY"))
    out["qqq"] = _vs_200dma(histories.get("QQQ"))
    out["fred"] = fred.snapshot(settings)
    out["cot"] = cftc.cot_positioning()

    btc = crypto.spot("BTC")
    eth = crypto.spot("ETH")
    funding = crypto.funding_rate("BTC")
    out["crypto"] = {
        "btc": btc, "eth": eth,
        "btc_funding_8h_pct": round(funding * 100, 4) if funding is not None else None,
        "btc_dominance": crypto.btc_dominance(),
    }

    events = fmp.economic_calendar(settings, days=7)
    out["events"] = []
    for e in events:
        # convert event timestamps (US eastern-ish naive) to SGT date display
        raw = e.get("date", "")
        label = e.get("event", "?")
        try:
            dt = datetime.strptime(raw[:16], "%Y-%m-%d %H:%M")
            sgt = dt.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(SGT)
            when = sgt.strftime("%a %d %b %H:%M SGT")
        except ValueError:
            when = raw[:10]
        out["events"].append({"when": when, "event": label,
                              "raw_date": raw[:10]})

    out["regime"], out["regime_reason"] = _classify(out, vix_term)
    return out


def _classify(m: dict, vix_term: dict | None) -> tuple[str, str]:
    spy = m.get("spy")
    ten = m.get("fred", {}).get("ten_year", {})
    events = m.get("events", [])

    # event-pending: FOMC/CPI/NFP/PCE within ~2 days
    soon = [e for e in events if _within_days(e.get("raw_date"), 2)
            and any(k in e["event"] for k in ("FOMC", "CPI", "Nonfarm", "PCE", "Interest Rate"))]
    if soon:
        return "event-pending", (f"{soon[0]['event']} hits within 48h — "
                                 "positioning ahead of binary macro prints is unpaid risk.")

    if spy:
        trend_up = spy["pct"] > 0
        chop = abs(spy["pct"]) < 2
        backwardation = bool(vix_term and vix_term.get("state") == "backwardation")
        vix_high = bool(vix_term and vix_term.get("vix", 0) >= 25)
        if backwardation or (not trend_up and vix_high):
            return "risk-off", ("VIX term structure inverted / SPY below 200DMA with "
                                "elevated vol — capital preservation mode.")
        if chop:
            return "chop", (f"SPY {spy['pct']:+.1f}% vs 200DMA — no trend edge, "
                            "fade extremes and keep size small.")
        if trend_up:
            reason = f"SPY {spy['pct']:+.1f}% above 200DMA with vol term structure "
            reason += f"in {vix_term['state']}" if vix_term and vix_term.get("state") else "normal"
            return "risk-on", reason + " — trend-following long bias is paid."
        return "risk-off", f"SPY {spy['pct']:+.1f}% below 200DMA — rallies are for selling."
    return "chop", "Insufficient index data to classify; assume no edge."


def _within_days(datestr: str | None, days: int) -> bool:
    if not datestr:
        return False
    try:
        d = datetime.strptime(datestr, "%Y-%m-%d").date()
        today = datetime.now(SGT).date()
        return today <= d <= today + timedelta(days=days)
    except ValueError:
        return False
