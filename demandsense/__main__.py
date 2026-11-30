"""Command line for the DemandSense workflow."""

import argparse
from dataclasses import replace
import json
from pathlib import Path

from .dataset import PROFILES, load_panel, write_fixture
from .forecast import HORIZON, seasonal_naive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    generate = actions.add_parser("generate", help="write a deterministic synthetic fixture")
    generate.add_argument("--profile", choices=PROFILES, default="default")
    for field in ("stores", "skus", "days", "seed"):
        generate.add_argument(f"--{field}", type=int)
    generate.add_argument("--output", type=Path, required=True)
    baseline = actions.add_parser("baseline", help="score seasonal naive on the final seven days")
    baseline.add_argument("--input", type=Path, required=True)
    evaluate = actions.add_parser("evaluate", help="backtest forecasts and simulate both policies")
    evaluate.add_argument("--input", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    for field in ("calibration-folds", "evaluation-folds", "lead"):
        evaluate.add_argument(f"--{field}", type=int)
    for field in ("quantile", "holding", "shortage"):
        evaluate.add_argument(f"--{field}", type=float)
    demo = actions.add_parser("demo", help="serve the dashboard for a completed local run")
    demo.add_argument("--output", type=Path, required=True)
    demo.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.action == "generate":
            overrides = {field: getattr(args, field) for field in ("stores", "skus", "days", "seed")
                         if getattr(args, field) is not None}
            print(json.dumps(write_fixture(replace(PROFILES[args.profile], **overrides), args.output)))
        elif args.action == "baseline":
            panel = load_panel(args.input)
            sales = panel.pivot(index="date", columns=["store", "sku"], values="sales").to_numpy()
            origin = len(sales) - HORIZON
            prediction = seasonal_naive(sales, origin)
            print(json.dumps({"model": "seasonal_naive", "observations": prediction.size,
                              "sales_mae": abs(prediction - sales[origin:].T).mean()}))
        elif args.action == "evaluate":
            from .evaluation import Protocol
            from .run import create_run

            settings = {field: getattr(args, field) for field in Protocol.__dataclass_fields__
                        if getattr(args, field) is not None}
            result = create_run(args.input, args.output, Protocol(**settings))
            print(json.dumps({"run_id": result["run_id"],
                              "manifest": str(args.output / result["run_id"] / "manifest.json")}))
        elif args.action == "demo":
            from .web import serve

            serve(args.output, args.port)
    except (OSError, ValueError) as error:
        parser.exit(2, f"demandsense: {error}\n")


if __name__ == "__main__":
    main()
