"""Unit tests: each transformation rule on tiny hand-made data, plus one end-to-end run."""

import json
from pathlib import Path

import pandas as pd
import pytest

from bim_pipeline.pipeline import clean, main, quality_checks, transform

PRODUCTS = pd.DataFrame({"product_id": [1, 2], "category": ["Epicerie", "Frais"], "unit_price": [32.0, 5.5]})
STORES = pd.DataFrame(
    {"store_id": [1, 2], "store_name": ["BIM Maarif", "BIM Tanger"], "city": ["Casablanca", "Tanger"]}
)


def raw(*rows, file="test.csv"):
    """Build a frame exactly like extract() returns it: every column is text."""
    cols = ["order_id", "store_id", "product_id", "quantity", "checkout_at"]
    return pd.DataFrame(rows, columns=cols, dtype=str).assign(source_file=file)


def test_resent_lines_are_removed():
    df = raw(*[("o1", "1", "1", "2", "2026-09-01 10:00:00")] * 3)
    valid, rejected = clean(df, PRODUCTS, STORES)
    assert len(valid) == 1
    assert rejected.empty


def test_same_order_different_products_are_kept():
    df = raw(("o1", "1", "1", "2", "2026-09-01 10:00:00"), ("o1", "1", "2", "1", "2026-09-01 10:00:00"))
    valid, _ = clean(df, PRODUCTS, STORES)
    assert len(valid) == 2


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        (("o1", "1", "1", "2", "01/09/2026 10:00"), "invalid checkout_at"),
        (("o1", "1", "1", "2", ""), "invalid checkout_at"),
        (("o1", "9", "1", "2", "2026-09-01 10:00:00"), "unknown store"),
        (("o1", "1", "99", "2", "2026-09-01 10:00:00"), "unknown product"),
        (("o1", "1", "1", "0", "2026-09-01 10:00:00"), "quantity <= 0"),
        (("o1", "1", "1", "-3", "2026-09-01 10:00:00"), "quantity <= 0"),
        (("o1", "1", "1", "two", "2026-09-01 10:00:00"), "quantity <= 0"),
    ],
)
def test_broken_lines_go_to_quarantine(row, reason):
    valid, rejected = clean(raw(row), PRODUCTS, STORES)
    assert valid.empty
    assert rejected["reject_reason"].tolist() == [reason]


def test_revenue_is_quantity_times_unit_price():
    df = raw(("o1", "1", "1", "3", "2026-09-01 10:00:00"), ("o2", "1", "2", "2", "2026-09-01 11:00:00"))
    valid, _ = clean(df, PRODUCTS, STORES)
    daily = transform(valid, PRODUCTS, STORES)
    assert daily.set_index("category")["revenue"].to_dict() == {"Epicerie": 96.0, "Frais": 11.0}


def test_one_row_per_day_store_category_and_orders_are_counted_once():
    df = raw(
        ("o1", "1", "1", "1", "2026-09-01 10:00:00"),
        ("o2", "1", "1", "2", "2026-09-01 18:00:00"),
        ("o3", "2", "1", "1", "2026-09-02 09:00:00"),
    )
    valid, rejected = clean(df, PRODUCTS, STORES)
    daily = transform(valid, PRODUCTS, STORES)
    assert len(daily) == 2
    assert daily.loc[0, "orders"] == 2
    assert daily.loc[0, "items"] == 3
    assert quality_checks(df, daily, rejected) == []


def test_quality_gate_is_per_file():
    good = raw(*[(f"o{i}", "1", "1", "1", "2026-09-01 10:00:00") for i in range(98)], file="good.csv")
    bad = raw(
        ("x1", "7", "1", "1", "2026-09-01 10:00:00"),  # store 7 is unknown
        ("x2", "1", "1", "1", "2026-09-01 10:00:00"),
        file="bad.csv",
    )
    df = pd.concat([good, bad], ignore_index=True)  # 1% broken overall, 50% in bad.csv
    valid, rejected = clean(df, PRODUCTS, STORES)
    failures = quality_checks(df, transform(valid, PRODUCTS, STORES), rejected)
    assert len(failures) == 1
    assert failures[0].startswith("bad.csv")


def test_end_to_end(tmp_path: Path):
    landing, reference, output = tmp_path / "landing", tmp_path / "reference", tmp_path / "output"
    landing.mkdir()
    reference.mkdir()
    raw(("o1", "1", "1", "2", "2026-09-01 10:00:00")).drop(columns="source_file").to_csv(landing / "a.csv", index=False)
    PRODUCTS.to_csv(reference / "products.csv", index=False)
    STORES.to_csv(reference / "stores.csv", index=False)

    code = main(["--landing", str(landing), "--reference", str(reference), "--output", str(output)])

    assert code == 0
    for name in ["daily_store_revenue.csv", "quarantine.csv", "summary.md", "run_metadata.json", "index.html"]:
        assert (output / name).exists()


def test_report_shows_environment_and_commit(tmp_path: Path, monkeypatch):
    """The smoke test and the monitor read run_metadata.json; the HTML page is what production serves."""
    landing, reference, output = tmp_path / "landing", tmp_path / "reference", tmp_path / "output"
    landing.mkdir()
    reference.mkdir()
    raw(("o1", "1", "1", "3", "2026-09-01 10:00:00")).drop(columns="source_file").to_csv(landing / "a.csv", index=False)
    PRODUCTS.to_csv(reference / "products.csv", index=False)
    STORES.to_csv(reference / "stores.csv", index=False)
    monkeypatch.setenv("BIM_ENV", "prod")
    monkeypatch.setenv("GIT_SHA", "1a2b3c4d5e6f")

    main(["--landing", str(landing), "--reference", str(reference), "--output", str(output)])

    meta = json.loads((output / "run_metadata.json").read_text(encoding="utf-8"))
    assert (meta["env"], meta["git_sha"], meta["failures"]) == ("prod", "1a2b3c4", [])
    page = (output / "index.html").read_text(encoding="utf-8")
    assert "BIM Maarif" in page and "96.00" in page and "1a2b3c4" in page
