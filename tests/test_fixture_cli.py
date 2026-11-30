import csv
from datetime import date, timedelta
import json
import subprocess
import sys

from demandsense.dataset import load_panel
from demandsense.io import sha256


def cli(*args):
    return subprocess.run([sys.executable, "-m", "demandsense", *map(str, args)],
                          check=True, capture_output=True, text=True)


def test_tiny_fixture_and_baseline(tmp_path):
    fixture = tmp_path / "fixture.csv"
    generated = json.loads(cli("generate", "--profile", "tiny", "--output", fixture).stdout)
    second = tmp_path / "second.csv"
    cli("generate", "--profile", "tiny", "--output", second)
    assert generated["sha256"] == sha256(second) == sha256(fixture)
    assert len(load_panel(fixture)) == generated["rows"] == 504
    result = json.loads(cli("baseline", "--input", fixture).stdout)
    with fixture.open(newline="") as stream:
        sales = {(row["store"], row["sku"], date.fromisoformat(row["date"])): int(row["sales"])
                 for row in csv.DictReader(stream)}
    errors = [abs(actual - sales[store, sku, day - timedelta(days=7)])
              for (store, sku, day), actual in sales.items() if day >= date(2024, 3, 18)]
    assert result == {"model": "seasonal_naive", "observations": 42,
                      "sales_mae": sum(errors) / len(errors)}
