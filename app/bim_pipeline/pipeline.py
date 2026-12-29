"""BIM daily revenue pipeline.

landing/*.csv (checkout lines sent by the POS) + reference/ (products, stores)
    -> extract -> clean (dedup + quarantine) -> transform (revenue per day, store, category) -> quality gate -> output/

Exit code 0 = every quality check passed, 1 = at least one failed. That exit code is what turns a CI step red.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from bim_pipeline.report import write_outputs

MAX_REJECT_RATE = 0.02  # a source file with more than 2% broken lines blocks the release
COLUMNS = ["order_id", "store_id", "product_id", "quantity", "checkout_at"]


def extract(landing_dir: Path) -> pd.DataFrame:
    """Read every CSV of the landing folder as text, tagged with its source file."""
    files = sorted(landing_dir.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"no CSV file in {landing_dir}")
    frames = [pd.read_csv(f, dtype=str, keep_default_na=False).assign(source_file=f.name) for f in files]
    raw = pd.concat(frames, ignore_index=True)
    missing = set(COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    return raw


def load_reference(reference_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    products = pd.read_csv(reference_dir / "products.csv")
    stores = pd.read_csv(reference_dir / "stores.csv")
    return products, stores


def clean(raw: pd.DataFrame, products: pd.DataFrame, stores: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Drop re-sent lines, type the columns, send every broken line to quarantine with its reason."""
    df = raw.drop_duplicates(subset=["order_id", "product_id"]).copy()
    df["checkout_ts"] = pd.to_datetime(df["checkout_at"], format="%Y-%m-%d %H:%M:%S", errors="coerce")
    df["store_key"] = pd.to_numeric(df["store_id"], errors="coerce")
    df["product_key"] = pd.to_numeric(df["product_id"], errors="coerce")
    df["qty"] = pd.to_numeric(df["quantity"], errors="coerce")

    rules = [  # first matching rule wins
        ("invalid checkout_at", df["checkout_ts"].isna()),
        ("unknown store", ~df["store_key"].isin(stores["store_id"])),
        ("unknown product", ~df["product_key"].isin(products["product_id"])),
        ("quantity <= 0", ~(df["qty"] > 0)),
    ]
    df["reject_reason"] = None
    for reason, mask in rules:
        df.loc[mask & df["reject_reason"].isna(), "reject_reason"] = reason

    rejected = df[df["reject_reason"].notna()][COLUMNS + ["source_file", "reject_reason"]]
    valid = df[df["reject_reason"].isna()].copy()
    valid = valid.assign(
        store_id=valid["store_key"].astype(int),
        product_id=valid["product_key"].astype(int),
        quantity=valid["qty"].astype(int),
        checkout_at=valid["checkout_ts"],
    )[["order_id", "store_id", "product_id", "quantity", "checkout_at", "source_file"]]
    return valid.reset_index(drop=True), rejected.reset_index(drop=True)


def transform(valid: pd.DataFrame, products: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    """One row per (sales_date, store, category): orders, items sold, revenue in MAD."""
    lines = valid.merge(products[["product_id", "category", "unit_price"]], on="product_id").merge(
        stores[["store_id", "store_name", "city"]], on="store_id"
    )
    lines["revenue"] = lines["quantity"] * lines["unit_price"]
    lines["sales_date"] = lines["checkout_at"].dt.date
    daily = (
        lines.groupby(["sales_date", "store_id", "store_name", "city", "category"], as_index=False)
        .agg(orders=("order_id", "nunique"), items=("quantity", "sum"), revenue=("revenue", "sum"))
        .sort_values(["sales_date", "store_id", "category"])
    )
    daily["revenue"] = daily["revenue"].round(2)
    return daily.reset_index(drop=True)


def quality_checks(raw: pd.DataFrame, daily: pd.DataFrame, rejected: pd.DataFrame) -> list[str]:
    """Data tests on the real output. Empty list = release allowed."""
    failures = []
    per_file_total = raw.groupby("source_file").size()
    per_file_rejected = rejected.groupby("source_file").size().reindex(per_file_total.index, fill_value=0)
    for name, rate in (per_file_rejected / per_file_total).items():
        if rate > MAX_REJECT_RATE:
            failures.append(f"{name}: {rate:.1%} of lines rejected (max {MAX_REJECT_RATE:.0%})")
    if daily.empty:
        failures.append("no valid sale at all")
    if (daily["revenue"] < 0).any():
        failures.append("negative revenue")
    if daily.duplicated(["sales_date", "store_id", "category"]).any():
        failures.append("duplicate (sales_date, store_id, category) rows")
    return failures


def run(landing_dir: Path, reference_dir: Path, output_dir: Path) -> dict:
    raw = extract(landing_dir)
    products, stores = load_reference(reference_dir)
    valid, rejected = clean(raw, products, stores)
    daily = transform(valid, products, stores)
    failures = quality_checks(raw, daily, rejected)
    stats = {
        "files": int(raw["source_file"].nunique()),
        "raw_lines": len(raw),
        "duplicates_removed": len(raw) - len(valid) - len(rejected),
        "valid_lines": len(valid),
        "rejected_lines": len(rejected),
        "daily_rows": len(daily),
        "revenue_mad": float(daily["revenue"].sum()),
        "failures": failures,
    }
    write_outputs(output_dir, daily, rejected, stats)
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BIM daily revenue pipeline")
    parser.add_argument("--landing", default="data/landing", type=Path)
    parser.add_argument("--reference", default="data/reference", type=Path)
    parser.add_argument("--output", default="output", type=Path)
    args = parser.parse_args(argv)

    stats = run(args.landing, args.reference, args.output)
    print(
        f"{stats['files']} file(s), {stats['raw_lines']} lines -> {stats['valid_lines']} valid, "
        f"{stats['rejected_lines']} quarantined, {stats['duplicates_removed']} duplicates, "
        f"revenue {stats['revenue_mad']:,.2f} MAD"
    )
    for failure in stats["failures"]:
        print(f"QUALITY CHECK FAILED: {failure}", file=sys.stderr)
    return 1 if stats["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
