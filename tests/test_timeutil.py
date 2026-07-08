from datetime import datetime
from zoneinfo import ZoneInfo

from scf.utils.timeutil import (SGT, infer_run_label, is_weekly_review,
                                minutes_to_open, next_us_open)


def test_pm_run_summer_is_30min_preopen():
    # July (EDT): 21:00 SGT = 09:00 ET -> 30 min to open
    now = datetime(2026, 7, 8, 21, 0, tzinfo=SGT)  # Wednesday
    assert minutes_to_open(now) == 30


def test_pm_run_winter_is_90min_preopen():
    # January (EST): 21:00 SGT = 08:00 ET -> 90 min to open
    now = datetime(2026, 1, 7, 21, 0, tzinfo=SGT)  # Wednesday
    assert minutes_to_open(now) == 90


def test_next_open_skips_weekend():
    # Saturday 8AM SGT -> next open is Monday 9:30 ET
    now = datetime(2026, 7, 11, 8, 0, tzinfo=SGT)
    nxt = next_us_open(now)
    assert nxt.weekday() == 0
    assert nxt.hour == 9 and nxt.minute == 30


def test_run_labels():
    assert infer_run_label(datetime(2026, 7, 8, 8, 0, tzinfo=SGT)) == "AM"
    assert infer_run_label(datetime(2026, 7, 8, 21, 0, tzinfo=SGT)) == "PM"


def test_weekly_review_saturday_am_only():
    assert is_weekly_review(datetime(2026, 7, 11, 8, 0, tzinfo=SGT))       # Sat AM
    assert not is_weekly_review(datetime(2026, 7, 11, 21, 0, tzinfo=SGT))  # Sat PM
    assert not is_weekly_review(datetime(2026, 7, 8, 8, 0, tzinfo=SGT))    # Wed AM
