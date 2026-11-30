"""Versioned synthetic demand and strict daily panel validation."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .io import atomic_write, json_bytes, sha256

GENERATOR = "demandsense-synthetic-v1"
COLUMNS = ("date", "store", "sku", "promotion", "available_units", "sales", "latent_demand")
FIRST_DATE = date(2024, 1, 1)


@dataclass(frozen=True)
class Fixture:
    stores: int
    skus: int
    days: int
    seed: int = 41

    def __post_init__(self):
        if not (1 <= self.stores <= 20 and 1 <= self.skus <= 100):
            raise ValueError("stores must be 1–20 and SKUs must be 1–100")
        if not (1 <= self.days <= 730) or self.stores * self.skus * self.days > 120_000:
            raise ValueError("use 1–730 days and at most 120,000 fixture rows")
        if not 0 <= self.seed < 2**64:
            raise ValueError("seed must be an unsigned 64-bit integer")


PROFILES = {
    "tiny": Fixture(2, 3, 84),
    "default": Fixture(4, 12, 224),
    "large": Fixture(5, 20, 280),
}


def generate(config: Fixture) -> pd.DataFrame:
    rng = np.random.default_rng(config.seed)
    calendar = pd.date_range(FIRST_DATE, periods=config.days, freq="D")
    weekday = np.array([0.84, 0.88, 0.98, 0.96, 1.11, 1.40, 1.22])
    trend = np.linspace(0.86, 1.22, config.days)
    sku_rates = rng.uniform(4, 21, size=config.skus)
    panels = []
    for store, multiplier in enumerate(rng.uniform(0.8, 1.25, size=config.stores), start=1):
        for sku, rate in enumerate(sku_rates, start=1):
            base = rate * multiplier
            intermittent = sku % 4 == 0
            promo = rng.binomial(1, 0.15, config.days)
            activation = rng.random(config.days) < (0.28 + 0.34 * promo) if intermittent else 1
            mean = base * weekday[calendar.dayofweek] * trend * (1 + 0.75 * promo)
            demand = rng.poisson(mean) * activation
            shelf = rng.poisson(base * (1.65 + 0.48 * promo) + 3)
            supply_gap = rng.random(config.days) < 0.10
            shelf[supply_gap] = rng.integers(0, max(2, int(base * 0.4)), size=supply_gap.sum())
            panels.append(pd.DataFrame(dict(zip(COLUMNS, (
                calendar, f"S{store:02}", f"SKU-{sku:03}", promo, shelf,
                np.minimum(demand, shelf), demand,
            )))))
    return pd.concat(panels, ignore_index=True)


def write_fixture(config: Fixture, path: Path) -> dict:
    frame = generate(config)
    atomic_write(path, frame.to_csv(index=False, lineterminator="\n", date_format="%Y-%m-%d").encode())
    provenance = {
        "generator": GENERATOR,
        "source": "Original synthetic data. No third-party records.",
        "config": asdict(config),
        "schema": dict(zip(COLUMNS, ("ISO date", "store ID", "SKU ID", "0 or 1",
                                      "nonnegative units", "nonnegative units", "nonnegative units"))),
        "start": FIRST_DATE.isoformat(),
        "end": (FIRST_DATE + timedelta(days=config.days - 1)).isoformat(),
        "rows": len(frame),
        "sha256": sha256(path),
    }
    atomic_write(path.with_suffix(".provenance.json"), json_bytes(provenance))
    return provenance


def load_panel(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype="string", keep_default_na=False, nrows=120_001)
    if tuple(frame.columns) != COLUMNS or frame.empty or not isinstance(frame.index, pd.RangeIndex):
        raise ValueError(f"expected a nonempty CSV with columns {', '.join(COLUMNS)}")
    if len(frame) > 120_000:
        raise ValueError("panel exceeds 120,000 rows")
    for field in ("store", "sku"):
        if not frame[field].str.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}").all():
            raise ValueError(f"invalid {field} ID")
    if not frame["date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
        raise ValueError("dates must use YYYY-MM-DD")
    frame["date"] = pd.to_datetime(frame["date"], format="%Y-%m-%d", errors="raise")
    for field in COLUMNS[3:]:
        if not frame[field].str.fullmatch(r"\d{1,7}").all():
            raise ValueError(f"{field} must contain nonnegative integers of at most seven digits")
        frame[field] = frame[field].astype("int64")
    if (frame.promotion > 1).any():
        raise ValueError("promotion must be 0 or 1")
    if not frame.sales.eq(np.minimum(frame.latent_demand, frame.available_units)).all():
        raise ValueError("sales must equal min(latent demand, available units)")
    if frame.duplicated(["store", "sku", "date"]).any():
        raise ValueError("duplicate store/SKU/date")
    groups = frame.groupby(["store", "sku"])["date"].agg(["min", "max", "size"])
    first, last = frame.date.min(), frame.date.max()
    days = (last - first).days + 1
    if not (groups["min"].eq(first) & groups["max"].eq(last) & groups["size"].eq(days)).all():
        raise ValueError("each store/SKU must cover the same complete daily calendar")
    return frame.sort_values(["date", "store", "sku"], ignore_index=True)
