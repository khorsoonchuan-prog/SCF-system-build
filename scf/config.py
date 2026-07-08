"""Configuration: .env keys + yaml configs (watchlist, settings, positions)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
BRIEFINGS_DIR = ROOT / "briefings"

load_dotenv(ROOT / ".env")

log = logging.getLogger("scf")


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _env_bool(key: str, default: bool = False) -> bool:
    v = _env(key, str(default)).lower()
    return v in ("1", "true", "yes", "on")


@dataclass
class Settings:
    # keys
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    anthropic_model: str = field(default_factory=lambda: _env("ANTHROPIC_MODEL", "claude-sonnet-5"))
    fmp_api_key: str = field(default_factory=lambda: _env("FMP_API_KEY"))
    finnhub_api_key: str = field(default_factory=lambda: _env("FINNHUB_API_KEY"))
    polygon_api_key: str = field(default_factory=lambda: _env("POLYGON_API_KEY"))
    fred_api_key: str = field(default_factory=lambda: _env("FRED_API_KEY"))
    edgar_user_agent: str = field(default_factory=lambda: _env("EDGAR_USER_AGENT"))
    # delivery
    telegram_bot_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))
    telegram_chat_id: str = field(default_factory=lambda: _env("TELEGRAM_CHAT_ID"))
    smtp_host: str = field(default_factory=lambda: _env("SMTP_HOST"))
    smtp_port: int = field(default_factory=lambda: int(_env("SMTP_PORT", "587") or 587))
    smtp_user: str = field(default_factory=lambda: _env("SMTP_USER"))
    smtp_pass: str = field(default_factory=lambda: _env("SMTP_PASS"))
    email_to: str = field(default_factory=lambda: _env("EMAIL_TO"))
    # IBKR
    ibkr_enabled: bool = field(default_factory=lambda: _env_bool("IBKR_ENABLED"))
    ibkr_host: str = field(default_factory=lambda: _env("IBKR_HOST", "127.0.0.1"))
    ibkr_port: int = field(default_factory=lambda: int(_env("IBKR_PORT", "7497") or 7497))
    ibkr_client_id: int = field(default_factory=lambda: int(_env("IBKR_CLIENT_ID", "17") or 17))
    # engine params (from settings.yaml)
    params: dict = field(default_factory=dict)

    def param(self, *path, default=None):
        node = self.params
        for p in path:
            if not isinstance(node, dict) or p not in node:
                return default
            node = node[p]
        return node


def load_settings() -> Settings:
    s = Settings()
    f = ROOT / "settings.yaml"
    if f.exists():
        s.params = yaml.safe_load(f.read_text()) or {}
    return s


def load_watchlist(path: Path | None = None) -> list[dict]:
    """Return list of ticker dicts: symbol, sector, tier, tags, thesis,
    leverage/underlying for decay products."""
    f = path or (ROOT / "watchlist.yaml")
    if not f.exists():
        log.warning("watchlist.yaml not found")
        return []
    raw = yaml.safe_load(f.read_text()) or {}
    out = []
    for t in raw.get("tickers", []):
        t = dict(t)
        t.setdefault("tier", "monitor")
        t.setdefault("tags", [])
        t.setdefault("thesis", "")
        t["symbol"] = str(t["symbol"]).upper()
        out.append(t)
    return out


def load_yaml(name: str) -> dict:
    f = ROOT / name
    if not f.exists():
        return {}
    return yaml.safe_load(f.read_text()) or {}
