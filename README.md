> **Running out of best-sellers while slow movers fill the shelf? This is for you.**
> reorder-point reads the sales export you already have and tells you, per SKU, how much safety stock to keep, when to reorder and how many units to order.

<div align="center">

# reorder-point

**Safety stock, reorder point, days of cover and order suggestions from a plain sales CSV.**

[![CI](https://github.com/purkat0301-sys/reorder-point/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/reorder-point/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)

<img src="docs/demo.png" alt="reorder-point plan output for six example SKUs" width="900">

<sub>Real output of <code>reorder-point plan examples/sales.csv --items examples/items.csv</code> on the synthetic example data.</sub>

</div>

---

## Why

Small shops usually reorder by gut feeling or a fixed "reorder at 50 units" rule. That fails both ways: a fast mover with a 3-week supplier runs dry, and a slow mover ties up cash.
The textbook fix (safety stock from demand variability and lead time) is simple math, but it is mostly found in notebooks and courses, not in a tool you can point at a CSV every Monday.

## Features

- 📈 **Demand from your sales export**: any CSV with date, SKU and quantity columns (names auto-detected or set by flag); days without sales count as zero
- 🛡️ **Safety stock** from demand variability **and** lead-time variability, at the service level you choose (per SKU or global)
- 🔔 **Reorder point, inventory position** (on hand + on order - backorders) and **days of cover**
- 🧮 **Order quantity** to an order-up-to level, respecting **MOQ** and **pack size**
- 🚦 **Statuses** sorted by urgency: `STOCKOUT`, `ORDER`, `OK`, `NO_SALES` (dead stock candidates)
- 🅰️ **ABC classes** in their own column, by units sold or by revenue (`--abc revenue`); filter with `--class A`
- 🆕 **New products handled**: the window starts at the first sale, with a note
- 📤 Table, CSV or JSON output; `--only-actions` for a short Monday list
- 🪶 **Zero dependencies**, Python standard library only

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/reorder-point
reorder-point plan sales.csv --items items.csv --service 95
reorder-point plan sales.csv --items items.csv --only-actions -o to_order.csv
reorder-point plan sales.csv --items items.csv --abc revenue --class A
```

Pass `--items` with your stock on hand and lead times. Without it every SKU is treated as having **zero stock** and the default lead time (`--lead-time`, 14 days), so everything that sells shows as STOCKOUT; that mode is only useful for a first look at reorder points:

```bash
reorder-point plan sales.csv --lead-time 21 --service 95
```

Your sales file needs only three columns; the items file is optional but recommended:

| File | Columns |
|---|---|
| [sales.csv](examples/sales.csv) | `date`, `sku`, `qty` (also accepts `order_date`, `product`, `quantity`, `units`, ...) |
| [items.csv](examples/items.csv) | `sku`, `lead_time_days`, `lead_time_std`, `on_hand`, `on_order`, `backorders`, `moq`, `pack_size`, `service_level`, `review_period`, `unit_price` (all optional except `sku`; `unit_price` is needed only for `--abc revenue`) |

## How it works

```mermaid
flowchart LR
    A[sales.csv] --> B[daily demand per SKU<br/>zero-filled, last N days]
    B --> C[average d and std dev sd]
    I[items.csv<br/>lead time, stock, MOQ] --> D
    C --> D[safety stock<br/>z x sqrt of L x sd² + d² x sL²]
    D --> E[reorder point = d x L + SS]
    E --> F{position <= ROP?}
    F -- yes --> G[order up to ROP + d x review<br/>min MOQ, round to pack]
    F -- no --> H[OK]
```

Worked check from the screenshot, MUG-BLK: d = 6.16/day, sd = 2.49, L = 21 days, sL = 4 days, 95% service (z = 1.645).
SS = 1.645 x sqrt(21 x 2.49² + 6.16² x 4²) = 45, ROP = 6.16 x 21 + 45 = 174. Position 150 is below 174, so order up to 174 + 6.16 x 7 = 217: need 67, raised to the MOQ of 100, rounded up to packs of 24 = **120**.

ABC classes rank SKUs by units sold (or revenue) in the same window. A SKU is **A** while the SKUs ranked above it hold less than 80% of the total, **B** below 95%, otherwise **C** (change with `--abc-cuts 70,90`). SKUs with no sales are C.

All formulas are listed at the top of [`core.py`](src/reorder_point/core.py) and covered by hand-calculated tests.

## Compared with the inspiration

Built from scratch after looking at notebook-style inventory projects on GitHub such as [durak2005/dynamic-safety-stock-simulator](https://github.com/durak2005/dynamic-safety-stock-simulator) and [hasancrty/inventory-abc-xyz-eoq-analysis](https://github.com/hasancrty/inventory-abc-xyz-eoq-analysis). They are great for learning and analysis; this project aims at a repeatable weekly command.

| | reorder-point | Notebook projects above |
|---|---|---|
| Runs on your own sales CSV with one command | ✅ | see project |
| Lead-time variability in safety stock | ✅ | see project |
| MOQ and pack-size rounding | ✅ | see project |
| CSV / JSON output for automation | ✅ | see project |
| ABC classification | ✅ units or revenue | ✅ per their descriptions |
| Simulation, forecasting models, XYZ, EOQ | ❌ (roadmap: EOQ) | ✅ per their descriptions |
| Zero dependencies, tested, CI | ✅ | see project |

Prefer a spreadsheet? The paid *Small Shop Inventory & Reorder Tracker* on [Gumroad](https://purkat.gumroad.com/l/gdtqrm) covers the same daily workflow as a spreadsheet. Built and tested in LibreOffice; not yet opened in real Excel or Google Sheets. This library is free and complete without it.

## FAQ

**Which service level should I use?** 95% is a common default. Higher means more safety stock; 99% costs much more stock than 95%. Use higher levels for key items.

**My data has returns (negative quantities).** They are netted per day and the SKU gets a note.

**Seasonal products?** The model assumes demand in the window is representative. Use `--days` to pick a window that matches the season ahead.

## Limitations

- Normal-demand model; lumpy or very intermittent demand (most days zero) will get rough safety stock.
- No forecasting or seasonality; it looks back, not forward.
- Not on PyPI yet; install from GitHub.

## Roadmap

See [ROADMAP.md](ROADMAP.md): EOQ, intermittent-demand warning, XLSX input, multiple locations.

## Related tools

By the same author: [landed-cost](https://github.com/purkat0301-sys/landed-cost) (what each unit really costs) ·
[csv-rescue](https://github.com/purkat0301-sys/csv-rescue) (fix broken CSV exports before planning) ·
[recon-kit](https://github.com/purkat0301-sys/recon-kit)

## Contributing

Issues and pull requests are welcome. `pip install -e '.[dev]' && pytest`. Formula changes need a hand-calculated test.

## License

[MIT](LICENSE)
