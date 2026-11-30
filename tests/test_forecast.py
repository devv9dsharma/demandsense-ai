import numpy as np
import pytest

from demandsense.evaluation import Protocol, errors
from demandsense.forecast import FEATURES, feature_matrix, seasonal_naive


def test_lags_and_rolling_windows_stop_before_origin():
    origin = 33
    sales = np.arange(50)[:, None]
    promo = np.zeros_like(sales)
    promo[origin + 3, 0] = 1
    matrix = feature_matrix(sales, promo, np.array([origin]), first_weekday=0)[0, 0]
    feature = dict(zip(FEATURES, matrix.T))
    np.testing.assert_array_equal(feature['last_sale'], np.repeat(32, 7))
    np.testing.assert_array_equal(feature['lag_7'], np.repeat(26, 7))
    np.testing.assert_array_equal(feature['lag_14'], np.repeat(19, 7))
    np.testing.assert_array_equal(feature['lag_28'], np.repeat(5, 7))
    np.testing.assert_array_equal(feature['same_weekday_sale'], np.arange(26, 33))
    np.testing.assert_array_equal(feature['mean_7'], np.repeat(29, 7))
    np.testing.assert_array_equal(feature['mean_28'], np.repeat(18.5, 7))
    assert feature['promotion'].tolist() == [0, 0, 0, 1, 0, 0, 0]
    sales[origin:] = 100_000
    np.testing.assert_array_equal(feature_matrix(sales, promo, np.array([origin]), 0)[0, 0], matrix)
    np.testing.assert_array_equal(seasonal_naive(sales, origin)[0], np.arange(26, 33))


def test_aggregate_wape_and_zero_denominator():
    assert errors(np.zeros(4), np.ones(4)) == {
        'observations': 4, 'actual_units': 0, 'absolute_error': 4.0, 'mae': 1.0, 'wape': None,
    }
    assert errors(np.array([0, 4, 10]), np.array([3, 4, 7]))['wape'] == 6 / 14


@pytest.mark.parametrize('setting', [{'lead': 0}, {'lead': 8}, {'quantile': 1},
                                      {'holding': float('nan')}, {'evaluation_folds': 0}])
def test_invalid_protocol(setting):
    with pytest.raises(ValueError):
        Protocol(**setting)
