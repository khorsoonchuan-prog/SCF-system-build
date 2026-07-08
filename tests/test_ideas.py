import numpy as np
import pandas as pd

from scf.config import Settings
from scf.modules import ideas
from scf.modules.risk_gate import Portfolio

SETTINGS = Settings(params={
    "risk": {"max_open_theses": 5, "max_position_pct": 10.0,
             "earnings_blackout_days": 5, "max_options_premium_pct": 15.0,
             "risk_per_trade_pct": 1.0},
    "ideas": {"max_per_briefing": 3, "min_reward_risk": 2.0},
})

WATCHLIST = [{"symbol": "NVDA", "tier": "core", "tags": [], "thesis": ""},
             {"symbol": "AMD", "tier": "core", "tags": [], "thesis": ""}]


def _df(px=100.0):
    n = 60
    close = pd.Series(np.linspace(px * 0.9, px, n))
    return pd.DataFrame({"Open": close, "High": close * 1.01,
                         "Low": close * 0.99, "Close": close,
                         "Volume": np.full(n, 1e6)})


def _tech(bias=1):
    return {"NVDA": {"symbol": "NVDA", "price": 100.0, "atr": 2.0, "bias": bias,
                     "bias_reason": "trend", "rs_vs_spy_20d": 5.0}}


def test_single_factor_never_promoted():
    out, _ = ideas.generate(WATCHLIST, _tech(bias=1), {}, {}, {"candidates": []},
                            "risk-on", {"NVDA": _df()}, Portfolio(nav=100_000),
                            SETTINGS)
    assert out == []


def test_two_aligned_factors_promoted():
    news = {"NVDA": {"catalyst": True, "note": "big win (Reuters)"}}
    out, _ = ideas.generate(WATCHLIST, _tech(bias=1), {}, news, {"candidates": []},
                            "risk-on", {"NVDA": _df()}, Portfolio(nav=100_000),
                            SETTINGS)
    assert len(out) == 1
    idea = out[0]
    assert idea["symbol"] == "NVDA" and idea["direction"] == "long"
    assert set(idea["factors"]) == {"technical", "news"}
    # 2:1 minimum reward:risk maintained
    risk = abs(idea["ref_price"] - idea["invalidation"])
    reward = abs(idea["target"] - idea["ref_price"])
    assert reward >= 2 * risk - 1e-6


def test_earnings_blackout_blocks_via_gate():
    news = {"NVDA": {"catalyst": True, "note": "story"}}
    fund = {"NVDA": {"bias": 0, "days_to_earnings": 2}}
    out, rejected = ideas.generate(WATCHLIST, _tech(bias=1), fund, news,
                                   {"candidates": []}, "risk-on",
                                   {"NVDA": _df()}, Portfolio(nav=100_000),
                                   SETTINGS)
    assert out == []
    assert rejected and "earnings" in rejected[0]


def test_no_setups_sentence_constant():
    assert ideas.NO_SETUPS == "No qualifying setups — flat is a position."
