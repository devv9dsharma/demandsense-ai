import pytest

from demandsense.inventory import fixed_reorder, order_up_to, replay, summarize


def test_replay_arrival_timing_and_conservation():
    plan = [5, 3, 0, 0]
    rows = replay([3, 3, 4, 3], 2, 2, lambda day, _: plan[day])
    assert [r.arrivals for r in rows] == [0, 0, 5, 3]
    assert [r.fulfilled for r in rows] == [2, 0, 4, 3]
    assert [r.closing for r in rows] == [0, 0, 1, 1]
    assert [r.outstanding for r in rows] == [5, 8, 3, 0]
    assert [r.inventory_position for r in rows] == [0, 5, 4, 1]
    for day, row in enumerate(rows):
        assert row.opening + row.arrivals == row.fulfilled + row.closing
        assert row.fulfilled + row.shortage == row.demand
        previous = rows[day - 1].outstanding if day else 0
        assert previous + row.ordered == row.arrivals + row.outstanding
    result = summarize(rows, 0.25, 3)
    assert result['fill_rate'] == 9 / 13
    assert result['cost'] == 12.5


def test_inventory_position_prevents_unnecessary_orders():
    rows = replay([0, 0, 0], 0, 2, lambda _, position: order_up_to(position, 5))
    assert [r.ordered for r in rows] == [5, 0, 0]
    assert fixed_reorder(3, 3, 6) == 6
    assert fixed_reorder(4, 3, 6) == 0
    assert summarize(rows, 0.25, 3)['fill_rate'] is None
    assert fixed_reorder(0, 0, 0) == 0


@pytest.mark.parametrize(('demand', 'initial', 'lead', 'order'), [
    ([-1], 0, 3, 0), ([1], -1, 3, 0), ([1], 0, 0, 0), ([1], 0, 3, -1),
])
def test_invalid_replay_inputs(demand, initial, lead, order):
    with pytest.raises(ValueError):
        replay(demand, initial, lead, lambda *_: order)
