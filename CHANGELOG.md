# Changelog

## 0.2.0 - 2026-11-30

### Added
- ABC classification as a new `abc` column (table, CSV and JSON): Pareto classes by units sold (default) or by revenue (`--abc revenue`, units x `unit_price` from the items file). Cut-offs are set with `--abc-cuts` (default 80,95).
- `--class A|B|C` to show only some classes, and an `ABC by ...: A n, B n, C n` summary line.
- Optional `unit_price` column in the items file; the example items file now has one.
- Python API: `abc_classes()` and `add_abc()`. 3 new hand-calculated tests (13 in total).

### Changed
- CI: GitHub Actions are pinned to commit SHAs, and third-party Python packages are installed with `constraints-ci.txt` (exact versions, regenerated with `uv pip compile`). No code change.
- README Quick start now leads with the `--items` example; running without an items file treats stock as zero, so every selling SKU shows as STOCKOUT (explained in the README).

## 0.1.0 - 2026-11-29

### Added
- `reorder-point plan`: daily demand, safety stock (demand and lead-time variability), reorder point, position, days of cover.
- Order-up-to quantities with MOQ and pack size; STOCKOUT / ORDER / OK / NO_SALES statuses.
- Column auto-detection, ISO and dd.mm.yyyy dates, new-product window, table / CSV / JSON output.
- Synthetic example data with generator script; 10 tests.
