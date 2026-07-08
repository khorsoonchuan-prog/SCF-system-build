"""Per-run registry of data-source failures, surfaced in the briefing footer
instead of crashing the run."""

from __future__ import annotations

import logging

log = logging.getLogger("scf.failures")

_failures: dict[str, str] = {}


def note_failure(source: str, detail: str) -> None:
    log.warning("source failure: %s — %s", source, detail)
    # keep first failure message per source; one line per source in footer
    _failures.setdefault(source, detail[:200])


def get_failures() -> dict[str, str]:
    return dict(_failures)


def reset() -> None:
    _failures.clear()
