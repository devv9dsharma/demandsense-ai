"""Reproduce the default workload twice and smoke-test the real offline demo."""

import argparse
import hashlib
from http import HTTPStatus
import json
import os
from pathlib import Path
import platform
import re
import selectors
import subprocess
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def required(condition, message):
    if not condition:
        raise RuntimeError(message)


def reproduce(venv, work):
    command = ['make', 'reproduce', 'PROFILE=default', f'VENV={venv}', f'WORK={work}',
               'CALIBRATION_FOLDS=4', 'EVALUATION_FOLDS=8', 'FIXTURE_FLAGS=', 'EVAL_FLAGS=']
    measure = platform.system() == 'Darwin'
    result = subprocess.run(['/usr/bin/time', '-l', *command] if measure else command,
                            capture_output=True, text=True, check=True)
    pointer = json.loads((work / 'runs/latest.json').read_text())
    run = work / 'runs' / pointer['run_id']
    artifacts = json.loads((run / 'manifest.json').read_text())['artifacts']
    required(all(digest(run / name) == record['sha256'] and (run / name).stat().st_size == record['bytes']
                 for name, record in artifacts.items()), 'artifact hash or size differs from manifest')
    timings = {}
    if measure:
        wall = re.search(r'([\d.]+) real\s+([\d.]+) user\s+([\d.]+) sys', result.stderr)
        memory = re.search(r'(\d+)\s+maximum resident set size', result.stderr)
        required(wall and memory, f'could not parse macOS time output: {result.stderr}')
        timings = {'wall_seconds': float(wall[1]), 'user_seconds': float(wall[2]),
                   'system_seconds': float(wall[3]), 'max_rss_bytes': int(memory[1])}
    print(f'Default run {pointer["run_id"]}: {timings}', flush=True)
    return pointer['run_id'], timings


def snapshot(root):
    # Ignore filesystem metadata and compare every artifact byte by SHA-256.
    return {path.relative_to(root).as_posix(): digest(path) for path in sorted(root.rglob('*')) if path.is_file()}


def smoke(venv, work, expected_run):
    opener = build_opener(ProxyHandler({}))
    env = {**os.environ, 'NO_PROXY': '127.0.0.1'}
    process = subprocess.Popen(['make', 'demo', f'VENV={venv}', f'WORK={work}', 'PORT=0'],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                               start_new_session=True)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            output = b''
            url = None
            for _ in range(6):
                if not selector.select(timeout=5):
                    break
                chunk = os.read(process.stdout.fileno(), 8192)
                output += chunk
                match = re.search(rb'(http://127\.0\.0\.1:\d+)\n', output)
                if match:
                    url = match[1].decode()
                    break
                if not chunk:
                    break
        required(url, f'local demo failed to start: {output.decode()}')
        checks = []
        for route, marker in (('/', b'DemandSense AI'), ('/styles.css', b'.sidebar'),
                              ('/app.js', b'function showInventory'), ('/api/run', expected_run.encode())):
            with opener.open(url + route, timeout=5) as response:
                body = response.read()
                required(response.status == HTTPStatus.OK and marker in body, f'bad response for {route}')
                checks.append({'route': route, 'status': response.status})
                if route == '/api/run':
                    bundle = json.loads(body)
                    required(bundle['run_id'] == expected_run and len(bundle['series']) == 48,
                             'wrong run or series count in demo API')
        try:
            opener.open(url + '/manifest.json', timeout=5).close()
        except HTTPError as error:
            required(error.code == HTTPStatus.NOT_FOUND, 'unexpected error for path outside the allowlist')
            checks.append({'route': '/manifest.json', 'status': error.code})
        else:
            raise RuntimeError('demo served a path outside the allowlist')
        print('Offline demo returned the expected HTML, CSS, JS and default run API.', flush=True)
        return checks
    finally:
        # Stop the make process and its server together, including on a failed smoke check.
        if process.poll() is None:
            import signal
            os.killpg(process.pid, signal.SIGTERM)
        process.communicate(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--venv', required=True)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='clean-', dir=args.work) as temp:
        first, second = Path(temp) / 'first', Path(temp) / 'second'
        run_a, timings_a = reproduce(args.venv, first)
        run_b, timings_b = reproduce(args.venv, second)
        hashes = snapshot(first)
        other = snapshot(second)
        required(run_a == run_b and hashes == other, 'repeated default run produced different output')
        local_bytes = sum((first / name).stat().st_size for name in hashes)
        timings = (timings_a, timings_b)
        budgets = {'max_rss_bytes': 2_000_000_000, 'generated_bytes': 1_000_000_000}
        required(local_bytes <= budgets['generated_bytes'], 'generated files exceeded the 1 GB budget')
        required(all(entry.get('max_rss_bytes', 0) <= budgets['max_rss_bytes'] for entry in timings),
                 'resident memory exceeded the 2 GB budget')
        checks = smoke(args.venv, first, run_a)
        receipt = {'run_id': run_a, 'outputs_identical': True, 'file_sha256': hashes,
                   'reproduction_count': 2, 'demo_http_checks': checks, 'regular_file_bytes': local_bytes,
                   'resource_budgets': budgets, 'measurements': timings, 'threads_per_run': 1,
                   'measurement_scope': 'Each make reproduce invocation. Bytes exclude the Python environment and wheels.',
                   'measurement_tool': '/usr/bin/time -l' if timings_a else None,
                   'environment': {'os': platform.system(), 'macos': platform.mac_ver()[0] or None,
                                   'architecture': platform.machine(), 'python': platform.python_version()}}
        destination = args.work / 'receipt.json'
        destination.write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
        print(f'Acceptance passed. Receipt: {destination}')


if __name__ == '__main__':
    main()
