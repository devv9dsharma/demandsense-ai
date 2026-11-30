import pandas as pd
import pytest

from demandsense.dataset import Fixture, generate, load_panel


@pytest.mark.parametrize(('mutate', 'error'), [
    (lambda frame: pd.concat([frame, frame.iloc[[0]]]), 'duplicate'),
    (lambda frame: frame.drop(index=2), 'complete daily calendar'),
    (lambda frame: frame.assign(sales=-1), 'nonnegative integers'),
    (lambda frame: frame.assign(date='20240101'), 'YYYY-MM-DD'),
    (lambda frame: frame.assign(promotion=2), '0 or 1'),
    (lambda frame: frame.assign(latent_demand=0, sales=1), 'min'),
    (lambda frame: frame.assign(store='S/1'), 'invalid store'),
    (lambda frame: frame.drop(columns='latent_demand'), 'expected a nonempty CSV'),
])
def test_invalid_panel(tmp_path, mutate, error):
    path = tmp_path / 'invalid.csv'
    mutate(generate(Fixture(2, 2, 8))).to_csv(path, index=False)
    with pytest.raises(ValueError, match=error):
        load_panel(path)


def test_extra_csv_field_is_rejected(tmp_path):
    path = tmp_path / 'extra.csv'
    frame = generate(Fixture(1, 1, 7))
    path.write_text('\n'.join([','.join(frame.columns), *(
        f'extra,{line}' for line in frame.to_csv(index=False).splitlines()[1:]
    )]))
    with pytest.raises(ValueError, match='expected a nonempty CSV'):
        load_panel(path)


def test_synthetic_signals_are_present():
    panel = generate(Fixture(2, 4, 84))
    intermittent = panel[panel.sku == 'SKU-004']
    assert 0 < intermittent.latent_demand.eq(0).sum() < len(intermittent)
    assert panel.promotion.nunique() == 2
    assert (panel.sales < panel.latent_demand).any()
