import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from reorder_point import Item, abc_classes, add_abc, daily_demand, load_items, load_sales, plan, z_for
from reorder_point.cli import main
from reorder_point.core import parse_date

EX = Path(__file__).resolve().parents[1] / "examples"
D0 = date(2026, 1, 1)


def sales_from(qtys, sku="A"):
    return [(D0 + timedelta(days=i), sku, q) for i, q in enumerate(qtys) if q]


def test_z_values():
    assert z_for(95) == pytest.approx(1.6449, abs=1e-4)
    assert z_for(0.98) == pytest.approx(2.0537, abs=1e-4)
    with pytest.raises(ValueError):
        z_for(40)


def test_zero_fill_and_window():
    s = sales_from([2, 0, 4])
    assert daily_demand(s, "A", D0, D0 + timedelta(days=3)) == [2, 0, 4, 0]


def test_formula_matches_hand_calculation():
    qtys = [4, 6] * 15  # 30 days, mean 5, sample sd = sqrt(30/29)
    items = {"A": Item("A", lead_time_days=10, lead_time_std=2, on_hand=100)}
    p = plan(sales_from(qtys), items, days=30, service_level=95)[0]
    sd = math.sqrt(30 / 29)
    ss = z_for(0.95) * math.sqrt(10 * sd ** 2 + 25 * 4)
    assert p.avg_daily == 5 and p.std_daily == pytest.approx(sd)
    assert p.safety_stock == pytest.approx(ss)
    assert p.reorder_point == pytest.approx(50 + ss)
    assert p.days_of_cover == 20 and p.status == "OK" and p.order_qty == 0


def test_order_moq_and_pack_size():
    qtys = [5] * 30
    it = Item("A", lead_time_days=10, on_hand=20, on_order=10, moq=40, pack_size=12)
    p = plan(sales_from(qtys), {"A": it}, days=30, review_period=7)[0]
    # constant demand: SS 0, ROP 50, order-up-to 85, need 55 -> pack 12 -> 60
    assert p.safety_stock == 0 and p.reorder_point == 50
    assert p.status == "ORDER" and p.order_qty == 60
    it.moq = 100
    assert plan(sales_from(qtys), {"A": it}, days=30)[0].order_qty == 108


def test_statuses_and_backorders():
    s = sales_from([3] * 20) + [(D0, "B", 1)]
    items = {"A": Item("A", on_hand=0), "B": Item("B", on_hand=5), "C": Item("C", on_hand=9)}
    got = {p.sku: p.status for p in plan(s, items, days=20)}
    assert got == {"A": "STOCKOUT", "B": "OK", "C": "NO_SALES"}
    p = plan(s, {"A": Item("A", on_hand=500, backorders=480)}, days=20)[0]
    assert p.position == 20 and p.status == "ORDER"


def test_new_product_window_shortened():
    s = sales_from([0] * 20 + [2] * 10)
    p = plan(s, days=30)[0]
    assert p.days == 10 and p.avg_daily == 2
    assert "window shortened" in p.notes[0]


def test_default_lead_time_override_only_for_unknown_skus():
    s = sales_from([1] * 10) + sales_from([1] * 10, sku="B")
    ps = {p.sku: p for p in plan(s, {"A": Item("A", lead_time_days=5)}, days=10, lead_time_days=30)}
    assert ps["A"].lead_time_days == 5 and ps["B"].lead_time_days == 30
    assert "defaults used" in ps["B"].notes[0]


def test_loaders(tmp_path):
    f = tmp_path / "s.csv"
    f.write_text("\ufeffOrder_Date,Product,Units\n01.02.2026,X,\"2,5\"\n\n", encoding="utf-8")
    assert load_sales(f) == [(date(2026, 2, 1), "X", 2.5)]
    bad = tmp_path / "b.csv"
    bad.write_text("when,sku,qty\n", encoding="utf-8")
    with pytest.raises(ValueError, match="column not found"):
        load_sales(bad)
    assert parse_date("2026-03-04 10:00:00") == date(2026, 3, 4)
    items = load_items(EX / "items.csv")
    assert items["TEE-M"].service_level == 98 and items["MUG-BLK"].pack_size == 24


def test_cli_example(tmp_path, capsys):
    out = tmp_path / "plan.csv"
    assert main(["plan", str(EX / "sales.csv"), "--items", str(EX / "items.csv"), "-o", str(out)]) == 0
    text = capsys.readouterr().out
    assert "STOCKOUT 1, ORDER 1, OK 3, NO_SALES 1" in text
    rows = {r["sku"]: r for r in csv.DictReader(out.open())}
    assert rows["MUG-BLK"]["order_qty"] == "120.0" and rows["MUG-BLK"]["reorder_point"] == "174"
    assert rows["CAP-01"]["status"] == "STOCKOUT"


def test_cli_json_only_actions_and_errors(capsys, tmp_path):
    assert main(["plan", str(EX / "sales.csv"), "--items", str(EX / "items.csv"), "--only-actions", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["sku"] for r in rows] == ["CAP-01", "MUG-BLK"]
    assert main(["plan", str(tmp_path / "missing.csv")]) == 2
    assert "error:" in capsys.readouterr().err


def test_abc_classes_hand_calculated():
    # total 100: X 70 (share before 0% -> A), Y 15 (70% -> A), Z 10 (85% -> B), W 5 (95% -> C), V 0 -> C
    got = abc_classes({"X": 70, "Y": 15, "Z": 10, "W": 5, "V": 0})
    assert got == {"X": "A", "Y": "A", "Z": "B", "W": "C", "V": "C"}
    # cuts 50/90: Y has 70% before it -> B, Z has 85% -> B, W has 95% -> C
    assert abc_classes({"X": 70, "Y": 15, "Z": 10, "W": 5}, 0.5, 0.9) == {"X": "A", "Y": "B", "Z": "B", "W": "C"}
    assert abc_classes({"B": 1, "A": 1}, 0.4, 0.9) == {"A": "A", "B": "B"}  # ties broken by SKU name
    assert abc_classes({"A": 0}) == {"A": "C"}
    with pytest.raises(ValueError):
        abc_classes({"A": 1}, 0.9, 0.8)


def test_add_abc_by_revenue_and_missing_price():
    s = sales_from([10] * 10, "A") + sales_from([1] * 10, "B") + sales_from([1] * 10, "C")
    items = {"A": Item("A", unit_price=1), "B": Item("B", unit_price=50), "C": Item("C")}
    ps = {p.sku: p for p in add_abc(plan(s, items, days=10), items, "revenue")}
    # revenue: B 500, A 100, C 0 -> B is A-class, A has 500/600 = 83% before it -> B-class
    assert (ps["B"].abc, ps["A"].abc, ps["C"].abc) == ("A", "B", "C")
    assert ps["B"].abc_value == 500 and "no unit_price" in ps["C"].notes[-1]
    units = {p.sku: p.abc for p in add_abc(plan(s, items, days=10), items, "units")}
    assert units["A"] == "A"


def test_cli_abc_column_filter_and_errors(tmp_path, capsys):
    args = ["plan", str(EX / "sales.csv"), "--items", str(EX / "items.csv")]
    assert main(args + ["--abc", "revenue", "--json"]) == 0
    rows = {r["sku"]: r for r in json.loads(capsys.readouterr().out)}
    assert rows["MUG-BLK"]["abc"] == "A" and rows["SCARF-01"]["abc"] == "C"
    assert main(args + ["--class", "C"]) == 0
    out = capsys.readouterr().out
    assert "SCARF-01" in out and "MUG-BLK" not in out
    no_price = tmp_path / "items.csv"
    no_price.write_text("sku,on_hand\nA,1\n")
    assert main(["plan", str(EX / "sales.csv"), "--items", str(no_price), "--abc", "revenue"]) == 2
    assert main(args + ["--abc-cuts", "95,80"]) == 2
