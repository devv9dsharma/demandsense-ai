# DemandSense AI interview guide

## 1. Why can lower forecast error increase inventory cost?

MAE and WAPE count misses symmetrically. Replenishment costs depend on the direction, timing and sequence of error. Underpredicting for three consecutive days ahead of delivery can empty the shelf, while the same absolute error spread across quiet days may leave enough stock. Overprediction ties up inventory and incurs holding costs. How those costs compare depends on the shortage penalty, variability and lead time.

The default replay provides a concrete example of how a cost conclusion can change while accuracy does not. Boosting scored 33.56% WAPE on 2,688 latent-demand targets, versus 52.24% for seasonal naive. The forecast policy held 103,654 fewer unit-days and missed 1,340 more units than fixed reorder. At 0.25 per unit-day, the holding savings are 25,913.50. With the recorded actions fixed, the shortage penalty that offsets those savings is about 19.34 per unit. At a penalty of 25.00, a verified rerun produced 76,118.50 forecast-policy cost versus 68,532.00 for fixed reorder, with identical forecasts and fill rates. The two compared policies also use different order rules. To isolate the forecast effect, I would run seasonal naive and boosting under the same order-up-to rule, fit each method's residual buffer before the holdout, and compare at matched fill rates. [Default run](evidence/default-manifest.json), [Higher-shortage-cost run](evidence/shortage-25-manifest.json)

## 2. What did you do to prevent lookahead?

The origin is the first day whose sales are unknown. For any seven-day prediction, all lagged sales and rolling statistics stop the day before the origin. A target's matching weekday is always inside that preceding week. Target weekday and scheduled promotion are forward-facing features under the assumption that the plan is already available. The model trains only on examples whose entire seven-day label window ends before its weekly cutoff.

The model refits on an expanding window, so the next fit can use sales observed since the previous one. Inventory gets a daily refresh of lagged features under the current weekly fit. Calibration residuals come from earlier rolling predictions and are frozen before holdout. A unit test overwrites every sale from a chosen origin onward and verifies that the origin's feature tensor stays identical. [Features](../demandsense/forecast.py), [Leakage test](../tests/test_forecast.py)

## 3. Why use both sales and latent demand?

A point-of-sale record is the smaller of true demand and available stock in this fixture. Training on such records is feasible, but it can teach the model that stockouts are low-demand days. I fit on observed sales to reflect that limitation and use latent demand only for simulation and a separate forecast score. The holdout contains 47,152 latent units and 41,060 observed units, so the choice materially changes the denominator.

In real data, I would estimate lost demand using in-stock periods and known availability, and validate on periods where demand is more observable. I'd examine shortage and bias by promotion status, product volume and frequency of stockouts before relying on an aggregate WAPE. [Data assumptions](ARCHITECTURE.md#synthetic-data), [Default run](evidence/default-manifest.json)

## 4. Why choose histogram gradient boosting and seasonal naive?

The generator has nonlinear interactions among promotion, weekday, recent volume and intermittent activity. A pooled boosted-tree model captures those interactions with few dependencies and a small CPU run. Using horizon as a feature gives direct forecasts for all seven days and avoids feeding the model its own previous predictions. Pooling also means the model can share information across series via their lag statistics.

Seasonal naive is transparent, cheap and tests whether extra complexity beats the obvious weekly signal. Alternatives include a regularized calendar-and-lag regression for easier interpretation, separate occurrence and conditional-size models for intermittent items, or a probabilistic model that learns a distribution of lead-time demand. I would compare each using the same as-of inputs and holdout dates. [Model and baseline](../demandsense/forecast.py)

## 5. What does the 90th-percentile residual estimate mean?

For each eligible pre-holdout daily origin, I subtract the model's lead-window forecast total from the recorded sales total over the same dates. The default model collects 26 lead-window residuals per series. Adding their empirical 90th percentile to a new predicted lead total produces an upper target adjusted for that series' historical errors. I use a higher observed order statistic so this small sample does not require interpolation.

Service still depends on stock at arrival, order timing, censoring, and whether calibration errors match the holdout. Adjacent residual windows share dates, so the sample contains less independent information than the row count implies. More history, segment-level pooling and a separate service validation period would help evaluate buffer stability. [Calibration workflow](../demandsense/evaluation.py), [Default run](evidence/default-manifest.json)

## 6. How would you investigate a shortage spike or an apparent policy regression?

First reconcile the inventory ledger. On the suspected day, opening stock plus receipts should equal fulfilled demand plus closing stock. Prior outstanding orders plus new orders should equal current receipts plus current outstanding orders. For a three-day lead time, a day-zero order should arrive at the start of day three. Check actual demand is identical under both policies for the affected series.

Then separate model behavior from policy behavior. Compare realized lead-window sales to forecast and residual buffer, inspect promotions and censoring, and check whether the forecast policy set a low target or the pipeline already counted a pending order. Reprice the same path at a different shortage penalty to isolate cost assumptions. The default result already shows the forecast policy's higher shortages despite lower total cost, so fill rate belongs in every policy review. [Replay tests](../tests/test_inventory.py), [Paired evaluation](../tests/test_evaluation_cli.py), [Sensitivity run](evidence/shortage-25-manifest.json)

## 7. Why aggregate WAPE and fill rate this way?

WAPE weights forecast misses by aggregate unit volume. A per-series percentage average can overemphasize tiny series and is undefined on all-zero demand. I report aggregate absolute error divided by aggregate actual units, alongside MAE and both denominators. For service, I divide fulfilled units by requested units to measure the fraction of demand supplied. Both rates serialize as `null` when their denominator is zero. The simulator still records costs and units for a zero-volume input.

Aggregate metrics can hide intermittent or low-volume products, so I would add segment-level slices and a count of SKUs below a service threshold for a production review. The dashboard already exposes cost and service for the selected series. [Metric implementation](../demandsense/evaluation.py), [Zero-volume integration test](../tests/test_evaluation_cli.py)

## 8. What changes first at larger scale?

The most expensive operations are materializing training rows across origin, series and horizon, and refitting an expanding set each week. A larger functional run used 28,000 input rows and 5,600 holdout forecasts. That run establishes that the configurable workload executes locally. It does not establish production capacity. At higher volume I would profile allocations, precompute point-in-time features, batch inference, and test a cheaper retraining cadence before adding parallelism. For comparison across revisions I would continue fixing time boundaries, logging input and source hashes, and keeping forecast and inventory outcome artifacts linked to the run. [Larger workload](evidence/large-manifest.json), [Acceptance measurements](evidence/default-acceptance.json)
