"""Weekly CFTC COT positioning (disaggregated futures-only report via the
CFTC public Socrata API): commercials (producer/merchant) vs managed money
for gold, silver, crude."""

from __future__ import annotations

from ..http_client import request_json

# Disaggregated Futures Only report
DATASET = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"

COMMODITIES = {
    "Gold": "GOLD",
    "Silver": "SILVER",
    "Crude Oil": "CRUDE OIL",
}


def cot_positioning() -> dict[str, dict]:
    """Latest net positions per commodity:
    commercials = producer/merchant long - short,
    managed money = mm long - short. Values in contracts."""
    out: dict[str, dict] = {}
    for label, name in COMMODITIES.items():
        rows = request_json(DATASET, params={
            "$where": f"upper(commodity_name) like '{name}%'",
            "$order": "report_date_as_yyyy_mm_dd DESC",
            "$limit": 3,
        }, source=f"CFTC:{label}")
        if not isinstance(rows, list) or not rows:
            continue
        r = rows[0]
        try:
            comm_net = (float(r.get("prod_merc_positions_long", 0) or 0)
                        - float(r.get("prod_merc_positions_short", 0) or 0))
            mm_net = (float(r.get("m_money_positions_long_all", 0) or 0)
                      - float(r.get("m_money_positions_short_all", 0) or 0))
            out[label] = {
                "date": (r.get("report_date_as_yyyy_mm_dd") or "")[:10],
                "market": r.get("market_and_exchange_names", ""),
                "commercials_net": int(comm_net),
                "managed_money_net": int(mm_net),
            }
        except (TypeError, ValueError):
            continue
    return out
