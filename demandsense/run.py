"""Publish deterministic, content-addressed evaluation artifacts to a local run store."""

from collections import defaultdict
import csv
from dataclasses import asdict
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

from .evaluation import Protocol, evaluate
from .forecast import FEATURES, MODEL_PARAMS
from .io import atomic_write, json_bytes, sha256

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ("summary.json", "folds.json", "forecasts.csv", "calibration.csv", "inventory.csv",
             "dashboard.json", "manifest.json")


def source_files() -> dict:
    paths = sorted((*ROOT.glob("demandsense/*.py"), *ROOT.glob("dashboard/*.*"),
                    ROOT / "Makefile", ROOT / "requirements.lock"))
    return {path.relative_to(ROOT).as_posix(): sha256(path) for path in paths}


def input_identity(path: Path, content: bytes) -> dict:
    digest = hashlib.sha256(content).hexdigest()
    sidecar = path.with_suffix(".provenance.json")
    provenance = json.loads(sidecar.read_text()) if sidecar.exists() else None
    if provenance is not None and (not isinstance(provenance, dict) or provenance.get("sha256") != digest):
        raise ValueError("fixture provenance SHA-256 differs from input CSV")
    return {"sha256": digest, "bytes": len(content), "provenance": provenance}


def write_csv(path: Path, records: list[dict]) -> None:
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def dashboard_data(run_id: str, result: dict) -> dict:
    forecasts = defaultdict(lambda: defaultdict(list))
    for row in result["forecasts"]:
        forecasts[f"{row['store']}/{row['sku']}"][row["origin"]].append(row)
    series_ledger = defaultdict(lambda: defaultdict(list))
    for row in result["ledger"]:
        series_ledger[f"{row['store']}/{row['sku']}"][row["policy"]].append({
            name: row[name] for name in ("date", "closing", "shortage", "ordered", "arrivals")
        })
    series = {key: {**info, "forecasts": dict(forecasts[key]), "inventory": dict(series_ledger[key])}
              for key, info in result["by_series"].items()}
    return {"run_id": run_id, "summary": result["summary"], "series": series}


def create_run(input_path: Path, output: Path, config: Protocol) -> dict:
    with input_path.open("rb") as stream:
        content = stream.read(32_000_001)
    if len(content) > 32_000_000:
        raise ValueError("input CSV exceeds 32 MB")
    identity = input_identity(input_path, content)
    files = source_files()
    command = ["python", "-m", "demandsense", "evaluate", "--input", "<fixture.csv>",
               "--output", "<run-store>"]
    for key, value in asdict(config).items():
        command.extend(("--" + key.replace("_", "-"), str(value)))
    versions = {line.split("==")[0]: metadata.version(line.split("==")[0])
                for line in (ROOT / "requirements.lock").read_text().splitlines() if "==" in line}
    manifest = {
        "schema_version": 1, "command": command, "config": asdict(config), "input": identity,
        "source_sha256": hashlib.sha256(json_bytes(files)).hexdigest(), "source_files": files,
        "runtime": {"python": platform.python_version(), "os": platform.system(),
                    "architecture": platform.machine(), "dependencies": versions, "compute_threads": 1},
        "forecast_baseline": "seasonal_naive: observed sales for the matching weekday one week earlier",
        "policy_baseline": "fixed_reorder_point: pre-evaluation lead-sales quantile and median weekly batch",
        "model": {"name": "HistGradientBoostingRegressor", "parameters": MODEL_PARAMS, "features": FEATURES},
    }
    run_id = hashlib.sha256(json_bytes(manifest)).hexdigest()[:24]
    output.mkdir(parents=True, exist_ok=True)
    destination = output / run_id
    with TemporaryDirectory(prefix=".staging-", dir=output) as temporary:
        staging = Path(temporary) / "run"
        staging.mkdir()
        snapshot = Path(temporary) / "fixture.csv"
        snapshot.write_bytes(content)
        result = evaluate(snapshot, config)
        summary = result["summary"]
        if identity["provenance"] is not None:
            for key in ("rows", "start", "end"):
                if identity["provenance"].get(key) != summary[f"input_{key}"]:
                    raise ValueError(f"fixture provenance {key} differs from input CSV")
        for filename, value in (("summary.json", summary), ("folds.json", result["folds"]),
                                ("dashboard.json", dashboard_data(run_id, result))):
            (staging / filename).write_bytes(json_bytes(value))
        for filename, records in (("forecasts.csv", result["forecasts"]),
                                  ("calibration.csv", result["calibration"]),
                                  ("inventory.csv", result["ledger"])):
            write_csv(staging / filename, records)
        manifest.update({"run_id": run_id, "observed_results": summary,
                         "artifacts": {name: {"sha256": sha256(staging / name),
                                              "bytes": (staging / name).stat().st_size}
                                       for name in ARTIFACTS if name != "manifest.json"}})
        (staging / "manifest.json").write_bytes(json_bytes(manifest))
        try:
            os.rename(staging, destination)
        except OSError:
            if not destination.is_dir():
                raise
            if any(not (destination / name).is_file() or sha256(staging / name) != sha256(destination / name)
                   for name in ARTIFACTS):
                raise ValueError(f"existing run {run_id} differs from the recomputed artifacts") from None
    atomic_write(output / "latest.json", json_bytes({"run_id": run_id}))
    return manifest
