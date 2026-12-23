// Oportunidades: lo que encontró el escáner, agrupado por qué tan avanzado está el setup.
const money = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 1 });
const ago = new Intl.RelativeTimeFormat('es-AR', { numeric: 'auto' });
const SIDES = { long: 'Compra', short: 'Venta' };
const SECTIONS = [
  ['opportunity', 'Oportunidad', 'Los 5 pasos en verde'],
  ['trigger', 'Esperando el gatillo', 'En la zona: falta romper en 5m'],
  ['zone', 'Esperando la zona', 'Al final de una corrección, fuera de la zona'],
  ['no_reward', 'No paga el riesgo', 'Todo en verde, pero el objetivo o el tamaño no dan'],
];
const IDLE_MS = 60_000;
const BUSY_MS = 5_000;

export function createScan(root, button, badge, { api, onPick }) {
  let state = { items: [], running: false, done: 0, total: 0, finished_at: null };
  let side = localStorage.getItem('scanSide') || 'all';
  let timer = null;

  function line(i) {
    const s = i.side ? `<span class="side ${i.side}">${SIDES[i.side]}</span>` : '';
    let what = '';
    if (i.stage === 'zone' && i.zone_away_pct != null) what = `a ${pct.format(i.zone_away_pct)}% de la zona`;
    else if (i.plan) {
      const p = i.plan;
      const entry = p.triggered ? `entrada ${money.format(p.entry)}` : `si rompe ${money.format(p.entry)}`;
      what = `${entry} · stop ${money.format(p.stop)} · objetivo ${money.format(p.target)} · paga ${pct.format(p.reward_risk)}×`;
    } else what = i.detail;
    return `<li data-symbol="${i.symbol}" title="${i.detail}">
      <span class="symbol">${i.symbol}</span>${s}<span class="name">${i.name ?? ''}</span>
      <span class="what">${what}</span></li>`;
  }

  function render() {
    const shown = state.items.filter((i) => side === 'all' || i.side === side);
    const chips = [['all', 'Todas'], ['long', 'Compra'], ['short', 'Venta']]
      .map(([k, label]) => `<button type="button" data-side="${k}" class="${side === k ? 'active' : ''}">${label}</button>`).join('');
    const sections = SECTIONS.map(([stage, title, help]) => {
      const rows = shown.filter((i) => i.stage === stage);
      if (!rows.length) return '';
      return `<h4 class="${stage}">${title} <span class="count">${rows.length}</span></h4>
        <p class="help">${help}</p><ul>${rows.map(line).join('')}</ul>`;
    }).join('');
    const rest = shown.filter((i) => i.stage === 'none').length;
    const progress = state.running
      ? `Revisando ${state.done} de ${state.total}…`
      : state.finished_at
        ? `Revisadas ${state.total} ${ago.format(Math.round((state.finished_at - Date.now() / 1000) / 60), 'minute')}`
        : 'Todavía no terminó la primera vuelta';
    root.innerHTML = `
      <div class="scan-head"><div class="chips">${chips}</div>
        <button type="button" class="ghost" data-act="run" ${state.running ? 'disabled' : ''}>Revisar ahora</button></div>
      <p class="help">${progress}. Usa el zigzag de 2×ATR y los conteos a mano guardados.</p>
      ${sections || '<p class="empty">Ningún símbolo con setup por ahora.</p>'}
      ${rest ? `<p class="help">${rest} sin setup.</p>` : ''}`;
  }

  function renderBadge() {
    const n = state.items.filter((i) => i.stage === 'opportunity').length;
    badge.textContent = n || '';
    badge.hidden = !n;
  }

  async function refresh() {
    clearTimeout(timer);
    try {
      state = await api('/scan');
      renderBadge();
      if (!root.hidden) render();
    } catch { /* sin conexión: se reintenta en la próxima */ }
    timer = setTimeout(refresh, state.running && !root.hidden ? BUSY_MS : IDLE_MS);
  }

  root.addEventListener('click', async (e) => {
    const chip = e.target.closest('button[data-side]');
    if (chip) {
      side = chip.dataset.side;
      localStorage.setItem('scanSide', side);
      render();
      return;
    }
    if (e.target.closest('button[data-act="run"]')) {
      state = await api('/scan', { method: 'POST' });
      state.running = true; // la vuelta arranca en el hilo del escáner, un instante después
      render();
      setTimeout(refresh, 1000);
      return;
    }
    const li = e.target.closest('li[data-symbol]');
    if (li) {
      root.hidden = true;
      onPick(li.dataset.symbol);
    }
  });

  button.addEventListener('click', (e) => {
    e.stopPropagation();
    root.hidden = !root.hidden;
    if (!root.hidden) { render(); refresh(); }
  });
  document.addEventListener('click', (e) => {
    if (!root.hidden && !root.contains(e.target) && !button.contains(e.target)) root.hidden = true;
  });

  refresh();
}
