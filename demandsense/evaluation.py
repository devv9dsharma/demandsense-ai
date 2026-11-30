"""Expanding-window forecast evaluation and paired inventory replay."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .dataset import load_panel
from .forecast import HISTORY, HORIZON, fit_and_forecast, seasonal_naive
from .inventory import fixed_reorder, order_up_to, replay, summarize


@dataclass(frozen=True)
class Protocol:
    calibration_folds: int = 4
    evaluation_folds: int = 8
    lead: int = 3
    quantile: float = 0.90
    holding: float = 0.25
    shortage: float = 3.0

    def __post_init__(self):
        if not 2 <= self.calibration_folds <= 20 or not 1 <= self.evaluation_folds <= 20:
            raise ValueError("use 2–20 calibration folds and 1–20 evaluation folds")
        if not 1 <= self.lead <= HORIZON or not 0 < self.quantile < 1:
            raise ValueError("lead must be 1–7 days and quantile strictly between 0 and 1")
        if not all(math.isfinite(cost) and 0 <= cost <= 1_000_000
                   for cost in (self.holding, self.shortage)):
            raise ValueError("costs must be finite and between 0 and 1,000,000")


def errors(actual: np.ndarray, predicted: np.ndarray) -> dict:
    absolute = float(np.abs(actual - predicted).sum())
    units = int(actual.sum())
    return {"observations": actual.size, "actual_units": units, "absolute_error": absolute,
            "mae": absolute / actual.size, "wape": absolute / units if units else None}


def evaluate(path: Path, config: Protocol) -> dict:
    panel = load_panel(path)
    sales_frame = panel.pivot(index="date", columns=["store", "sku"], values="sales")
    calendar, series = sales_frame.index, sales_frame.columns.to_list()
    sales = sales_frame.to_numpy()
    promo = panel.pivot(index="date", columns=["store", "sku"], values="promotion").to_numpy()
    latent = panel.pivot(index="date", columns=["store", "sku"], values="latent_demand").to_numpy()
    date_labels = calendar.strftime("%Y-%m-%d").tolist()
    calibration_start = len(calendar) - (config.calibration_folds + config.evaluation_folds) * HORIZON
    evaluation_start = len(calendar) - config.evaluation_folds * HORIZON
    if calibration_start < HISTORY + HORIZON:
        minimum = HISTORY + (1 + config.calibration_folds + config.evaluation_folds) * HORIZON
        raise ValueError(f"protocol needs at least {minimum} daily observations per series")
    folds, forecasts, calibration = [], [], []
    daily_plan = np.empty((len(calendar) - calibration_start, len(series), HORIZON))
    baseline_weeks = []
    for start in range(calibration_start, len(calendar), HORIZON):
        daily, train_origins = fit_and_forecast(sales, promo, start, calendar[0].weekday())
        daily_plan[start - calibration_start:start - calibration_start + HORIZON] = daily
        in_evaluation = start >= evaluation_start
        folds.append({
            "phase": "evaluation" if in_evaluation else "calibration",
            "origin": date_labels[start],
            "horizon_end": date_labels[start + HORIZON - 1],
            "first_training_origin": date_labels[train_origins[0]],
            "last_training_origin": date_labels[train_origins[-1]],
            "last_training_label": date_labels[start - 1],
            "training_rows": len(train_origins) * HORIZON * len(series),
        })
        if in_evaluation:
            naive = seasonal_naive(sales, start)
            baseline_weeks.append(naive)
            for index, (store, sku) in enumerate(series):
                for step in range(HORIZON):
                    target = start + step
                    forecasts.append({
                        "origin": date_labels[start], "date": date_labels[target],
                        "store": store, "sku": sku, "horizon": step + 1,
                        "promotion": int(promo[target, index]),
                        "sales": int(sales[target, index]), "latent_demand": int(latent[target, index]),
                        "seasonal_naive": int(naive[index, step]),
                        "hist_gradient_boosting": float(daily[0, index, step]),
                    })
    residuals = []
    for origin in range(calibration_start, evaluation_start - config.lead + 1):
        predicted = daily_plan[origin - calibration_start, :, :config.lead].sum(axis=1)
        actual = sales[origin:origin + config.lead].sum(axis=0)
        residuals.append(actual - predicted)
        for index, (store, sku) in enumerate(series):
            calibration.append({
                "origin": date_labels[origin], "window_end": date_labels[origin + config.lead - 1],
                "store": store, "sku": sku, "observed_sales": int(actual[index]),
                "forecast": float(predicted[index]), "residual": float(actual[index] - predicted[index]),
            })
    buffers = np.quantile(residuals, config.quantile, axis=0, method="higher")
    history = sales[:evaluation_start]
    historical_lead = np.lib.stride_tricks.sliding_window_view(history, config.lead, axis=0).sum(axis=2)
    points = np.quantile(historical_lead, config.quantile, axis=0, method="higher").astype(int)
    historical_week = np.lib.stride_tricks.sliding_window_view(history, HORIZON, axis=0).sum(axis=2)
    batches = np.ceil(np.median(historical_week, axis=0)).astype(int)
    opening = np.ceil(history[-HISTORY:].mean(axis=0) * config.lead).astype(int)
    eval_plan = daily_plan[evaluation_start - calibration_start:]
    inventory_rows, ledger, by_series = evaluate_inventory(
        series, date_labels[evaluation_start:], latent[evaluation_start:], eval_plan,
        buffers, points, batches, opening, config,
    )
    metrics = {}
    for target_name, target in (("latent_demand", latent), ("observed_sales", sales)):
        actual = target[evaluation_start:].reshape(-1, HORIZON, len(series)).transpose(0, 2, 1)
        metrics[target_name] = {
            "seasonal_naive": errors(actual, np.stack(baseline_weeks)),
            "hist_gradient_boosting": errors(actual, eval_plan[::HORIZON]),
        }
    summary = {
        "config": asdict(config), "horizon_days": HORIZON, "series": len(series),
        "input_rows": len(panel), "input_start": date_labels[0], "input_end": date_labels[-1],
        "calibration_start": date_labels[calibration_start], "evaluation_start": date_labels[evaluation_start],
        "evaluation_end": date_labels[-1], "residuals_per_series": len(residuals),
        "censored_evaluation_days": int((sales[evaluation_start:] < latent[evaluation_start:]).sum()),
        "forecast": metrics,
        "inventory": {name: summarize(rows, config.holding, config.shortage)
                      for name, rows in inventory_rows.items()},
    }
    return {"summary": summary, "folds": folds, "forecasts": forecasts,
            "calibration": calibration, "ledger": ledger, "by_series": by_series}


def evaluate_inventory(series, dates, latent, forecast, buffers, points, batches, opening, config):
    inventory = {"forecast_order_up_to": [], "fixed_reorder_point": []}
    ledger, by_series = [], {}
    start = date.fromisoformat(dates[0])
    for index, (store, sku) in enumerate(series):
        demand = latent[:, index].tolist()
        # Review at day-end. The remaining open orders already count in inventory position.
        planned = forecast[1:, index, :config.lead].sum(axis=1) + buffers[index]
        targets = np.maximum(0, np.ceil(planned)).astype(int).tolist()
        point, batch, initial = int(points[index]), int(batches[index]), int(opening[index])

        def dynamic(day, position):
            return order_up_to(position, targets[day]) if day < len(targets) else 0

        def fixed(day, position):
            return fixed_reorder(position, point, batch) if day < len(targets) else 0

        policies = {}
        for name, decision in (("forecast_order_up_to", dynamic), ("fixed_reorder_point", fixed)):
            rows = replay(demand, initial, config.lead, decision)
            inventory[name].extend(rows)
            for day, row in enumerate(rows):
                threshold = (targets[day] if name == "forecast_order_up_to" else point
                             ) if day < len(targets) else None
                arrival = None if row.arrival_day is None else start + timedelta(days=row.arrival_day)
                ledger.append({"policy": name, "store": store, "sku": sku, "date": dates[day],
                               "order_threshold": threshold, "scheduled_arrival": arrival,
                               **asdict(row)})
            policies[name] = summarize(rows, config.holding, config.shortage)
        by_series[f"{store}/{sku}"] = {
            "store": store, "sku": sku, "initial_stock": initial, "fixed_reorder_point": point,
            "fixed_order_quantity": batch, "residual_quantile": float(buffers[index]),
            "policies": policies,
        }
    return inventory, ledger, by_series
