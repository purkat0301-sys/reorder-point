"""Regenerate examples/sales.csv (synthetic, fixed seed)."""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

rng = random.Random(7)
profiles = {"MUG-BLK": (6, 2.5), "MUG-WHT": (3, 1.5), "TEE-M": (9, 4), "CAP-01": (1.2, 1.1), "BAG-TOTE": (2, 1)}
start = date(2026, 8, 1)
rows = []
for i in range(120):
    day = start + timedelta(days=i)
    for sku, (mean, sd) in profiles.items():
        if sku == "BAG-TOTE" and i < 60:
            continue  # new product, launched later
        q = max(0, round(rng.gauss(mean, sd)))
        if q:
            rows.append((day.isoformat(), sku, q))
with open(Path(__file__).with_name("sales.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["date", "sku", "qty"])
    w.writerows(rows)
print(len(rows), "rows")
