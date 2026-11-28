"""Command line: reorder-point plan sales.csv [--items items.csv]."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date

from . import __version__
from .core import load_items, load_sales, parse_date, plan

COLS = ["sku", "avg_daily", "std_daily", "lead_time_days", "safety_stock", "reorder_point", "on_hand",
        "position", "days_of_cover", "order_qty", "status"]
ORDER = {"STOCKOUT": 0, "ORDER": 1, "OK": 2, "NO_SALES": 3}


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:g}" if v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)


def table(rows: list[dict]) -> str:
    head = ["sku", "avg/day", "sd/day", "lead", "safety", "ROP", "on_hand", "position", "cover_d", "order", "status"]
    body = [[_fmt(r[c]) for c in COLS] for r in rows]
    w = [max(len(h), *(len(b[i]) for b in body)) for i, h in enumerate(head)]
    line = lambda cells: "  ".join(c.ljust(w[i]) if i == 0 else c.rjust(w[i]) for i, c in enumerate(cells))
    return "\n".join([line(head), line(["-" * x for x in w])] + [line(b) for b in body])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="reorder-point", description=__doc__)
    p.add_argument("--version", action="version", version=f"reorder-point {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("plan", help="safety stock, reorder point and order suggestions")
    q.add_argument("sales", help="sales CSV with date, sku and qty columns")
    q.add_argument("--items", help="items CSV: sku, lead_time_days, lead_time_std, on_hand, on_order, backorders, moq, pack_size, service_level, review_period")
    q.add_argument("--days", type=int, default=90, help="demand window in days (default 90)")
    q.add_argument("--as-of", help="last day of the window (default: last sale date)")
    q.add_argument("--service", type=float, default=95, help="cycle service level, e.g. 95 or 0.95 (default 95)")
    q.add_argument("--lead-time", type=float, help="lead time in days for SKUs not in the items file (default 14)")
    q.add_argument("--review", type=float, default=0, help="review period in days added to the order-up-to level")
    q.add_argument("--date-col"), q.add_argument("--sku-col"), q.add_argument("--qty-col")
    q.add_argument("--date-format", help="strptime format if dates are not ISO or dd.mm.yyyy")
    q.add_argument("--sku", action="append", help="only these SKUs (repeatable)")
    q.add_argument("--only-actions", action="store_true", help="show only STOCKOUT and ORDER rows")
    q.add_argument("-o", "--output", help="write CSV here")
    q.add_argument("--json", action="store_true", help="print JSON")
    a = p.parse_args(argv)

    try:
        sales = load_sales(a.sales, a.date_col, a.sku_col, a.qty_col, a.date_format)
        items = load_items(a.items) if a.items else {}
        as_of = parse_date(a.as_of) if a.as_of else None
        plans = plan(sales, items, days=a.days, as_of=as_of, service_level=a.service,
                     lead_time_days=a.lead_time, review_period=a.review, skus=a.sku)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rows = sorted((x.rounded() for x in plans), key=lambda r: (ORDER[r["status"]], r["sku"]))
    if a.only_actions:
        rows = [r for r in rows if r["status"] in ("STOCKOUT", "ORDER")]
    if a.output:
        with open(a.output, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else COLS)
            w.writeheader()
            w.writerows(rows)
    if a.json:
        print(json.dumps(rows, indent=2))
    else:
        if rows:
            print(table(rows))
        n = {s: sum(r["status"] == s for r in rows) for s in ORDER}
        end = as_of or (max(d for d, _, _ in sales) if sales else date.today())
        print(f"\n{len(rows)} SKUs, window {a.days} days to {end.isoformat()}, service level {_fmt(a.service)}%: "
              f"STOCKOUT {n['STOCKOUT']}, ORDER {n['ORDER']}, OK {n['OK']}, NO_SALES {n['NO_SALES']}")
        notes = [f"  {r['sku']}: {r['notes']}" for r in rows if r["notes"]]
        if notes:
            print("notes:\n" + "\n".join(notes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
