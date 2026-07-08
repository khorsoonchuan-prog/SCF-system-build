"""Telegram delivery (primary channel). Compresses the briefing to sections
1, 3, 4, 5 and chunks to <4096 chars per message."""

from __future__ import annotations

import logging

import requests

from ..failures import note_failure

log = logging.getLogger("scf.telegram")

MAX_LEN = 4000  # headroom under the 4096 hard limit


def compress(full_md: str) -> str:
    """Keep sections 1 (Regime), 3 (Portfolio), 4 (Ideas), 5 (Vol & Decay)."""
    keep_prefixes = ("## 1.", "## 3.", "## 4.", "## 5.")
    lines = full_md.splitlines()
    out, keeping = [], False
    for line in lines:
        if line.startswith("# "):
            out.append(line.lstrip("# ").strip())
            continue
        if line.startswith("## "):
            keeping = line.startswith(keep_prefixes)
            if keeping:
                out.append("")
                out.append(line.replace("## ", "").strip().upper())
            continue
        if keeping and not line.startswith("<details") and not line.startswith("</details"):
            out.append(line)
    text = "\n".join(out)
    # strip markdown the Telegram plain-text mode doesn't need
    for tok in ("**", "### ", "*"):
        text = text.replace(tok, "")
    return text.strip()


def _chunks(text: str) -> list[str]:
    if len(text) <= MAX_LEN:
        return [text]
    parts, cur = [], ""
    for line in text.splitlines(keepends=True):
        if len(cur) + len(line) > MAX_LEN:
            parts.append(cur)
            cur = ""
        cur += line
    if cur:
        parts.append(cur)
    return parts


def send(settings, full_md: str) -> bool:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        note_failure("Telegram", "bot token / chat id not configured")
        return False
    text = compress(full_md)
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    ok = True
    for chunk in _chunks(text):
        try:
            resp = requests.post(url, json={
                "chat_id": settings.telegram_chat_id,
                "text": chunk,
                "disable_web_page_preview": True,
            }, timeout=20)
            if resp.status_code != 200:
                note_failure("Telegram", f"HTTP {resp.status_code}: {resp.text[:120]}")
                ok = False
        except requests.RequestException as e:
            note_failure("Telegram", str(e))
            ok = False
    return ok
