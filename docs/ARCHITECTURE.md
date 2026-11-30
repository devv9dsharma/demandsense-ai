# Architecture and evaluation protocol

## Synthetic data

`demandsense-synthetic-v1` is original project-generated data. It starts on 2024-01-01 and takes an unsigned integer seed. Series share SKU-level sales rates drawn uniformly between 4 and 21 units and store multipliers between 0.8 and 1.25. A linear trend scales expected demand from 0.86 to 1.22. The weekday multipliers for Monday through Sunday are `0.84, 0.88, 0.98, 0.96, 1.11, 1.40, 1.22`. Each series has an independent 15% daily promotion probability, with a 1.75× expected-demand multiplier during promotions.

Latent daily demand follows a Poisson draw. Every fourth SKU has an additional activation gate with probability 0.28 outside promotions and 0.62 during promotions. Synthetic daily shelf availability is drawn separately, using a Poisson mean of `base × (1.65 + 0.48 × promotion) + 3`. With 10% probability, it is replaced by a small uniform draw to mimic a supply disruption. The fixture shelf quantities are daily inputs and do not carry across days. The policy simulator has its own carried inventory and order pipeline. [Generator](../demandsense/dataset.py)

| CSV field | Meaning |
| --- | --- |
| `date` | ISO calendar date |
| `store`, `sku` | Store and product identifiers |
| `promotion` | Binary planned event, assumed available at forecast time |
| `available_units` | Units available for sale in the historical fixture |
| `sales` | Recorded sales, the lesser of latent demand and available inventory |
| `latent_demand` | Synthetic true demand before stockouts, held out of model inputs and training labels |

The loader rejects malformed values, duplicate keys, calendars with gaps or inconsistent boundaries, and impossible sales. It supports a CSV without a sidecar as user-supplied input and records the file hash. If a sidecar exists, its hash, row count and time boundaries must match. [Input validation](../demandsense/dataset.py), [Artifact generation](../demandsense/run.py)

## Training and information timing

```mermaid
flowchart TD
    A[Validated dates and store–SKU pairs] --> B[Observed sales before origin]
    A --> C[Known promotion plan and weekday by target]
    B --> D[Shared direct-horizon feature matrix]
    C --> D
    D --> E[Histogram Gradient Boosting]
    E --> F[First daily origin in each week for forecast scoring]
    E --> G[All daily origins for lead-time planning]
    B --> H[Matching weekday one week earlier]
    H --> F
    G --> I[Pre-holdout lead-window residuals by series]
    I --> J[Fixed calibration quantile plus current lead forecast]
    G --> J
    J --> K[Order-up-to target]
```

- The first unknown date is the forecast origin. Features include origin lags 1, 7, 14 and 28, trailing means, volatility, zero incidence, and the matching weekday sale from the seven days before the origin. Horizon index and target-date calendar and promotion encode forward information assumed known at that origin. Sales features use dates strictly before it.
- The pooled histogram gradient boosting regressor predicts all seven steps directly with horizon as an input. Training grows from January 1 history. Eligible training origins have all seven labels before the fit cutoff, and the primary holdout score takes one 7-day forecast per fold with disjoint target dates.
- Replenishment uses a daily refresh of predictors with the current weekly parameters. The lead residual is the difference between the sum of realized **recorded sales** and the sum of the contemporaneous forecast over the same window. All endpoints in the calibration rows precede the evaluation boundary. The default takes the `higher` empirical 90th percentile of 26 residuals per series. Later folds can train on newly observed sales, while the quantiles remain frozen.
- Promotion flags past the fixture use a zero value so forecast windows can extend briefly beyond the replay endpoint. The dashboard scores only actual days inside the holdout. [Forecast and evaluation code](../demandsense/evaluation.py), [Feature calculations](../demandsense/forecast.py)

## Inventory event ordering

```mermaid
sequenceDiagram
    participant Q as Dated order pipeline
    participant I as On-hand inventory
    participant D as Latent demand path
    participant P as Replenishment policy
    loop Store–SKU and replay day t
        Q->>I: Receive orders due at start of t
        D->>I: Consume up to available units
        I->>P: Report closing stock and open commitments
        P->>Q: Place order at close of t for arrival at start of t + lead
    end
```

Initial stock for both policies is the ceiling of trailing 28-day mean sales times lead time. At day-end, inventory position equals closing on-hand plus outstanding units. The forecast policy adds the fixed residual quantile to predicted sales from `t+1` through `t+lead`, rounds the target up to a whole unit with a minimum of zero, then orders the positive gap to inventory position. The fixed policy compares position with a pre-holdout empirical lead-sales quantile and orders a fixed batch equal to the ceiling of median historical 7-day sales when it is at or below the reorder point. A zero reorder point disables fixed orders. [Policy calibration and decisions](../demandsense/evaluation.py), [Replay code](../demandsense/inventory.py)

The replay charges holding cost on closing units and shortage cost on each unit lost that day. Existing orders that have yet to arrive remain in the final ledger with no terminal value. Both policies skip a new order at the last day-end. The tests assert physical stock conservation, order-pipeline conservation, and equality of demand across policy runs. [Inventory tests](../tests/test_inventory.py), [CLI integration test](../tests/test_evaluation_cli.py)

## Operational boundaries

Evaluation snapshots the input before validating it and writes artifacts to a staging directory. The content-derived run ID includes the source, configuration, input and dependency identity. A same-ID rerun keeps the existing completed bundle only if every recomputed file agrees. A successful run atomically updates `latest.json`. The loopback dashboard resolves that pointer at startup and serves the selected result through a fixed set of URL routes. [Run publishing](../demandsense/run.py), [Loopback server](../demandsense/web.py)

The pandas panel and NumPy feature matrix fit in memory on the default workload. Expanding fits cost more as history, horizon, and the number of series grow. The project caps input size and uses one native compute thread. On larger datasets, profile feature materialization, batch prediction, store outputs in compact columnar files, and benchmark a less frequent refit against the same chronological protocol. [Acceptance measurements](evidence/default-acceptance.json)
