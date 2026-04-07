"""Generate a messy test_data.csv (1000 rows, 10 columns) for transform testing."""

from __future__ import annotations

import random
from pathlib import Path

import polars as pl

random.seed(42)

N = 1000
NAMES = ["Alice", "Bob", "Carol", "Dave", "Eve", " frank ", "GRACE", "heidi"]
CITIES = ["NYC", "LA", "Chicago", "  Boston ", "seattle", "MIAMI", None]
DEPTS = ["eng", "sales", "ops", "hr", "eng", "sales"]


def maybe_null(value, prob=0.08):
    return None if random.random() < prob else value


rows = []
for i in range(N):
    rows.append(
        {
            "id": i + 1,
            "name": maybe_null(random.choice(NAMES)),
            "age": maybe_null(random.randint(18, 80), 0.05),
            "city": maybe_null(random.choice(CITIES), 0.0),
            "department": random.choice(DEPTS),
            "salary": maybe_null(round(random.uniform(30_000, 200_000), 2), 0.10),
            "joined": f"2020-{random.randint(1,12):02d}-{random.randint(1,28):02d}",
            "active": random.choice([True, False, True]),
            "score": maybe_null(round(random.uniform(0, 100), 2), 0.07),
            "notes": maybe_null(random.choice(["  good  ", "ok", "bad", "EXCELLENT", " "]), 0.15),
        }
    )

# Inject 50 duplicate rows
for _ in range(50):
    rows.append(rows[random.randint(0, N - 1)].copy())

df = pl.DataFrame(rows)
out = Path(__file__).parent / "test_data.csv"
df.write_csv(out)
print(f"wrote {out} ({df.height} rows, {df.width} cols)")
