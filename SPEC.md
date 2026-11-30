# DemandSense AI

Forecast store/SKU demand and translate forecasts into replenishment decisions.

## Input and provenance

Seed daily unit sales with weekly seasonality, promotions, intermittent demand and separate latent demand and stockout-censored sales. Version the generator and its assumptions.

## Architecture and implementation contract

Validate store/SKU/day uniqueness and complete calendars. Construct lagged and rolling features using only history at each forecast origin. Compare seasonal naive forecasts with scikit-learn histogram gradient boosting. Estimate lead-time demand quantiles from training residuals and simulate an order-up-to policy with explicit lead times, outstanding orders and holding/shortage costs.

## Evaluation protocol

Use expanding-window backtests at fixed 7-day horizons. Report MAE and aggregate WAPE with zero-denominator handling. Compare both policies on identical demand paths using fill rate and cost. Keep latent demand out of features.

## Acceptance scenarios and demonstration

Test lag alignment, zero demand, order arrival timing and inventory conservation. Demo one SKU forecast and a cost/service comparison against a fixed reorder point.

## Dependencies and compute

Use Python 3.11 and NumPy, pandas, scikit-learn. Use pytest for verification. Lock compatible versions during implementation. Design the default fixture for a laptop CPU, one worker, at most 2 GB working memory and 1 GB of generated files. These are design budgets. Measure actual usage and disclose deviations. Provide a tiny smoke fixture plus a configurable larger workload.

## Interview focus

Why can lower forecast error increase inventory cost?
