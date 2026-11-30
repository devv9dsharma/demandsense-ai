import csv
from datetime import date, timedelta
import json
import math
import subprocess
import sys

import pytest

from demandsense.run import ARTIFACTS
from demandsense.io import sha256
from test_fixture_cli import cli


def read_csv(path):
    with path.open(newline='') as file:
        return list(csv.DictReader(file))


def test_normal_entry_point_reconciles_metrics_and_ledgers(tmp_path):
    fixture, output = tmp_path / 'fixture.csv', tmp_path / 'runs'
    cli('generate', '--profile', 'tiny', '--output', fixture)
    command = ('evaluate', '--input', fixture, '--output', output,
               '--calibration-folds', 2, '--evaluation-folds', 4)
    first = json.loads(cli(*command).stdout)
    directory = output / first['run_id']
    manifest = json.loads((directory / 'manifest.json').read_text())
    summary = manifest['observed_results']
    assert summary['series'] == 6
    assert summary['residuals_per_series'] == 12
    assert set(p.name for p in directory.iterdir()) == set(ARTIFACTS)
    assert manifest['input']['sha256'] == sha256(fixture)
    for name, entry in manifest['artifacts'].items():
        assert sha256(directory / name) == entry['sha256']

    for fold in json.loads((directory / 'folds.json').read_text()):
        assert date.fromisoformat(fold['horizon_end']) - date.fromisoformat(fold['origin']) == timedelta(days=6)
        assert fold['last_training_label'] < fold['origin']
    residuals = read_csv(directory / 'calibration.csv')
    assert len(residuals) == 72
    assert max(row['window_end'] for row in residuals) < summary['evaluation_start']

    forecasts = read_csv(directory / 'forecasts.csv')
    assert len(forecasts) == 168
    for model, metrics in summary['forecast']['latent_demand'].items():
        demand = sum(int(row['latent_demand']) for row in forecasts)
        error = math.fsum(abs(int(row['latent_demand']) - float(row[model])) for row in forecasts)
        assert metrics['actual_units'] == demand
        assert metrics['wape'] == pytest.approx(error / demand)
        assert metrics['mae'] == pytest.approx(error / len(forecasts))

    all_inventory = read_csv(directory / 'inventory.csv')
    paired = {}
    for policy, metrics in summary['inventory'].items():
        rows = [row for row in all_inventory if row['policy'] == policy]
        by_day = {(row['store'], row['sku'], row['date']): row for row in rows}
        paired[policy] = {key: int(row['demand']) for key, row in by_day.items()}
        for key, row in by_day.items():
            opening, arrivals, fulfilled, closing = (int(row[field]) for field in
                                                       ('opening', 'arrivals', 'fulfilled', 'closing'))
            assert opening + arrivals == fulfilled + closing
            if arrivals:
                placed = (date.fromisoformat(key[-1]) - timedelta(days=3)).isoformat()
                assert int(by_day[(*key[:2], placed)]['ordered']) == arrivals
                assert by_day[(*key[:2], placed)]['scheduled_arrival'] == key[-1]
        assert metrics['cost'] == sum(int(row['closing']) * 0.25 + int(row['shortage']) * 3 for row in rows)
        assert metrics['fill_rate'] == sum(int(row['fulfilled']) for row in rows) / metrics['demand']
    assert paired['fixed_reorder_point'] == paired['forecast_order_up_to']

    manifest_digest = sha256(directory / 'manifest.json')
    assert json.loads(cli(*command).stdout) == first
    assert sha256(directory / 'manifest.json') == manifest_digest
    fixture.write_text(fixture.read_text() + '\n')
    failed = subprocess.run([sys.executable, '-m', 'demandsense', *map(str, command)],
                            capture_output=True, text=True)
    assert failed.returncode == 2
    assert 'provenance SHA-256 differs' in failed.stderr
    assert json.loads((output / 'latest.json').read_text())['run_id'] == first['run_id']


def test_zero_demand_and_missing_history(tmp_path):
    zero = tmp_path / 'zero.csv'
    with zero.open('w') as stream:
        stream.write('date,store,sku,promotion,available_units,sales,latent_demand\n')
        for offset in range(56):
            stream.write(f'{date(2024, 1, 1) + timedelta(days=offset)},S01,SKU-001,0,0,0,0\n')
    output = tmp_path / 'runs'
    result = json.loads(cli('evaluate', '--input', zero, '--output', output,
                            '--calibration-folds', 2, '--evaluation-folds', 1).stdout)
    summary = json.loads((output / result['run_id'] / 'summary.json').read_text())
    for score in summary['forecast']['latent_demand'].values():
        assert score['mae'] == 0
        assert score['wape'] is None
    for policy in summary['inventory'].values():
        assert policy['fill_rate'] is None
        assert policy['cost'] == policy['ordered'] == 0
    failed = subprocess.run([sys.executable, '-m', 'demandsense', 'evaluate', '--input', str(zero),
                             '--output', str(output)], capture_output=True, text=True)
    assert failed.returncode == 2
    assert 'daily observations per series' in failed.stderr
