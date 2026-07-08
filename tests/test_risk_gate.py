from scf.config import Settings
from scf.modules.risk_gate import Portfolio, portfolio_flags, position_size, vet_idea

SETTINGS = Settings(params={"risk": {
    "max_open_theses": 5, "max_position_pct": 10.0,
    "earnings_blackout_days": 5, "max_options_premium_pct": 15.0,
    "drawdown_flag_pct": 20.0, "risk_per_trade_pct": 1.0,
}})


def _pf(**kw):
    return Portfolio(nav=100_000, positions=kw.get("positions", []))


def _idea(**kw):
    base = {"symbol": "NVDA", "direction": "long", "ref_price": 100.0,
            "invalidation": 95.0, "size_usd": 5000, "instrument": "stock"}
    base.update(kw)
    return base


def test_blocks_when_thesis_cap_reached():
    positions = [{"symbol": s, "type": "stock", "entry_price": 10, "qty": 1}
                 for s in "ABCDE"]
    ok, notes = vet_idea(_idea(), _pf(positions=positions), SETTINGS)
    assert not ok
    assert "open theses" in notes[0]


def test_blocks_earnings_blackout():
    ok, notes = vet_idea(_idea(days_to_earnings=3), _pf(), SETTINGS)
    assert not ok
    assert "earnings" in notes[0]


def test_allows_tagged_earnings_play():
    ok, notes = vet_idea(_idea(days_to_earnings=3, earnings_play=True), _pf(), SETTINGS)
    assert ok


def test_caps_position_size():
    idea = _idea(size_usd=50_000)  # 50% of NAV
    ok, notes = vet_idea(idea, _pf(), SETTINGS)
    assert ok
    assert idea["size_usd"] == 10_000  # capped at 10%


def test_blocks_options_premium_breach():
    positions = [{"symbol": "X", "type": "option", "premium_at_risk": 14_000}]
    idea = _idea(instrument="option", size_usd=5_000)
    ok, notes = vet_idea(idea, _pf(positions=positions), SETTINGS)
    assert not ok


def test_drawdown_flag_forced_line():
    positions = [{"symbol": "SNAP", "type": "stock", "direction": "long",
                  "entry_price": 100.0, "qty": 10}]
    flags = portfolio_flags(_pf(positions=positions), {"SNAP": 75.0}, SETTINGS)
    assert any("reassess or exit" in f for f in flags)


def test_position_size_from_risk():
    idea = _idea()
    position_size(idea, _pf(), SETTINGS)
    # risk $1000 over $5 stop distance = 200 shares = $20k -> later capped by vet
    assert idea["size_shares"] == 200
