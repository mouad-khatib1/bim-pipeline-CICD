"""Generate the lab's checkout CSV files (deterministic: same seed, same files, same answers).

    python tools/generate_data.py          # run from app/

Writes:
  data/landing/checkout_2026_09.csv        September: the data already in production (+ planted dirt)
  data/incoming/checkout_2026_10_w1.csv    October week 1: "new data arrives" (mostly clean)
  data/incoming/checkout_2026_10_w2.csv    October week 2: the new Rabat store is not in the reference data yet
"""

from __future__ import annotations

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data"
COLUMNS = ["order_id", "store_id", "product_id", "quantity", "checkout_at"]
STORES = [1, 2, 3, 4, 5, 6]
STORE_WEIGHTS = [1.4, 1.2, 1.0, 0.8, 0.9, 0.7]
PRODUCTS = list(range(1, 26))
HOURS = list(range(8, 22))
HOUR_WEIGHTS = [2, 3, 4, 4, 5, 6, 4, 3, 3, 4, 6, 7, 5, 2]

rng = random.Random(2026)


def orders_for(day: date, n_orders: int, stores: list[int], weights: list[float]) -> list[list[str]]:
    rows = []
    for i in range(1, n_orders + 1):
        store = rng.choices(stores, weights)[0]
        hour = rng.choices(HOURS, HOUR_WEIGHTS)[0]
        ts = datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), rng.randint(0, 59))
        order_id = f"ord_{day:%Y%m%d}_{i}"
        for product in rng.sample(PRODUCTS, rng.randint(1, 4)):
            rows.append([order_id, str(store), str(product), str(rng.randint(1, 5)), ts.strftime("%Y-%m-%d %H:%M:%S")])
    return rows


def month(start: date, n_days: int, stores: list[int], weights: list[float]) -> list[list[str]]:
    rows = []
    for d in range(n_days):
        day = start + timedelta(days=d)
        rows += orders_for(day, 45 if day.weekday() >= 4 else 32, stores, weights)
    return rows


def write(path: Path, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"{path.relative_to(ROOT.parent)}: {len(rows)} rows")


def main() -> None:
    september = month(date(2026, 9, 1), 30, STORES, STORE_WEIGHTS)
    september += september[100:104]  # 4 lines re-sent by a POS terminal (exact duplicates)
    september += [
        ["ord_20260915_999", "1", "3", "2", "15/09/2026 10:00"],  # wrong date format
        ["ord_20260916_999", "2", "99", "1", "2026-09-16 11:00:00"],  # unknown product
        ["ord_20260917_999", "3", "4", "0", "2026-09-17 12:00:00"],  # quantity 0
    ]
    write(ROOT / "landing" / "checkout_2026_09.csv", september)

    week1 = month(date(2026, 10, 1), 7, STORES, STORE_WEIGHTS)
    week1 += week1[10:12]
    week1 += [["ord_20261003_999", "4", "7", "-2", "2026-10-03 18:00:00"]]
    write(ROOT / "incoming" / "checkout_2026_10_w1.csv", week1)

    # BIM opens store 7 (Rabat Agdal) on 8 October: the POS sends its sales, the reference table doesn't know it yet.
    week2 = month(date(2026, 10, 8), 7, STORES + [7], STORE_WEIGHTS + [1.3])
    write(ROOT / "incoming" / "checkout_2026_10_w2.csv", week2)


if __name__ == "__main__":
    main()
