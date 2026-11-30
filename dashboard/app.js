'use strict';

const byId = id => document.getElementById(id);
const setText = (id, text) => { byId(id).textContent = text; };
const number = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const percentage = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 });
const cost = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dayLabel = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const date = iso => dayLabel.format(new Date(`${iso}T00:00:00Z`));
const units = value => `${number.format(value)} units`;
const percent = value => value === null ? '—' : percentage.format(value);
const signed = value => `${value > 0 ? '+' : ''}${number.format(value)}`;
const quantity = (rows, field) => rows.reduce((total, row) => total + row[field], 0);
const UP_TO = 'forecast_order_up_to';
const FIXED = 'fixed_reorder_point';
const COLORS = { purple: '#6941d7', teal: '#087967', blue: '#51698f' };
let run;
let drawing;

function el(tag, text, klass) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (klass) node.className = klass;
  return node;
}

function setOptions(id, values, selected, format = value => value) {
  const select = byId(id);
  select.replaceChildren(...values.map(value => new Option(format(value), value)));
  if (values.includes(selected)) select.value = selected;
}

function metrics(rows) {
  byId('metrics').replaceChildren(...rows.map(([label, value, note]) => {
    const tile = el('div', undefined, 'metric');
    tile.append(el('div', label, 'metric-label'), el('strong', value, 'metric-value'), el('div', note, 'metric-note'));
    return tile;
  }));
}

function details(title, subtitle, pairs) {
  setText('detail-title', title);
  setText('detail-subtitle', subtitle);
  byId('details').replaceChildren(...pairs.map(([label, value]) => {
    const row = el('div');
    row.append(el('dt', label), el('dd', value));
    return row;
  }));
}

function table(head, body, id = 'table') {
  const header = el('tr');
  for (const text of head) {
    const cell = el('th', text);
    cell.scope = 'col';
    header.append(cell);
  }
  byId(`${id}-head`).replaceChildren(header);
  byId(`${id}-body`).replaceChildren(...body.map(values => {
    const row = el('tr');
    for (const text of values) row.append(el('td', text));
    return row;
  }));
}

function chart(title, subtitle, context, dates, lines) {
  setText('chart-title', title);
  setText('chart-subtitle', subtitle);
  setText('chart-context', context);
  byId('legend').replaceChildren(...lines.map(line => {
    const marker = el('i', undefined, line.dashed ? 'dashed' : '');
    marker.style.setProperty('--line', line.color);
    const item = el('span', undefined, 'legend-item');
    item.append(marker, document.createTextNode(line.name));
    return item;
  }));
  byId('chart').setAttribute('aria-label', `${title} for ${context}. Numeric values appear in the table below.`);
  drawing = { dates, lines };
  drawChart();
}

function drawChart() {
  if (!drawing) return;
  const canvas = byId('chart');
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio, ratio);
  const { dates, lines } = drawing;
  const max = Math.max(1, ...lines.flatMap(line => line.values));
  const rawStep = max / 4;
  const power = 10 ** Math.floor(Math.log10(rawStep));
  const step = Math.max(1, ([1, 2, 2.5, 5, 10].find(factor => factor * power >= rawStep) || 10) * power);
  const limit = step * 4;
  const left = limit >= 1000 ? 55 : 39;
  const right = width - 15;
  const bottom = height - 28;
  const top = 9;
  const x = index => left + (right - left) * index / Math.max(1, dates.length - 1);
  const y = value => bottom - (bottom - top) * value / limit;
  ctx.font = '12px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif';
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'right';
  for (let tick = 0; tick <= 4; tick += 1) {
    const position = y(tick * step);
    ctx.strokeStyle = '#e9eaf2';
    ctx.beginPath(); ctx.moveTo(left, position); ctx.lineTo(right, position); ctx.stroke();
    ctx.fillStyle = '#62667e';
    ctx.fillText(number.format(tick * step), left - 8, position);
  }
  ctx.textAlign = 'center';
  const labels = dates.length <= 7 && width > 410 ? dates.length : width > 480 ? 6 : 4;
  for (let tick = 0; tick < labels; tick += 1) {
    const index = Math.round(tick * (dates.length - 1) / (labels - 1));
    ctx.fillText(date(dates[index]), Math.min(right - 9, x(index)), bottom + 17);
  }
  for (const line of lines) {
    ctx.beginPath();
    line.values.forEach((value, index) => {
      if (index === 0) ctx.moveTo(x(index), y(value));
      else ctx.lineTo(x(index), y(value));
    });
    ctx.strokeStyle = line.color;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.lineWidth = line.emphasis ? 3 : 2;
    ctx.setLineDash(line.dashed ? [5, 5] : []);
    ctx.stroke();
    ctx.setLineDash([]);
    if (dates.length <= 7) {
      for (const [index, value] of line.values.entries()) {
        ctx.beginPath(); ctx.arc(x(index), y(value), 3.2, 0, 2 * Math.PI);
        ctx.fillStyle = line.color; ctx.fill();
      }
    }
  }
}

function showForecast(series, week) {
  const score = run.summary.forecast.latent_demand;
  const model = score.hist_gradient_boosting;
  const naive = score.seasonal_naive;
  const rows = series.forecasts[week];
  metrics([
    ['Boosted WAPE', percent(model.wape), 'All store–SKU pairs'],
    ['Seasonal naive WAPE', percent(naive.wape), 'Matching weekday last week'],
    ['Boosted MAE · units', number.format(model.mae), `${number.format(model.observations)} scored forecasts`],
  ]);
  chart('7-day unit forecast', 'Actual demand and two forecasts', `${series.store} / ${series.sku}`,
    rows.map(row => row.date), [
      { name: 'Seasonal naive', color: COLORS.blue, dashed: true, values: rows.map(row => row.seasonal_naive) },
      { name: 'Latent demand', color: COLORS.teal, values: rows.map(row => row.latent_demand) },
      { name: 'Boosted forecast', color: COLORS.purple, emphasis: true, values: rows.map(row => row.hist_gradient_boosting) },
    ]);
  const forecast = quantity(rows, 'hist_gradient_boosting');
  const latent = quantity(rows, 'latent_demand');
  details('Weekly totals', `${date(week)} to ${date(rows.at(-1).date)}`, [
    ['Boosted forecast', units(forecast)], ['Latent demand', units(latent)],
    ['Recorded sales', units(quantity(rows, 'sales'))], ['Seasonal naive', units(quantity(rows, 'seasonal_naive'))],
    ['Forecast − demand', `${signed(forecast - latent)} units`],
  ]);
  setText('table-title', 'Daily forecast detail');
  setText('table-subtitle', 'Campaign flags are known at the forecast origin.');
  setText('table-context', `${rows.length} days`);
  table(['Date', 'Promotion', 'Seasonal naive', 'Boosted forecast', 'Recorded sales', 'Latent demand'], rows.map(row => [
    date(row.date), row.promotion ? 'Yes' : '—', number.format(row.seasonal_naive),
    number.format(row.hist_gradient_boosting), number.format(row.sales), number.format(row.latent_demand),
  ]));
  setText('footnote', 'Forecast scores use synthetic latent demand. Recorded sales can fall below demand when stock runs out.');
}

function showInventory(series) {
  const aggregate = run.summary.inventory;
  const config = run.summary.config;
  const dynamic = aggregate[UP_TO];
  const fixed = aggregate[FIXED];
  const change = fixed.cost === 0 ? '—' : percent((dynamic.cost - fixed.cost) / fixed.cost);
  metrics([
    ['Forecast-based cost', cost.format(dynamic.cost), 'All store–SKU pairs'],
    ['Cost vs. fixed policy', change, `Fixed cost ${cost.format(fixed.cost)}`],
    ['Forecast-based fill rate', percent(dynamic.fill_rate), `${percent(fixed.fill_rate)} fixed policy`],
  ]);
  const upRows = series.inventory[UP_TO];
  const fixedRows = series.inventory[FIXED];
  chart('Closing units on hand', 'Daily stock after demand is served', `${series.store} / ${series.sku}`,
    upRows.map(row => row.date), [
      { name: 'Fixed reorder point', color: COLORS.blue, dashed: true, values: fixedRows.map(row => row.closing) },
      { name: 'Forecast order-up-to', color: COLORS.purple, emphasis: true, values: upRows.map(row => row.closing) },
    ]);
  details('Replenishment settings', `${series.store} / ${series.sku}`, [
    ['Lead time', `${config.lead} days`], ['Shared starting stock', units(series.initial_stock)],
    ['Fixed reorder point', units(series.fixed_reorder_point)], ['Fixed batch size', units(series.fixed_order_quantity)],
    [`Lead residual at ${percent(config.quantile)}`, units(series.residual_quantile)],
  ]);
  setText('table-title', 'Cost and service');
  setText('table-subtitle', 'Both policies replay the same latent demand path.');
  setText('table-context', 'Simulated cost units');
  const policyRow = (name, values) => [name, number.format(values.demand), number.format(values.fulfilled),
    percent(values.fill_rate), cost.format(values.holding_cost), cost.format(values.shortage_cost), cost.format(values.cost)];
  table(['Policy / scope', 'Demand', 'Fulfilled', 'Fill rate', 'Holding', 'Shortage', 'Total cost'], [
    policyRow('Forecast · all series', dynamic), policyRow('Fixed · all series', fixed),
    policyRow(`Forecast · ${series.sku}`, series.policies[UP_TO]), policyRow(`Fixed · ${series.sku}`, series.policies[FIXED]),
  ]);
  table(['Date', 'Forecast on hand', 'Fixed on hand', 'Forecast ordered', 'Fixed ordered', 'Forecast shortage', 'Fixed shortage'],
    upRows.map((row, index) => [date(row.date), row.closing, fixedRows[index].closing,
      row.ordered, fixedRows[index].ordered, row.shortage, fixedRows[index].shortage]), 'ledger');
  setText('footnote', `Holding costs ${cost.format(config.holding)} per unit-day. Shortage costs ${cost.format(config.shortage)} per unfilled unit. Unfilled demand is lost.`);
}

function render() {
  const params = new URLSearchParams(location.search);
  const view = params.get('view') === 'inventory' ? 'inventory' : 'forecast';
  const all = Object.values(run.series);
  const stores = [...new Set(all.map(row => row.store))];
  setOptions('store', stores, params.get('store'));
  const available = all.filter(row => row.store === byId('store').value);
  setOptions('sku', available.map(row => row.sku), params.get('sku'));
  const series = run.series[`${byId('store').value}/${byId('sku').value}`];
  const weeks = Object.keys(series.forecasts).sort().reverse();
  setOptions('week', weeks, params.get('week'), date);
  byId('week-filter').hidden = view === 'inventory';
  byId('ledger-card').hidden = view !== 'inventory';
  for (const link of document.querySelectorAll('[data-view]')) {
    if (link.dataset.view === view) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
    link.href = `?${new URLSearchParams({ view: link.dataset.view, store: series.store, sku: series.sku, week: byId('week').value })}`;
  }
  const title = view === 'forecast' ? 'Demand forecast' : 'Inventory policies';
  setText('title', title);
  setText('breadcrumb', title);
  setText('subtitle', view === 'forecast' ? 'Compare weekly forecasts against realized demand.' : 'Evaluate replenishment cost and service on the same demand.');
  setText('run-label', `${date(run.summary.evaluation_start)} – ${date(run.summary.evaluation_end)} · Synthetic`);
  setText('dataset-context', `${run.summary.series} store–SKU pairs`);
  if (view === 'forecast') showForecast(series, byId('week').value);
  else showInventory(series);
}

function update(id) {
  const url = new URL(location.href);
  url.searchParams.set(id, byId(id).value);
  history.replaceState(null, '', url);
  render();
}

async function start() {
  try {
    const response = await fetch('/api/run');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    run = await response.json();
    byId('content').hidden = false;
    render();
    for (const id of ['store', 'sku', 'week']) byId(id).addEventListener('change', () => update(id));
    new ResizeObserver(drawChart).observe(byId('chart').parentElement);
  } catch (error) {
    byId('content').hidden = true;
    byId('error').hidden = false;
    setText('error', `The local run could not be loaded (${error.message}). Generate a run with make reproduce, then restart the demo.`);
  } finally {
    byId('loading').hidden = true;
  }
}

start();
