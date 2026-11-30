"""Features and baseline at the first date whose sales are unknown."""

import numpy as np

HORIZON = 7
HISTORY = 28


def seasonal_naive(sales: np.ndarray, origin: int) -> np.ndarray:
    if not HORIZON <= origin <= len(sales):
        raise ValueError("seasonal naive needs a complete preceding week")
    return sales[origin - HORIZON:origin].T.copy()

FEATURES = (
    "ahead", "weekday_sin", "weekday_cos", "promotion", "last_sale", "lag_7", "lag_14",
    "lag_28", "same_weekday_sale", "mean_7", "mean_28", "std_28", "zero_fraction_28",
)


def feature_matrix(sales: np.ndarray, promo: np.ndarray, origins: np.ndarray,
                   first_weekday: int) -> np.ndarray:
    """Return origin × series × horizon × feature, reading sales strictly before origin."""
    if (sales.shape != promo.shape or sales.ndim != 2 or not len(origins)
            or origins.min() < HISTORY or origins.max() >= len(sales)):
        raise ValueError("feature origins require 28 earlier days and an in-panel origin")
    ahead = np.arange(HORIZON)
    targets = origins[:, None] + ahead
    weekdays = (targets + first_weekday) % 7
    history = np.lib.stride_tricks.sliding_window_view(sales, HISTORY, axis=0)[origins - HISTORY]
    padded_promo = np.pad(promo, ((0, HORIZON - 1), (0, 0)))
    shape = (len(origins), sales.shape[1], HORIZON)
    fields = (
        ahead[None, None, :] + 1,
        np.sin(weekdays[:, None, :] * (2 * np.pi / 7)),
        np.cos(weekdays[:, None, :] * (2 * np.pi / 7)),
        padded_promo[targets].transpose(0, 2, 1),
        history[:, :, -1, None],
        history[:, :, -7, None],
        history[:, :, -14, None],
        history[:, :, -28, None],
        history[:, :, -7:],
        history[:, :, -7:].mean(axis=-1, keepdims=True),
        history.mean(axis=-1, keepdims=True),
        history.std(axis=-1, keepdims=True),
        (history == 0).mean(axis=-1, keepdims=True),
    )
    # All fields are aligned once here so fit and inference share an identical schema.
    result = np.empty((*shape, len(FEATURES)), dtype=np.float32)
    for index, field in enumerate(fields):
        result[..., index] = field
    return result


MODEL_PARAMS = {
    "max_iter": 80,
    "learning_rate": 0.08,
    "max_leaf_nodes": 15,
    "min_samples_leaf": 20,
    "l2_regularization": 1.0,
    "early_stopping": False,
    "random_state": 17,
}


def fit_and_forecast(sales: np.ndarray, promo: np.ndarray, origin: int,
                     first_weekday: int) -> tuple[np.ndarray, np.ndarray]:
    """Fit once per fold and score seven daily origins using then-available observations."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from threadpoolctl import threadpool_limits

    training_origins = np.arange(HISTORY, origin - HORIZON + 1)
    x_train = feature_matrix(sales, promo, training_origins, first_weekday)
    y_train = sales[training_origins[:, None] + np.arange(HORIZON)].transpose(0, 2, 1)
    model = HistGradientBoostingRegressor(**MODEL_PARAMS)
    daily_origins = np.arange(origin, origin + HORIZON)
    inputs = feature_matrix(sales, promo, daily_origins, first_weekday)
    with threadpool_limits(limits=1):
        model.fit(x_train.reshape(-1, len(FEATURES)), y_train.ravel())
        predictions = model.predict(inputs.reshape(-1, len(FEATURES))).reshape(inputs.shape[:-1])
    return np.maximum(predictions, 0), training_origins
