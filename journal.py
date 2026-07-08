#!/usr/bin/env python3
"""Trade journal CLI — feeds the weekly review and hit-rate stats.

Examples:
    python journal.py add buy NVDA --qty 50 --price 118.4 \\
        --thesis "AI capex" --category technical+fundamental
    python journal.py add sell NVDA --qty 50 --price 131.0 --pnl 630 \\
        --category technical+fundamental
    python journal.py list
    python journal.py stats
"""

from __future__ import annotations

import argparse

from scf import db


def main() -> None:
    ap = argparse.ArgumentParser(description="SCF trade journal")
    sub = ap.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("add", help="log an entry/exit")
    add.add_argument("action", choices=["buy", "sell", "short", "cover", "note"])
    add.add_argument("symbol")
    add.add_argument("--qty", type=float, default=0)
    add.add_argument("--price", type=float, default=0)
    add.add_argument("--pnl", type=float, default=None,
                     help="realized PnL (exits) — powers hit-rate stats")
    add.add_argument("--thesis", default="")
    add.add_argument("--category", default="",
                     help="signal category, e.g. technical+news, decay")
    add.add_argument("--notes", default="")

    lst = sub.add_parser("list", help="show recent journal entries")
    lst.add_argument("--days", type=int, default=90)

    sub.add_parser("stats", help="hit rate by signal category")

    args = ap.parse_args()
    db.init_db()

    if args.cmd == "add":
        direction = "short" if args.action in ("short", "cover") else "long"
        rid = db.journal_add(args.action, args.symbol, direction=direction,
                             qty=args.qty, price=args.price, pnl=args.pnl,
                             thesis=args.thesis, signal_category=args.category,
                             notes=args.notes)
        print(f"logged #{rid}: {args.action} {args.symbol.upper()} "
              f"x{args.qty:g} @ {args.price:g}")
    elif args.cmd == "list":
        rows = db.journal_list(args.days)
        if not rows:
            print("journal empty")
        for r in rows:
            pnl = f" pnl={r['pnl']:+,.0f}" if r["pnl"] is not None else ""
            print(f"{r['ts'][:16]} #{r['id']:<4} {r['action']:<5} {r['symbol']:<6} "
                  f"x{r['qty']:g} @ {r['price']:g}{pnl}  [{r['signal_category']}] "
                  f"{r['thesis']}")
    elif args.cmd == "stats":
        stats = db.journal_hit_rate()
        if not stats:
            print("no closed trades with pnl yet")
        for cat, s in sorted(stats.items()):
            print(f"{cat:<24} trades={s['trades']:<3} win_rate={s['win_rate']:.0f}% "
                  f"pnl={s['pnl']:+,.0f}")


if __name__ == "__main__":
    main()
