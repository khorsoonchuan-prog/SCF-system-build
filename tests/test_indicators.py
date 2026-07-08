import numpy as np
import pandas as pd
import pytest

from scf.utils import indicators as ta


@pytest.fixture
def trending_df():
    rng = np.random.default_rng(7)
    n = 300
    close = pd.Series(100 * np.cumprod(1 + rng.normal(0.001, 0.01, n)))
    high = close * (1 + rng.uniform(0, 0.01, n))
    low = close * (1 - rng.uniform(0, 0.01, n))
    return pd.DataFrame({"Open": close, "High": high, "Low": low,
                         "Close": close, "Volume": rng.uniform(1e6, 2e6, n)})


def test_rsi_bounds(trending_df):
    r = ta.rsi(trending_df["Close"])
    assert r.dropna().between(0, 100).all()


def test_rsi_extremes():
    up = pd.Series(np.linspace(100, 200, 60))
    assert ta.rsi(up).iloc[-1] > 85
    down = pd.Series(np.linspace(200, 100, 60))
    assert ta.rsi(down).iloc[-1] < 15


def test_bollinger_order(trending_df):
    mid, upper, lower, width = ta.bollinger(trending_df["Close"])
    tail = pd.DataFrame({"m": mid, "u": upper, "l": lower}).dropna()
    assert (tail["u"] >= tail["m"]).all()
    assert (tail["m"] >= tail["l"]).all()


def test_bb_width_percentile_range(trending_df):
    _, _, _, width = ta.bollinger(trending_df["Close"])
    p = ta.bb_width_percentile(width)
    assert 0 <= p <= 100


def test_atr_positive(trending_df):
    a = ta.atr(trending_df)
    assert (a.dropna() > 0).all()


def test_realized_vol_reasonable(trending_df):
    v = ta.realized_vol(trending_df["Close"], 20)
    assert 0 < v < 2  # annualized vol of a ~1%-daily series


def test_relative_strength_zero_for_same_series(trending_df):
    close = trending_df["Close"]
    assert ta.relative_strength(close, close, 20) == pytest.approx(0)
