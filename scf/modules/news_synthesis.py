"""Module 3 — News synthesis engine.

Pulls last-12h headlines (already deduplicated by the news datasource) and
synthesizes via the Anthropic API into: 3-bullet market summary, per-ticker
one-liners only where materially new, and narrative-shift flags vs the
standing theses in watchlist.yaml.

Falls back to a headline-count heuristic when no ANTHROPIC_API_KEY is set.
"""

from __future__ import annotations

import json
import logging

from ..failures import note_failure

log = logging.getLogger("scf.news")

SYSTEM_PROMPT = """You are a skeptical sell-side news analyst preparing a trader's briefing.
Rules:
- Cite the source name in parentheses for every claim.
- Distinguish confirmed facts from speculation/rumor explicitly.
- Do NOT pad. If a ticker has no materially new information, omit it entirely.
- If nothing meaningful happened in the market, say "no material news".
- A "narrative shift" means new information that contradicts or materially
  updates the standing thesis provided for a ticker. Only flag real shifts.
Respond with STRICT JSON matching:
{
  "market_summary": ["bullet1", "bullet2", "bullet3"],
  "ticker_notes": {"SYM": "one-liner (Source)"},
  "narrative_shifts": ["SYM: what changed vs thesis"]
}"""


def synthesize(settings, market_items: list[dict],
               ticker_items: dict[str, list[dict]],
               theses: dict[str, str]) -> dict:
    if settings.anthropic_api_key:
        result = _synthesize_llm(settings, market_items, ticker_items, theses)
        if result is not None:
            return result
    return _synthesize_fallback(market_items, ticker_items)


def _payload(market_items, ticker_items, theses) -> str:
    doc = {
        "market_headlines": [f"{i['headline']} ({i['source']})" for i in market_items[:25]],
        "per_ticker_headlines": {
            sym: [f"{i['headline']} ({i['source']})" for i in items]
            for sym, items in ticker_items.items() if items
        },
        "standing_theses": {s: t for s, t in theses.items() if t},
    }
    return json.dumps(doc, indent=1)


def _synthesize_llm(settings, market_items, ticker_items, theses) -> dict | None:
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        response = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content":
                       "Synthesize this news snapshot into the required JSON:\n\n"
                       + _payload(market_items, ticker_items, theses)}],
        )
        text = next((b.text for b in response.content if b.type == "text"), "")
        # tolerate code fences
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`").lstrip("json").strip()
        data = json.loads(text)
        data.setdefault("market_summary", [])
        data.setdefault("ticker_notes", {})
        data.setdefault("narrative_shifts", [])
        data["engine"] = f"anthropic:{settings.anthropic_model}"
        return data
    except Exception as e:
        note_failure("Anthropic", str(e))
        return None


def _synthesize_fallback(market_items, ticker_items) -> dict:
    summary = [f"{i['headline']} ({i['source']})" for i in market_items[:3]]
    if not summary:
        summary = ["no material news"]
    notes = {}
    for sym, items in ticker_items.items():
        if len(items) >= 2:  # multiple fresh stories = attention-worthy
            notes[sym] = f"{items[0]['headline']} ({items[0]['source']}) " \
                         f"[+{len(items)-1} more]"
    return {
        "market_summary": summary,
        "ticker_notes": notes,
        "narrative_shifts": [],
        "engine": "fallback (no ANTHROPIC_API_KEY — raw headlines, unsynthesized)",
    }


def news_bias(ticker_items: dict[str, list[dict]], synth: dict) -> dict[str, dict]:
    """News factor for the idea engine: a ticker gets a news catalyst flag when
    the synthesis surfaced a materially-new one-liner for it."""
    out = {}
    for sym, note in (synth.get("ticker_notes") or {}).items():
        out[sym] = {"catalyst": True, "note": note}
    for shift in synth.get("narrative_shifts") or []:
        sym = shift.split(":", 1)[0].strip().upper()
        out.setdefault(sym, {"catalyst": True, "note": shift})
        out[sym]["shift"] = True
    return out
