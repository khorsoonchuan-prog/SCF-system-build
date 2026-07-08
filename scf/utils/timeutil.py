"""SGT/US-market time helpers. US DST is handled by zoneinfo, so the
minutes-to-open figure in the briefing header is always correct."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

SGT = ZoneInfo("Asia/Singapore")
NY = ZoneInfo("America/New_York")

US_OPEN = time(9, 30)


def now_sgt() -> datetime:
    return datetime.now(SGT)


def next_us_open(now: datetime | None = None) -> datetime:
    """Next regular-session open (9:30 ET, Mon-Fri). Holidays not modelled in v1."""
    now = (now or now_sgt()).astimezone(NY)
    candidate = now.replace(hour=US_OPEN.hour, minute=US_OPEN.minute,
                            second=0, microsecond=0)
    if now >= candidate:
        candidate += timedelta(days=1)
    while candidate.weekday() >= 5:  # Sat/Sun
        candidate += timedelta(days=1)
    return candidate


def minutes_to_open(now: datetime | None = None) -> int:
    now = now or now_sgt()
    return int((next_us_open(now) - now.astimezone(NY)).total_seconds() // 60)


def infer_run_label(now: datetime | None = None) -> str:
    """AM = 8:00 SGT post-US-close digest; PM = 21:00 SGT pre-market briefing."""
    now = now or now_sgt()
    return "AM" if now.hour < 14 else "PM"


def is_weekly_review(now: datetime | None = None) -> bool:
    """Saturday 8AM SGT run carries the weekly portfolio review."""
    now = now or now_sgt()
    return now.weekday() == 5 and infer_run_label(now) == "AM"


def briefing_filename(run_label: str, now: datetime | None = None) -> str:
    now = now or now_sgt()
    return f"{now:%Y-%m-%d}-{run_label}.md"
