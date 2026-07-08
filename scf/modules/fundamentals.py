"""Module 2 — Fundamental snapshot engine (FMP-backed).

Per core ticker: next earnings + days remaining (RED FLAG < 7d), last quarter
beat/miss, 3-quarter revenue trend, P/S & FCF yield, analyst actions in last
24h. SaaS names get Rule of 40; biotech names swap to a catalyst note.
"""

from __future__ import annotations

from datetime import date, datetime

from ..datasources import edgar, finnhub, fmp


def _days_until(datestr: str | None) -> int | None:
    if not datestr:
        return None
    try:
        return (datetime.strptime(datestr[:10], "%Y-%m-%d").date() - date.today()).days
    except ValueError:
        return None


def snapshot(settings, ticker: dict) -> dict:
    sym = ticker["symbol"]
    tags = ticker.get("tags", [])
    out: dict = {"symbol": sym, "available": bool(settings.fmp_api_key)}

    # earnings date (FMP -> finnhub fallback)
    edate = fmp.next_earnings(settings, sym) if settings.fmp_api_key else None
    if not edate:
        edate = finnhub.earnings_calendar(settings, sym)
    out["next_earnings"] = edate
    out["days_to_earnings"] = _days_until(edate)
    out["earnings_red_flag"] = (out["days_to_earnings"] is not None
                                and 0 <= out["days_to_earnings"] < 7)

    if "biotech" in tags:
        out["mode"] = "biotech"
        out["catalysts"] = edgar.eightk_flags(settings, sym, days=14)
        out["note"] = ("Catalyst-driven name: track trial readouts / PDUFA dates "
                       "manually in special_situations.yaml; recent 8-Ks listed.")
        return out

    if not settings.fmp_api_key:
        out["note"] = "FMP key missing — fundamentals unavailable this run"
        return out

    surprises = fmp.earnings_surprises(settings, sym, limit=1)
    if surprises:
        s = surprises[0]
        est, act = s.get("estimatedEarning"), s.get("actualEarningResult")
        if est is not None and act is not None:
            out["last_qtr"] = {"actual": act, "estimate": est,
                               "beat": act >= est}

    income = fmp.revenue_growth(settings, sym)
    if len(income) >= 4:
        revs = [q.get("revenue") for q in income[:4]]
        if all(revs) and revs[3]:
            yoy = [(revs[i] / income[i + 1]["revenue"] - 1) * 100
                   for i in range(3) if income[i + 1].get("revenue")]
            out["rev_growth_3q_pct"] = [round(g, 1) for g in yoy]

    ratios = fmp.ratios_ttm(settings, sym)
    metrics = fmp.key_metrics_ttm(settings, sym)
    out["ps_ttm"] = ratios.get("priceToSalesRatioTTM")
    out["ev_ebitda"] = metrics.get("enterpriseValueOverEBITDATTM")
    fcf_yield = metrics.get("freeCashFlowYieldTTM")
    out["fcf_yield_pct"] = round(fcf_yield * 100, 1) if fcf_yield else None

    if "saas" in tags:
        # Rule of 40 ≈ latest YoY revenue growth + FCF margin
        growth = (out.get("rev_growth_3q_pct") or [None])[0]
        fcf_margin = None
        if income and income[0].get("revenue"):
            ocf_ps = metrics.get("freeCashFlowPerShareTTM")
            ps = ratios.get("priceToSalesRatioTTM")
            fcf_y = metrics.get("freeCashFlowYieldTTM")
            if fcf_y is not None and ps is not None:
                fcf_margin = fcf_y * ps * 100  # FCF/mktcap * mktcap/sales = FCF/sales
        if growth is not None and fcf_margin is not None:
            out["rule_of_40"] = round(growth + fcf_margin, 1)

    actions = fmp.analyst_actions_24h(settings, sym)
    if actions:
        out["analyst_actions"] = [
            (a.get("gradingCompany") or a.get("analystCompany") or "?") + ": "
            + (a.get("newGrade") or f"PT {a.get('priceTarget', '?')}")
            for a in actions[:4]
        ]

    si = fmp.short_interest(settings, sym)
    if si:
        pct = si.get("shortPercentOfFloat") or si.get("shortInterestPercent")
        if pct:
            pct = float(pct) * (100 if float(pct) < 1 else 1)
            out["short_pct_float"] = round(pct, 1)
            out["short_flag"] = pct > 15

    # fundamental bias for the idea engine
    bias, reasons = 0, []
    if out.get("analyst_actions"):
        ups = sum(1 for a in out["analyst_actions"]
                  if any(w in a.lower() for w in ("buy", "outperform", "overweight", "upgrade")))
        downs = sum(1 for a in out["analyst_actions"]
                    if any(w in a.lower() for w in ("sell", "underperform", "underweight", "downgrade")))
        if ups > downs:
            bias, reasons = 1, [f"{ups} positive analyst action(s) in 24h"]
        elif downs > ups:
            bias, reasons = -1, [f"{downs} negative analyst action(s) in 24h"]
    lq = out.get("last_qtr")
    if lq and out.get("rev_growth_3q_pct"):
        g = out["rev_growth_3q_pct"]
        if lq["beat"] and len(g) >= 2 and g[0] > g[1]:
            bias = max(bias, 0) + 1 if bias >= 0 else bias
            reasons.append("beat + accelerating revenue")
    out["bias"] = max(min(bias, 1), -1)
    out["bias_reason"] = "; ".join(reasons)
    return out
