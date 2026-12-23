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
const STAGE_NAMES = {
  opportunity: 'oportunidad', trigger: 'esperando el gatillo', zone: 'esperando la zona',
  no_reward: 'el riesgo no da', none: 'sin setup',
};
const time = new Intl.DateTimeFormat('es-AR', { timeZone: 'UTC', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
const IDLE_MS = 60_000;
const BUSY_MS = 5_000;

export function createScan(root, button, badge, { api, onPick }) {
  let state = { items: [], running: false, done: 0, total: 0, finished_at: null };
  let side = localStorage.getItem('scanSide') || 'all';
  let timer = null;
  let tab = 'now';
  let events = [];
  // El último cambio que ya viste: los más nuevos se marcan y, si son oportunidades, avisan.
  let seen = Number(localStorage.getItem('scanSeen') || 0);
  let notified = seen;
  let notify = localStorage.getItem('scanNotify') === 'on' && 'Notification' in window && Notification.permission === 'granted';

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

  function renderEvents() {
    const rows = events.filter((e) => side === 'all' || e.side === side).map((e) => {
      const s = e.side ? `<span class="side ${e.side}">${SIDES[e.side]}</span>` : '';
      const up = ['opportunity', 'trigger', 'zone', 'no_reward', 'none'];
      const better = up.indexOf(e.to_stage) < up.indexOf(e.from_stage);
      return `<li data-symbol="${e.symbol}" title="${e.detail}" class="${e.id > seen ? 'new' : ''}">
        <span class="symbol">${e.symbol}</span>${s}<span class="when">${time.format(e.time * 1000)} UTC</span>
        <span class="what"><span class="${better ? 'up' : 'muted'}">${STAGE_NAMES[e.from_stage]} → ${STAGE_NAMES[e.to_stage]}</span>${e.price ? ` · ${money.format(e.price)}` : ''}</span></li>`;
    }).join('');
    const canNotify = 'Notification' in window;
    return `${rows ? `<ul>${rows}</ul>` : '<p class="empty">Todavía no hubo cambios.</p>'}
      ${canNotify ? `<label class="notify"><input type="checkbox" data-act="notify" ${notify ? 'checked' : ''}> Avisarme con una notificación cuando aparezca una oportunidad</label>` : ''}`;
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
    const unread = events.filter((e) => e.id > seen).length;
    const tabs = `<div class="tabs"><button type="button" data-tab="now" class="${tab === 'now' ? 'active' : ''}">Ahora</button>
      <button type="button" data-tab="events" class="${tab === 'events' ? 'active' : ''}">Cambios${unread ? ` <span class="badge-count">${unread}</span>` : ''}</button></div>`;
    const body = tab === 'events' ? renderEvents() : `
      <p class="help">${progress}. Usa el zigzag de 2×ATR y los conteos a mano guardados.</p>
      ${sections || '<p class="empty">Ningún símbolo con setup por ahora.</p>'}
      ${rest ? `<p class="help">${rest} sin setup.</p>` : ''}`;
    root.innerHTML = `${tabs}
      <div class="scan-head"><div class="chips">${chips}</div>
        <button type="button" class="ghost" data-act="run" ${state.running ? 'disabled' : ''}>Revisar ahora</button></div>
      ${body}`;
    if (tab === 'events' && events.length) markSeen();
  }

  function markSeen() {
    seen = Math.max(seen, events[0].id);
    localStorage.setItem('scanSeen', seen);
  }

  // Notificación del navegador por cada oportunidad nueva desde la última vez.
  function announce() {
    const fresh = events.filter((e) => e.id > notified && e.to_stage === 'opportunity');
    if (events.length) notified = Math.max(notified, events[0].id);
    if (!notify) return;
    for (const e of fresh.reverse()) {
      const n = new Notification(`Oportunidad de ${e.side === 'short' ? 'venta' : 'compra'}: ${e.symbol}`, {
        body: e.detail, tag: `scan-${e.id}`,
      });
      n.onclick = () => { window.focus(); onPick(e.symbol); };
    }
  }

  function renderBadge() {
    const n = state.items.filter((i) => i.stage === 'opportunity').length;
    badge.textContent = n || '';
    badge.hidden = !n;
  }

  async function refresh() {
    clearTimeout(timer);
    try {
      [state, events] = await Promise.all([api('/scan'), api('/scan/events?limit=100')]);
      announce();
      renderBadge();
      if (!root.hidden) render();
    } catch { /* sin conexión: se reintenta en la próxima */ }
    timer = setTimeout(refresh, state.running && !root.hidden ? BUSY_MS : IDLE_MS);
  }

  root.addEventListener('change', async (e) => {
    if (e.target.dataset.act !== 'notify') return;
    if (e.target.checked && Notification.permission !== 'granted') {
      const answer = await Notification.requestPermission();
      if (answer !== 'granted') { e.target.checked = false; return; }
    }
    notify = e.target.checked;
    localStorage.setItem('scanNotify', notify ? 'on' : 'off');
  });

  root.addEventListener('click', async (e) => {
    const tabButton = e.target.closest('button[data-tab]');
    if (tabButton) {
      tab = tabButton.dataset.tab;
      render();
      return;
    }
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
    if (!root.hidden && !e.composedPath().includes(root) && !button.contains(e.target)) root.hidden = true;
  });

  refresh();
}
