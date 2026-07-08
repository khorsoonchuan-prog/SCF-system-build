"""Module 8 — Special situations tracker.

Reads special_situations.yaml; surfaces countdown alerts at T-14 / T-7 /
T-3 / T-1 for every key date, plus the thesis and kill condition."""

from __future__ import annotations

from datetime import date

from ..config import load_yaml

ALERT_DAYS = (14, 7, 3, 1)


def check(today: date | None = None) -> list[dict]:
    today = today or date.today()
    raw = load_yaml("special_situations.yaml")
    out = []
    for sit in raw.get("situations", []):
        alerts = []
        upcoming = []
        for kd in sit.get("key_dates") or []:
            d = kd.get("date")
            if d is None:
                continue
            if isinstance(d, str):
                try:
                    d = date.fromisoformat(d)
                except ValueError:
                    continue
            days = (d - today).days
            if days < 0:
                continue
            entry = {"date": d.isoformat(), "label": kd.get("label", ""), "days": days}
            upcoming.append(entry)
            if days in ALERT_DAYS or days == 0:
                alerts.append(entry)
        out.append({
            "name": sit.get("name", "?"),
            "ticker": sit.get("ticker"),
            "thesis": sit.get("thesis", ""),
            "kill_condition": sit.get("kill_condition", ""),
            "upcoming": sorted(upcoming, key=lambda e: e["days"]),
            "alerts": alerts,
        })
    return out
