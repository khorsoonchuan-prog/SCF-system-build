"""HTTP helper: retry with exponential backoff + timeout + failure registry.

Every external API call in the codebase goes through request_json/request_text
so a flaky source degrades to a footer note rather than a crash.
"""

from __future__ import annotations

import logging
import random
import time

import requests

from .failures import note_failure

log = logging.getLogger("scf.http")

DEFAULT_TIMEOUT = 20
DEFAULT_RETRIES = 3
USER_AGENT = "SCF-Command/0.1 (market intelligence; personal use)"


def _request(url: str, *, params=None, headers=None, source: str, timeout: int,
             retries: int) -> requests.Response | None:
    hdrs = {"User-Agent": USER_AGENT}
    if headers:
        hdrs.update(headers)
    last_err = "unknown"
    for attempt in range(retries):
        try:
            resp = requests.get(url, params=params, headers=hdrs, timeout=timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                last_err = f"HTTP {resp.status_code}"
            elif resp.status_code >= 400:
                note_failure(source, f"HTTP {resp.status_code} for {url.split('?')[0]}")
                return None
            else:
                return resp
        except requests.RequestException as e:
            last_err = f"{type(e).__name__}: {e}"
        if attempt < retries - 1:
            delay = (2 ** attempt) + random.uniform(0, 0.5)
            time.sleep(delay)
    note_failure(source, last_err)
    return None


def request_json(url: str, *, params=None, headers=None, source: str,
                 timeout: int = DEFAULT_TIMEOUT, retries: int = DEFAULT_RETRIES):
    resp = _request(url, params=params, headers=headers, source=source,
                    timeout=timeout, retries=retries)
    if resp is None:
        return None
    try:
        return resp.json()
    except ValueError as e:
        note_failure(source, f"bad JSON: {e}")
        return None


def request_text(url: str, *, params=None, headers=None, source: str,
                 timeout: int = DEFAULT_TIMEOUT, retries: int = DEFAULT_RETRIES) -> str | None:
    resp = _request(url, params=params, headers=headers, source=source,
                    timeout=timeout, retries=retries)
    return resp.text if resp is not None else None
