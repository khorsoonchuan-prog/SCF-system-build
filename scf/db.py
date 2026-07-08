"""SQLite persistence: prices, signals fired, ideas, briefings, trade journal.

Lets the system answer "what did I flag last week and what happened" and
tracks hit rate by signal category via the journal.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import DATA_DIR

DB_PATH = DATA_DIR / "scf.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT NOT NULL,
    date   TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (symbol, date)
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    run_label TEXT,
    symbol TEXT NOT NULL,
    category TEXT NOT NULL,       -- technical | news | fundamental | decay | macro
    direction TEXT,               -- long | short | neutral
    detail TEXT
);
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    run_label TEXT,
    symbol TEXT NOT NULL,
    direction TEXT,
    thesis TEXT,
    entry_low REAL, entry_high REAL,
    invalidation REAL, target REAL,
    confidence TEXT,
    factors TEXT,                 -- json list
    ref_price REAL
);
CREATE TABLE IF NOT EXISTS briefings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    run_label TEXT,
    path TEXT,
    telegram_sent INTEGER DEFAULT 0,
    failures TEXT
);
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action TEXT NOT NULL,         -- buy | sell | short | cover | note
    symbol TEXT NOT NULL,
    direction TEXT,
    qty REAL,
    price REAL,
    pnl REAL,                     -- realized pnl on exits (sell/cover)
    thesis TEXT,
    signal_category TEXT,
    notes TEXT
);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_prices(symbol: str, df: pd.DataFrame) -> None:
    if df is None or df.empty:
        return
    rows = [
        (symbol, idx.strftime("%Y-%m-%d"),
         float(r.get("Open", 0) or 0), float(r.get("High", 0) or 0),
         float(r.get("Low", 0) or 0), float(r.get("Close", 0) or 0),
         float(r.get("Volume", 0) or 0))
        for idx, r in df.iterrows()
    ]
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?,?,?)", rows)


def record_signal(run_label: str, symbol: str, category: str,
                  direction: str, detail: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO signals (ts, run_label, symbol, category, direction, detail) "
            "VALUES (?,?,?,?,?,?)",
            (_now(), run_label, symbol, category, direction, detail))


def record_idea(run_label: str, idea: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO ideas (ts, run_label, symbol, direction, thesis, entry_low, "
            "entry_high, invalidation, target, confidence, factors, ref_price) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (_now(), run_label, idea["symbol"], idea["direction"], idea["thesis"],
             idea.get("entry_low"), idea.get("entry_high"), idea.get("invalidation"),
             idea.get("target"), idea.get("confidence"),
             json.dumps(idea.get("factors", [])), idea.get("ref_price")))


def record_briefing(run_label: str, path: str, telegram_sent: bool,
                    failures: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO briefings (ts, run_label, path, telegram_sent, failures) "
            "VALUES (?,?,?,?,?)",
            (_now(), run_label, path, int(telegram_sent), json.dumps(failures)))


def recent_ideas(days: int = 7) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM ideas WHERE ts >= datetime('now', ?) ORDER BY ts DESC",
            (f"-{days} days",)).fetchall()
    return [dict(r) for r in rows]


# ---- journal ----

def journal_add(action: str, symbol: str, *, direction: str = "", qty: float = 0,
                price: float = 0, pnl: float | None = None, thesis: str = "",
                signal_category: str = "", notes: str = "") -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO journal (ts, action, symbol, direction, qty, price, pnl, "
            "thesis, signal_category, notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (_now(), action, symbol.upper(), direction, qty, price, pnl,
             thesis, signal_category, notes))
        return cur.lastrowid


def journal_list(days: int = 90) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM journal WHERE ts >= datetime('now', ?) ORDER BY ts",
            (f"-{days} days",)).fetchall()
    return [dict(r) for r in rows]


def journal_hit_rate(days: int = 365) -> dict[str, dict]:
    """Win rate by signal_category using realized pnl on exit entries."""
    stats: dict[str, dict] = {}
    for row in journal_list(days):
        if row["action"] not in ("sell", "cover") or row["pnl"] is None:
            continue
        cat = row["signal_category"] or "uncategorized"
        s = stats.setdefault(cat, {"trades": 0, "wins": 0, "pnl": 0.0})
        s["trades"] += 1
        s["wins"] += 1 if row["pnl"] > 0 else 0
        s["pnl"] += row["pnl"]
    for s in stats.values():
        s["win_rate"] = round(100 * s["wins"] / s["trades"], 1) if s["trades"] else 0.0
    return stats
