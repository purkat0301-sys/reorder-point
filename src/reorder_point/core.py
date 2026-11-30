"""Inventory math.

For each SKU, over a window of N days ending at the as-of date
(days without sales count as zero demand; for a SKU whose first sale falls
inside the window, the window starts at that first sale):

    d   = average daily demand
    sd  = standard deviation of daily demand (sample)
    L   = lead time in days, sL = its standard deviation (optional)
    z   = NormalDist().inv_cdf(service level)

    safety stock    SS  = z * sqrt(L * sd^2 + d^2 * sL^2)
    reorder point   ROP = d * L + SS
    position            = on_hand + on_order - backorders
    days of cover       = on_hand / d
    order-up-to         = ROP + d * review_period
    suggested order     = order-up-to - position, at least MOQ, rounded up to pack size
                          (only when position <= ROP)

ABC classification (Pareto), over the same window:
    value per SKU       = units sold, or units sold * unit_price (basis "revenue")
    sort by value, largest first (ties by SKU name); share_before = cumulative share
    of the SKUs ranked above. A if share_before < a_cut (default 80%),
    B if share_before < b_cut (default 95%), else C. SKUs with zero value are C.
    So the SKU that crosses the 80% line is still A, and the top SKU is always A.
"""
from __future__ import annotations

import csv
import math
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import NormalDist

DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")


def z_for(service_level: float) -> float:
    """z-score for a cycle service level given as 0.95 or 95."""
    s = float(service_level)
    if s > 1:
        s /= 100
    if not 0.5 <= s < 1:
        raise ValueError(f"service level must be between 50% and 99.99%, got {service_level}")
    return NormalDist().inv_cdf(s)


def parse_date(text: str, fmt: str | None = None) -> date:
    text = text.strip()
    if fmt:
        return datetime.strptime(text, fmt).date()
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(text, f).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        raise ValueError(f"cannot parse date {text!r}; pass --date-format") from None


def num(text, name="value", default=0.0) -> float:
    if text is None or str(text).strip() == "":
        return default
    s = str(text).strip().replace(" ", "").replace("\u00a0", "")
    if s.endswith("%"):
        return float(s[:-1]) / 100
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        raise ValueError(f"{name}: not a number: {text!r}") from None


def _pick(header: list[str], wanted: str | None, candidates: tuple[str, ...]) -> str:
    low = {h.strip().lower(): h for h in header}
    for c in ((wanted,) if wanted else candidates):
        if c and c.strip().lower() in low:
            return low[c.strip().lower()]
    raise ValueError(f"column not found; tried {', '.join(c for c in ((wanted,) if wanted else candidates) if c)}; "
                     f"header is {', '.join(header)}")


def load_sales(path, date_col=None, sku_col=None, qty_col=None, date_format=None):
    """Return list of (date, sku, qty). Column names are matched case-insensitively."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        dc = _pick(header, date_col, ("date", "order_date", "day", "created_at"))
        sc = _pick(header, sku_col, ("sku", "product", "item", "product_id"))
        qc = _pick(header, qty_col, ("qty", "quantity", "units", "count"))
        rows = []
        for i, r in enumerate(reader, start=2):
            if not (r.get(dc) or "").strip():
                continue
            try:
                rows.append((parse_date(r[dc], date_format), r[sc].strip(), num(r[qc], "qty")))
            except (ValueError, TypeError) as e:
                raise ValueError(f"{path}:{i}: {e}") from None
    return rows


@dataclass
class Item:
    sku: str
    lead_time_days: float = 14
    lead_time_std: float = 0
    on_hand: float = 0
    on_order: float = 0
    backorders: float = 0
    moq: float = 0
    pack_size: float = 1
    service_level: float | None = None
    review_period: float | None = None
    unit_price: float | None = None


def load_items(path) -> dict[str, Item]:
    items = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for i, r in enumerate(csv.DictReader(fh), start=2):
            r = {k.strip().lower(): v for k, v in r.items() if k}
            sku = (r.get("sku") or "").strip()
            if not sku:
                continue
            try:
                kw = {}
                for f in ("lead_time_days", "lead_time_std", "on_hand", "on_order", "backorders", "moq", "pack_size"):
                    if (r.get(f) or "").strip():
                        kw[f] = num(r[f], f)
                for f in ("service_level", "review_period", "unit_price"):
                    if (r.get(f) or "").strip():
                        kw[f] = num(r[f], f)
                items[sku] = Item(sku=sku, **kw)
            except ValueError as e:
                raise ValueError(f"{path}:{i}: {e}") from None
    return items


def daily_demand(sales, sku: str, start: date, end: date) -> list[float]:
    """Daily totals for one SKU from start to end inclusive, zero-filled."""
    days = (end - start).days + 1
    series = [0.0] * days
    for d, s, q in sales:
        if s == sku and start <= d <= end:
            series[(d - start).days] += q
    return series


@dataclass
class Plan:
    sku: str
    days: int
    total_sold: float
    avg_daily: float
    std_daily: float
    lead_time_days: float
    service_level: float
    z: float
    safety_stock: float
    reorder_point: float
    on_hand: float
    position: float
    days_of_cover: float | None
    order_qty: float
    status: str
    notes: list[str] = field(default_factory=list)
    abc: str = ""
    abc_value: float = 0.0

    def rounded(self) -> dict:
        d = asdict(self)
        for k in ("avg_daily", "std_daily", "z"):
            d[k] = round(d[k], 2)
        for k in ("safety_stock", "reorder_point"):
            d[k] = math.ceil(d[k] - 1e-9)
        d["days_of_cover"] = None if d["days_of_cover"] is None else round(d["days_of_cover"], 1)
        d["service_level"] = round(d["service_level"], 4)
        d["abc_value"] = round(d["abc_value"], 2)
        d["notes"] = "; ".join(d["notes"])
        return d


def _round_up(x: float, step: float) -> float:
    if step and step > 0:
        return math.ceil(x / step - 1e-9) * step
    return math.ceil(x - 1e-9)


def plan(sales, items: dict[str, Item] | None = None, *, days: int = 90, as_of: date | None = None,
         service_level: float = 0.95, lead_time_days: float | None = None, review_period: float = 0,
         skus: list[str] | None = None) -> list[Plan]:
    items = dict(items or {})
    if days < 2:
        raise ValueError("window must be at least 2 days")
    if not sales and not items:
        return []
    end = as_of or max(d for d, _, _ in sales)
    start = end - timedelta(days=days - 1)
    names = skus or sorted({s for _, s, _ in sales} | set(items))
    out = []
    for sku in names:
        it = items.get(sku) or Item(sku=sku)
        notes = []
        if sku not in items and items:
            notes.append("not in items file, defaults used")
        L = lead_time_days if lead_time_days is not None and sku not in items else it.lead_time_days
        sl = it.service_level if it.service_level is not None else service_level
        sl = sl / 100 if sl > 1 else sl
        z = z_for(sl)
        rp = it.review_period if it.review_period is not None else review_period
        first = min((dt for dt, s, _ in sales if s == sku), default=None)
        begin = start
        if first and start < first <= end - timedelta(days=1):
            begin = first
            notes.append(f"sales start {first.isoformat()}, window shortened to {(end - first).days + 1} days")
        series = daily_demand(sales, sku, begin, end)
        n = len(series)
        total = sum(series)
        d = total / n
        sd = math.sqrt(sum((x - d) ** 2 for x in series) / (n - 1))
        if any(x < 0 for x in series):
            notes.append("net returns on some days")
        ss = z * math.sqrt(L * sd ** 2 + d ** 2 * it.lead_time_std ** 2)
        rop = d * L + ss
        position = it.on_hand + it.on_order - it.backorders
        cover = it.on_hand / d if d > 0 else None
        order = 0.0
        if d <= 0:
            status = "NO_SALES"
        elif it.on_hand <= 0:
            status = "STOCKOUT"
        elif position <= rop:
            status = "ORDER"
        else:
            status = "OK"
        if status in ("ORDER", "STOCKOUT") and position <= rop:
            need = rop + d * rp - position
            order = _round_up(max(need, it.moq), it.pack_size)
        out.append(Plan(sku, n, total, d, sd, L, sl, z, ss, rop, it.on_hand, position, cover, order, status, notes))
    return out


ABC_BASES = ("units", "revenue")


def abc_classes(values: dict[str, float], a_cut: float = 0.80, b_cut: float = 0.95) -> dict[str, str]:
    """Pareto ABC classes from a value per SKU (see the module docstring)."""
    if not 0 < a_cut < b_cut <= 1:
        raise ValueError(f"ABC cut-offs must satisfy 0 < A < B <= 100%, got {a_cut:g} and {b_cut:g}")
    total = sum(v for v in values.values() if v > 0)
    out: dict[str, str] = {}
    before = 0.0
    for sku, v in sorted(values.items(), key=lambda kv: (-kv[1], kv[0])):
        if v <= 0 or total <= 0:
            out[sku] = "C"
            continue
        share = before / total
        out[sku] = "A" if share < a_cut else "B" if share < b_cut else "C"
        before += v
    return out


def add_abc(plans: list[Plan], items: dict[str, Item] | None = None, basis: str = "units",
            a_cut: float = 0.80, b_cut: float = 0.95) -> list[Plan]:
    """Fill Plan.abc and Plan.abc_value in place; returns the same list."""
    if basis not in ABC_BASES:
        raise ValueError(f"ABC basis must be one of {', '.join(ABC_BASES)}, got {basis!r}")
    items = items or {}
    values = {}
    for p in plans:
        sold = max(p.total_sold, 0.0)
        if basis == "revenue":
            price = items[p.sku].unit_price if p.sku in items else None
            if price is None:
                p.notes.append("no unit_price, revenue counted as 0 for ABC")
                price = 0.0
            values[p.sku] = sold * price
        else:
            values[p.sku] = sold
    classes = abc_classes(values, a_cut, b_cut)
    for p in plans:
        p.abc, p.abc_value = classes[p.sku], values[p.sku]
    return plans
