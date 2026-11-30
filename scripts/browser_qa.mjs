// Optional browser check and screenshots. The demo itself needs only Python.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const chromePath = process.env.CHROME_BIN ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const venv = process.env.VENV ?? '.venv';
const work = process.env.WORK ?? 'build/default';
const output = process.env.DEMO_SHOT_DIR ?? 'build/screenshots';
const profile = await mkdtemp(join(tmpdir(), 'demandsense-chrome-'));
const children = [];
const viewport = { width: 1440, height: 1100, deviceScaleFactor: 1, mobile: false };
let socket;

function launch(command, args) {
  const child = spawn(command, args, { detached: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const state = { child, log: '', failure: null };
  children.push(state);
  child.on('error', error => { state.failure = error; });
  for (const stream of [child.stdout, child.stderr]) stream.on('data', chunk => { state.log = (state.log + chunk).slice(-4000); });
  return state;
}

async function waitFor(operation, description) {
  const deadline = Date.now() + 12000;
  while (Date.now() < deadline) {
    const value = await operation();
    if (value) return value;
    await delay(100);
  }
  throw new Error(`Timed out waiting for ${description}`);
}

function inspect(state) {
  if (state.failure) throw state.failure;
  if (state.child.exitCode !== null) throw new Error(state.log);
  return state.log;
}

function connect(ws) {
  let id = 0;
  const pending = new Map();
  ws.addEventListener('message', ({ data }) => {
    const response = JSON.parse(data);
    const handler = pending.get(response.id);
    if (!handler) return;
    pending.delete(response.id);
    clearTimeout(handler.timer);
    if (response.error) handler.reject(new Error(JSON.stringify(response.error)));
    else handler.resolve(response.result);
  });
  return (method, params = {}) => new Promise((resolve, reject) => {
    const key = ++id;
    const timer = setTimeout(() => {
      pending.delete(key);
      reject(new Error(`No browser response for ${method}`));
    }, 12000);
    pending.set(key, { resolve, reject, timer });
    ws.send(JSON.stringify({ id: key, method, params }));
  });
}

try {
  const demo = launch('make', ['demo', `VENV=${venv}`, `WORK=${work}`, 'PORT=0']);
  const url = await waitFor(() => inspect(demo).match(/http:\/\/127\.0\.0\.1:\d+/)?.[0], 'demo URL');
  const chrome = launch(chromePath, ['--headless', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-component-update', '--disable-sync',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank']);
  const port = await waitFor(() => inspect(chrome).match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)\//)?.[1], 'Chrome debugger');
  const connection = `http://127.0.0.1:${port}`;
  const targets = await (await fetch(`${connection}/json/list`)).json();
  const version = await (await fetch(`${connection}/json/version`)).json();
  socket = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl);
  await waitFor(() => {
    if (socket.readyState >= WebSocket.CLOSING) throw new Error('Chrome debugger connection closed');
    return socket.readyState === WebSocket.OPEN;
  }, 'Chrome debugger connection');
  const call = connect(socket);
  const js = async expression => {
    const value = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (value.exceptionDetails) throw new Error(value.result.description);
    return value.result.value;
  };
  const ready = title => waitFor(() => js(`document.querySelector('#title')?.textContent === ${JSON.stringify(title)} && document.querySelector('#table-body')?.rows.length > 0 && !document.querySelector('#content')?.hidden`), title);
  const fingerprints = {};
  const capture = async filename => {
    await js('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))');
    const { data } = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
    const bytes = Buffer.from(data, 'base64');
    await writeFile(join(output, filename), bytes);
    fingerprints[filename] = createHash('sha256').update(bytes).digest('hex');
  };

  await mkdir(output, { recursive: true });
  await call('Emulation.setDeviceMetricsOverride', viewport);
  await call('Page.navigate', { url });
  await ready('Demand forecast');
  assert.equal(await js(`document.querySelector('#table-body').rows.length`), 7);
  const runId = await js(`fetch('/api/run').then(response => response.json()).then(data => data.run_id)`);
  await capture('forecast.png');

  for (const [id, value] of [['store', 'S02'], ['sku', 'SKU-004']]) {
    await js(`{const field = document.getElementById('${id}'); field.value = '${value}'; field.dispatchEvent(new Event('change'));}`);
  }
  const earlierWeek = await js(`{const field = document.querySelector('#week'); field.selectedIndex = 1;
    field.dispatchEvent(new Event('change')); field.value;}`);
  assert.equal(await js(`new URLSearchParams(location.search).get('week')`), earlierWeek);
  assert.equal(await js(`document.querySelector('#chart-context').textContent`), 'S02 / SKU-004');
  await js(`document.querySelector('[data-view="inventory"]').click()`);
  await ready('Inventory policies');
  assert.equal(await js(`document.querySelector('#chart-context').textContent`), 'S02 / SKU-004');
  assert.equal(await js(`document.querySelector('#table-body').rows.length`), 4);
  await capture('inventory.png');
  await js(`document.querySelector('#ledger-card summary').click()`);
  const ledgerDays = await js(`document.querySelector('#ledger-card').open && document.querySelector('#ledger-body').rows.length`);
  assert.equal(ledgerDays, 56);

  await call('Emulation.setDeviceMetricsOverride', { ...viewport, width: 390, height: 844, mobile: true });
  await js(`document.querySelector('[data-view="forecast"]').click()`);
  await ready('Demand forecast');
  const mobileFits = await js(`document.documentElement.scrollWidth === window.innerWidth`);
  assert.equal(mobileFits, true);
  await capture('mobile.png');
  const evidence = { run_id: runId, browser: version.Browser, desktop_viewport: [viewport.width, viewport.height],
    mobile_viewport: [390, 844], sku_filter: 'S02 / SKU-004', tested_week: earlierWeek,
    forecast_days_rendered: 7, inventory_comparison_rows: 4, inventory_ledger_days: ledgerDays,
    mobile_no_horizontal_page_scroll: mobileFits, screenshots_sha256: fingerprints };
  await writeFile(join(output, 'browser.json'), `${JSON.stringify(evidence, null, 2)}\n`);
  console.log(`Dashboard checks passed. Screenshots and browser receipt saved to ${output}.`);
} finally {
  if (socket?.readyState === WebSocket.OPEN) socket.close();
  for (const { child } of children.reverse()) {
    if (!child.pid || child.exitCode !== null || child.signalCode !== null) continue;
    const exited = once(child, 'exit');
    process.kill(-child.pid, 'SIGTERM');
    await Promise.race([exited, delay(2500)]);
  }
  await rm(profile, { recursive: true, force: true });
}
