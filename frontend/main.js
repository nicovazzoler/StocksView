// Pantalla del visor: elige acción, temporalidad y estilo, y pide las velas a la API.
import { createViewer } from './chart.js';
import { createEditor } from './editor.js';
import { createLists } from './lists.js';
import { createPanel } from './panel.js';
import { createPositions } from './positions.js';
import { createScan } from './scan.js';
import { createSearch } from './search.js';

const $ = (id) => document.getElementById(id);
const state = {
  symbol: localStorage.getItem('symbol') || 'AAPL',
  tf: localStorage.getItem('tf') || '1D',
  style: localStorage.getItem('style') || 'candles',
  zigzag: localStorage.getItem('zigzag') !== 'off',
  counts: localStorage.getItem('counts') !== 'off',
  atrMult: Number(localStorage.getItem('atrMult')) || 2,
};
const viewer = createViewer($('chart'), $('legend'));
const panel = createPanel($('counts'), {
  onSelect: (count) => viewer.setCount(count),
  onOpenPosition: (plan) => positions.openFrom(state.symbol, plan),
});
const editor = createEditor($('editor'), {
  api,
  viewer,
  setStatus,
  onSaved: () => { loadAnalysis(); loadMethod(); },
});
viewer.onClick(editor.onChartClick);
// Todas las horas en UTC, igual que el gráfico.
const clock = new Intl.DateTimeFormat('es-AR', {
  timeZone: 'UTC', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
});
// Las velas de 1D y 1W vienen a medianoche UTC: se muestran como fecha sola.
const day = new Intl.DateTimeFormat('es-AR', { timeZone: 'UTC', day: '2-digit', month: '2-digit' });
const INTRADAY = new Set(['4h', '1h', '15m', '5m']);
// Con el mercado abierto se vuelve a pedir solo; el backend decide si va a Yahoo.
const AUTO_REFRESH_MS = 60_000;
let autoTimer = null;
let requestId = 0;
let analysisId = 0;
let methodId = 0;
let methodSymbol = null;
let multTimer = null;
let symbolGroups = [];
let shownKey = null;

const API_TIMEOUT_MS = 30_000;

// Un pedido que no vuelve en API_TIMEOUT_MS se corta con un aviso en vez de quedar colgado.
// `signal` cancela pedidos de un gráfico que ya no está en pantalla.
async function api(path, { signal, ...options } = {}) {
  const timeout = AbortSignal.timeout(API_TIMEOUT_MS);
  let res;
  try {
    res = await fetch(`/api${path}`, { ...options, signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  } catch (err) {
    if (timeout.aborted) throw new Error(`el servidor no respondió en ${API_TIMEOUT_MS / 1000} s`);
    throw err;
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `Error ${res.status}`);
  return body;
}

function setStatus(html) {
  $('status').innerHTML = html;
}

function markActive(groupId, attr, value) {
  for (const b of $(groupId).querySelectorAll('button')) b.classList.toggle('active', b.dataset[attr] === value);
}

const KIND = { index: 'Índice', etf: 'ETF', crypto: 'Cripto' };

// `groups` viene de /api/symbols: "Mis símbolos" y una entrada por lista (país, top mundial).
function renderSymbols(groups) {
  symbolGroups = groups;
  const known = groups.some((g) => g.items.some((i) => i.symbol === state.symbol));
  const extra = known ? [] : [{ id: 'mine', name: 'Mis símbolos', items: [{ symbol: state.symbol, kind: 'stock' }] }];
  const option = (i) => {
    const label = [KIND[i.kind], i.symbol, i.name].filter(Boolean).join(' · ');
    return `<option value="${i.symbol}"${i.symbol === state.symbol ? ' selected' : ''}>${label}</option>`;
  };
  $('symbol').innerHTML = [...extra, ...groups]
    .map((g) => `<optgroup label="${g.name}">${g.items.map(option).join('')}</optgroup>`).join('');
  // Quitar solo borra de "Mis símbolos"; lo de una lista se saca quitando la lista.
  const mine = groups.find((g) => g.id === 'mine');
  $('remove-symbol').disabled = !mine?.items.some((i) => i.symbol === state.symbol);
}

// Mientras Yahoo trae velas por detrás se pregunta cada tanto si terminó (un pedido chico) y
// recién entonces se vuelve a bajar el gráfico. Como mucho POLL_MAX veces.
const POLL_MS = 2000;
const POLL_MAX = 30;
let pollTimer = null;
// Uno por tipo de pedido: al pedir el gráfico nuevo se cancela lo que quedaba del anterior.
const inFlight = {};
function fresh(kind) {
  inFlight[kind]?.abort();
  inFlight[kind] = new AbortController();
  return inFlight[kind].signal;
}

async function load({ refresh = false, poll = false } = {}) {
  const id = ++requestId;
  clearTimeout(pollTimer);
  const { symbol, tf } = state;
  if (!poll) setStatus(`Cargando ${symbol} ${tf}…`);
  try {
    const params = new URLSearchParams({ symbol, tf, refresh });
    const data = await api(`/candles?${params}`, { signal: fresh('candles') });
    if (id !== requestId) return; // llegó tarde: el usuario ya cambió de gráfico
    viewer.setData(data.candles, symbol, tf);
    drawPosition();
    const last = data.candles.at(-1);
    const parts = [
      `${data.candles.length} velas`,
      last ? `última ${(INTRADAY.has(tf) ? clock : day).format(last.time * 1000)}` : 'sin velas',
      data.last_fetch ? `Yahoo ${clock.format(data.last_fetch * 1000)}` : null,
      data.refreshing ? 'actualizando con Yahoo…' : data.source === 'cache' ? 'desde la base' : 'recién bajadas',
      data.market_open ? 'mercado abierto' : 'mercado cerrado',
      'hora UTC',
    ].filter(Boolean);
    const warning = data.warning ? ` · <span class="warning">Yahoo falló, se muestra lo guardado: ${data.warning}</span>` : '';
    setStatus(parts.join(' · ') + warning);
    scheduleAuto(data.market_open);
    if (data.refreshing) waitForYahoo(id, symbol);
    loadAnalysis();
    loadMethod();
  } catch (err) {
    if (id === requestId) setStatus(`<span class="warning">${err.message}</span>`);
  }
}

function waitForYahoo(id, symbol, tries = 0) {
  pollTimer = setTimeout(async () => {
    if (id !== requestId) return;
    try {
      const { refreshing } = await api(`/candles/refreshing?${new URLSearchParams({ symbol })}`);
      if (id !== requestId) return;
      if (!refreshing || tries + 1 >= POLL_MAX) load({ poll: true });
      else waitForYahoo(id, symbol, tries + 1);
    } catch {
      if (id === requestId) load({ poll: true });
    }
  }, POLL_MS);
}

// En 1W y 1D el motor puede agrandar el multiplicador para contar el grado de esa temporalidad.
let zigzagMult = null;
const fmtMult = (m) => Number(m.toFixed(1)).toLocaleString('es-AR');
const zigzagLabel = () => {
  const used = zigzagMult ?? state.atrMult;
  const label = `Zigzag ${fmtMult(used)}×ATR`;
  return used > state.atrMult ? `${label} (grado de ${state.tf})` : label;
};

// Pide pivotes y conteos al motor para el gráfico que está en pantalla.
async function loadAnalysis() {
  if (!state.zigzag && !state.counts) return;
  const id = ++analysisId;
  const { symbol, tf, atrMult } = state;
  try {
    const params = new URLSearchParams({ symbol, tf, atr_mult: atrMult });
    const data = await api(`/analysis?${params}`, { signal: fresh('analysis') });
    if (id !== analysisId || symbol !== state.symbol || tf !== state.tf) return;
    zigzagMult = data.zigzag_mult;
    viewer.setPivots(data.pivots, zigzagLabel());
    viewer.setTrigger(data.trigger);
    const chosen = panel.setCounts(data.counts, data);
    if (state.counts) viewer.setCount(chosen);
    // Solo la primera vez que llega el análisis de este gráfico: después manda el zoom de uno.
    const key = `${symbol}|${tf}`;
    if (state.counts && key !== shownKey) {
      shownKey = key;
      viewer.showCount(chosen);
    }
    editor.setAnalysis(data);
  } catch (err) {
    if (id === analysisId) setStatus(`<span class="warning">Análisis: ${err.message}</span>`);
  }
}

// El semáforo mira todas las temporalidades: no depende de la que está en pantalla.
async function loadMethod() {
  if (!state.counts) return;
  const id = ++methodId;
  const { symbol, atrMult } = state;
  // El semáforo de otra acción no sirve mientras llega el nuevo.
  if (symbol !== methodSymbol) {
    panel.setMethod(null);
    viewer.setPlan(null);
  }
  methodSymbol = symbol;
  try {
    const params = new URLSearchParams({ symbol, atr_mult: atrMult });
    const data = await api(`/analysis/mtf?${params}`, { signal: fresh('mtf') });
    if (id !== methodId || symbol !== state.symbol) return;
    panel.setMethod(data.method, data.summary);
    viewer.setPlan(data.method.plan);
  } catch (err) {
    if (id === methodId) setStatus(`<span class="warning">Método: ${err.message}</span>`);
  }
}

function scheduleAuto(marketOpen) {
  clearTimeout(autoTimer);
  if (marketOpen) autoTimer = setTimeout(() => !document.hidden && load(), AUTO_REFRESH_MS);
}

function select(key, value) {
  state[key] = value;
  localStorage.setItem(key, value);
}

$('symbol').addEventListener('change', (e) => {
  select('symbol', e.target.value);
  renderSymbols(symbolGroups);
  load();
});

$('timeframes').addEventListener('click', (e) => {
  const tf = e.target.dataset.tf;
  if (!tf) return;
  select('tf', tf);
  markActive('timeframes', 'tf', tf);
  load();
});

$('styles').addEventListener('click', (e) => {
  const style = e.target.dataset.style;
  if (!style) return;
  select('style', style);
  markActive('styles', 'style', style);
  viewer.setStyle(style);
});

$('refresh').addEventListener('click', () => load({ refresh: true }));

$('zz-on').addEventListener('change', (e) => {
  state.zigzag = e.target.checked;
  localStorage.setItem('zigzag', state.zigzag ? 'on' : 'off');
  viewer.setZigzagVisible(state.zigzag, zigzagLabel());
  loadAnalysis();
});

$('counts-on').addEventListener('change', (e) => {
  state.counts = e.target.checked;
  localStorage.setItem('counts', state.counts ? 'on' : 'off');
  viewer.setCountVisible(state.counts);
  panel.setVisible(state.counts);
  if (!state.counts) viewer.setPlan(null);
  loadAnalysis();
  loadMethod();
});

// Espera a que se deje de tocar el número para no pedir un análisis por cada flechita.
$('zz-mult').addEventListener('input', (e) => {
  const mult = Number(e.target.value);
  if (!(mult > 0)) return;
  state.atrMult = mult;
  localStorage.setItem('atrMult', mult);
  clearTimeout(multTimer);
  multTimer = setTimeout(() => { loadAnalysis(); loadMethod(); }, 250);
});

// Lo que ya está en alguna lista se abre; lo nuevo se suma a "Mis símbolos" y se abre.
async function openSymbol(symbol, known) {
  try {
    const groups = known ? symbolGroups : await api('/symbols', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ symbol }),
    });
    select('symbol', symbol);
    renderSymbols(groups);
    load();
  } catch (err) {
    setStatus(`<span class="warning">${err.message}</span>`);
  }
}

createSearch($('add-symbol'), $('new-symbol'), $('search-results'), {
  api, groups: () => symbolGroups, onPick: openSymbol,
});

$('remove-symbol').addEventListener('click', async () => {
  const groups = await api(`/symbols/${encodeURIComponent(state.symbol)}`, { method: 'DELETE' });
  const first = groups[0]?.items[0]?.symbol;
  if (!first) return;
  select('symbol', first);
  renderSymbols(groups);
  load();
});

// Las posiciones abiertas del símbolo que se está mirando se dibujan en el gráfico.
let openPositions = [];
function drawPosition() {
  viewer.setPosition(openPositions.find((p) => p.symbol === state.symbol) ?? null);
}
const positions = createPositions($('positions'), $('positions-button'), $('positions-badge'), {
  api,
  onPick: (symbol) => openSymbol(symbol, symbolGroups.some((g) => g.items.some((i) => i.symbol === symbol))),
  onChange: (list) => { openPositions = list.filter((p) => p.closed_at == null); drawPosition(); },
});

createScan($('scan'), $('scan-button'), $('scan-badge'), {
  api,
  onPick: (symbol) => openSymbol(symbol, symbolGroups.some((g) => g.items.some((i) => i.symbol === symbol))),
});

createLists($('lists'), $('lists-button'), {
  api,
  setStatus,
  onChange: (groups) => renderSymbols(groups),
});

document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });

markActive('timeframes', 'tf', state.tf);
markActive('styles', 'style', state.style);
viewer.setStyle(state.style);
$('zz-on').checked = state.zigzag;
$('zz-mult').value = state.atrMult;
$('counts-on').checked = state.counts;
viewer.setZigzagVisible(state.zigzag, zigzagLabel());
viewer.setCountVisible(state.counts);
panel.setVisible(state.counts);
// En pantallas chicas el panel arranca cerrado para no tapar las velas.
if (matchMedia('(max-width: 600px)').matches) $('side').classList.add('collapsed');
renderSymbols(await api('/symbols'));
editor.loadDefaults();
load();
