# DemandSense AI

DemandSense AI forecasts daily retail demand and replays replenishment decisions against a fixed reorder-point policy. It runs on a laptop CPU and serves an offline dashboard. The synthetic fixture distinguishes recorded sales from demand that went unfilled when stock ran out.

In the default evaluation, histogram gradient boosting scored **33.56% WAPE** versus **52.24%** for seasonal naive. Forecast-based replenishment cost **55.9% less** than the fixed policy under the default simulated costs, with a **2.84 percentage-point drop** in fill rate. [Default run manifest](docs/evidence/default-manifest.json)

![Demand forecast dashboard for store S01 and SKU-001](docs/demo/forecast.png)

## Run locally

Verified with CPython **3.11.15**, macOS **26.4.1** (build **25E253**), and an **Apple M4** on **arm64**. Use an Apple Silicon Mac running macOS 14 or later for the pinned binary wheels. Bring `python3.11` and `make` on your `PATH`. `make setup` installs the full pinned dependency set in `.venv` and checks it. Only this installation needs package-index access. If the locked wheels are already available locally, pass `PIP_FLAGS='--no-index --find-links /path/to/wheelhouse'` to `make setup`.

```bash
make setup
make test
make reproduce
make demo
```

Open [the local dashboard](http://127.0.0.1:8765). Stop it with `Ctrl+C`. `make demo PORT=8870` changes the loopback port. A completed run stays available in its run directory. Use the same `PROFILE` and `WORK` values for `reproduce` and `demo` when you override them.

- In **Demand forecast**, select `S01`, `SKU-001`, and the week starting Aug 5. Compare the boosted forecast with seasonal naive, recorded sales, and realized latent demand. The metric cards summarize the full holdout.
- In **Inventory policies**, select `S02` and `SKU-004` for an intermittent series. Compare the aggregate and selected-series holding cost, shortage cost and fill rate. Expand the daily inventory ledger to see when each policy orders and runs short. [Inventory dashboard screenshot](docs/demo/inventory.png)

```bash
make baseline PROFILE=tiny
make reproduce PROFILE=tiny
make reproduce PROFILE=large
make reproduce WORK=build/high-shortage EVAL_FLAGS='--shortage 25'
make accept
```

`make accept` runs the pytest suite, reproduces the default workload into two empty directories, verifies artifact hashes and byte equality, checks the CPU resource budgets, and smoke-tests the actual loopback HTTP demo. It writes `build/acceptance/receipt.json`. [Acceptance receipt](docs/evidence/default-acceptance.json)

| Profile | Stores | SKUs per store | Days | Rows | Calibration / evaluation folds |
| --- | ---: | ---: | ---: | ---: | ---: |
| `tiny` | 2 | 3 | 84 | 504 | 2 / 4 |
| `default` | 4 | 12 | 224 | 10,752 | 4 / 8 |
| `large` | 5 | 20 | 280 | 28,000 | 4 / 8 |

`make fixture` generates only the CSV and provenance sidecar. Override fixture size or seed with `FIXTURE_FLAGS='--days 245 --seed 42'` and use a separate `WORK` directory. Use `CALIBRATION_FOLDS` and `EVALUATION_FOLDS` to configure the split. `EVAL_FLAGS` accepts `--lead`, `--quantile`, `--holding`, and `--shortage`. Keep at least `28 + 7 × (1 + calibration folds + evaluation folds)` days per series. The CLI accepts up to 120,000 input rows and 32 MB of CSV. `PYTHON` and `VENV` customize the Python interpreter and environment path.

To rerun the optional browser checks and capture screenshots for the default run, use Chrome and Node.js 24 after `make reproduce`.

```bash
node scripts/browser_qa.mjs
```

The script uses a temporary browser profile and saves captures and a receipt under `build/screenshots`. [Browser verification](docs/evidence/browser.json), [Mobile screenshot](docs/demo/mobile.png)

## Architecture

```mermaid
flowchart LR
    A[Seeded retail fixture] --> B[Validate and align daily panel]
    B -->|Recorded sales and planned promotions| C[Weekly expanding-window backtest]
    C --> D[Seasonal naive and boosted forecasts]
    D --> E[Pre-holdout residual calibration]
    D -->|Weekly holdout forecast| F[Forecast scorecard]
    D -->|Daily boosted lead-time forecast| G[Paired inventory replay]
    E -->|Residual quantile| G
    B -->|Latent demand for evaluation only| F
    B -->|Same demand path for both policies| G
    F --> H[Hashed run artifacts]
    G --> H
    H --> I[Offline dashboard]
```

For each weekly fold, training labels end before the fold starts. Every inference window uses lagged recorded sales available before that origin plus the promotion flags assumed known for its target dates. Calibration uses out-of-sample lead-time residuals wholly before the holdout. The model is refit weekly and refreshed with observed sales each day for inventory decisions. [Architecture and ordering sequence](docs/ARCHITECTURE.md)

## Default evaluation

The fixture covers **Jan 1–Aug 11, 2024** with seed **41**. The initial training history is Jan 1–May 19. Calibration starts May 20, and eight non-overlapping 7-day forecasts cover the **Jun 17–Aug 11** holdout. Scoring pools **2,688 store–SKU–day targets**, **47,152 latent units**, and **41,060 recorded units**. Sales fell below latent demand in **539** holdout rows. [Default run manifest](docs/evidence/default-manifest.json)

| Forecast | MAE on latent demand | WAPE on latent demand | MAE on sales | WAPE on sales |
| --- | ---: | ---: | ---: | ---: |
| Seasonal naive | 9.16 | 52.24% | 9.26 | 60.65% |
| Histogram gradient boosting | 5.89 | 33.56% | 6.20 | 40.62% |

MAE divides absolute error by the number of predictions. WAPE divides total absolute error by total actual units. WAPE is `null` if the actual total is zero. [Forecast evidence](docs/evidence/default-manifest.json)

| Replenishment policy | Fulfilled / demanded | Fill rate | Holding cost | Shortage cost | Total cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed reorder point | 45,817 / 47,152 | 97.17% | 35,157.00 | 4,005.00 | 39,162.00 |
| Forecast order-up-to | 44,477 / 47,152 | 94.33% | 9,243.50 | 8,025.00 | 17,268.50 |

Both policies begin with the same stock and empty order pipeline, use a three-day lead time, and see the same latent demand path. Default simulated costs are 0.25 per closing-stock unit-day and 3.00 per lost unit. Raising the shortage penalty to 25.00 with the same decisions reverses the ranking. Forecast order-up-to then costs **76,118.50** versus **68,532.00** for fixed reorder. [Default evidence](docs/evidence/default-manifest.json), [Shortage-cost sensitivity](docs/evidence/shortage-25-manifest.json)

Two single-worker reproductions took **4.45 and 4.51 seconds** on the verified M4. Peak resident memory was approximately **257 MB**, and each complete run produced **2.97 MB** of files. All output hashes matched. [Acceptance receipt](docs/evidence/default-acceptance.json) The larger profile is an additional functional check with a different synthetic demand path. [Large-workload manifest](docs/evidence/large-manifest.json)

## Data and artifacts

The project generates all data locally with NumPy. It uses no third-party retail data. The generator combines day-of-week seasonality, gradual trend, planned promotions, intermittent demand and random shelf shortages. Its provenance file records the generator version, seed, schema, boundaries, row count and CSV SHA-256. [Generator assumptions and schema](docs/ARCHITECTURE.md#synthetic-data)

`build/<profile>/runs/latest.json` points to the completed run. Under `runs/<run_id>/`, the manifest records the canonical CLI arguments, source hash and file hashes, dependencies, fixture identity, model parameters, baseline definitions, and observed results. `folds.json`, `forecasts.csv`, `calibration.csv`, and `inventory.csv` provide the rows behind those results. `dashboard.json` serves the interactive view. Evidence snapshots in `docs/evidence/` stay small. Local fixtures, ledgers, environments and wheels are git-ignored.

## Limits

Synthetic latent demand is visible to the evaluator. A production system would need methods to estimate demand during stockouts, and planned promotions may change after a forecast is issued. Both simulated policies read the same historical sales stream, so their actions do not alter future input features. The paired comparison changes the forecast and ordering rule together, which limits attribution to either change in isolation. The simulator assumes fixed lead time, lost sales, and no order fees, capacity constraints or terminal inventory valuation. Calibration windows overlap, and the empirical quantile is not a fill-rate guarantee. Cost and service results describe this synthetic protocol. [Implementation and limitations](docs/ARCHITECTURE.md), [Interview guide](docs/INTERVIEW.md), [Resume evidence](docs/RESUME.md)
