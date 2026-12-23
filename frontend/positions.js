// Diario: las posiciones que abriste, con su resultado en R, y los límites del día del plan.
const money = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const usd = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 0 });
const signed = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 2, signDisplay: 'always' });
const qty = (x) => new Intl.NumberFormat('es-AR', x < 1 ? { maximumSignificantDigits: 4 } : { maximumFractionDigits: 2 }).format(x);
const day = new Intl.DateTimeFormat('es-AR', { timeZone: 'UTC', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
const SIDES = { long: 'Compra', short: 'Venta' };
const CLOSED_SHOWN = 15;

export function createPositions(root, button, badge, { api, onPick, onChange }) {
  let data = { positions: [], limits: null, rules: null };
  let form = null; // lo que se está cargando: { symbol, side, entry, stop, target, partial, breakeven, shares, kind, setup_tf }
  let closing = null; // id de la posición que se está cerrando

  const open = () => data.positions.filter((p) => p.closed_at == null);

  function limitsLine() {
    const { limits: l, rules: r } = data;
    if (!l || !r) return '';
    const maxRisk = r.capital * r.max_open_risk_pct;
    const warn = (bad, text) => `<span class="${bad ? 'warning' : ''}">${text}</span>`;
    return `<p class="limits">Hoy: ${warn(l.trades_today >= r.max_trades_per_day, `${l.trades_today} de ${r.max_trades_per_day} operaciones`)}
      · ${warn(l.losses_in_row >= r.max_losses_in_row, `${l.losses_in_row} pérdidas seguidas`)}
      · ${warn(l.open_risk_usd > maxRisk, `riesgo abierto ${usd.format(l.open_risk_usd)} de ${usd.format(maxRisk)} USD`)}</p>`;
  }

  function sizeFor(f) {
    const dist = Math.abs(f.entry - f.stop);
    return dist > 0 && data.rules ? (data.rules.capital * data.rules.risk_pct) / dist : 0;
  }

  function renderForm() {
    if (!form) return '';
    const f = form;
    const field = (name, label, value, step = 'any') => `<label>${label}<input name="${name}" type="number" step="${step}" min="0" value="${value ?? ''}"></label>`;
    return `<form class="position-form">
      <div class="form-title">Abrir ${f.symbol}
        <select name="side"><option value="long" ${f.side === 'long' ? 'selected' : ''}>Compra</option><option value="short" ${f.side === 'short' ? 'selected' : ''}>Venta</option></select></div>
      <div class="fields">${field('entry', 'Entrada', f.entry)}${field('stop', 'Stop', f.stop)}${field('target', 'Objetivo', f.target)}${field('shares', 'Cantidad', f.shares ? +f.shares.toFixed(6) : '')}</div>
      <p class="help size">${f.entry && f.stop ? `Con el 1%: ${qty(sizeFor(f))} (${usd.format(sizeFor(f) * f.entry)} USD)` : ''}</p>
      <input name="note" placeholder="Nota (opcional)" value="${f.note ?? ''}">
      <div class="actions"><button type="submit">Guardar</button><button type="button" class="ghost" data-act="cancel">Cancelar</button></div>
    </form>`;
  }

  function row(p) {
    const side = `<span class="side ${p.side}">${SIDES[p.side]}</span>`;
    const result = p.r == null ? '' : `<span class="${p.r >= 0 ? 'up' : 'down'}">${signed.format(p.r)} R · ${signed.format(p.pnl_usd)} USD</span>`;
    if (p.closed_at != null) {
      return `<li class="closed"><span class="symbol" data-symbol="${p.symbol}">${p.symbol}</span>${side}${result}<span class="when">${day.format(p.closed_at * 1000)}</span></li>`;
    }
    const levels = `${qty(p.shares)} a ${money.format(p.entry)} · stop ${money.format(p.stop)}${p.target ? ` · objetivo ${money.format(p.target)}` : ''}`;
    const now = p.last_price != null ? `Ahora ${money.format(p.last_price)}: ${result}` : 'Sin precio de 5m';
    const close = closing === p.id
      ? `<form class="close-form" data-id="${p.id}"><input name="exit" type="number" step="any" min="0" value="${p.last_price ?? ''}"><button type="submit">Cerrar</button><button type="button" class="ghost" data-act="cancel-close">×</button></form>`
      : `${p.stop !== p.entry ? `<button type="button" data-act="breakeven" data-id="${p.id}" class="${p.move_stop ? 'hint' : ''}">Stop a la entrada</button>` : ''}
         <button type="button" data-act="close" data-id="${p.id}">Cerrar</button>
         <button type="button" class="ghost" data-act="delete" data-id="${p.id}" title="Borrar (si fue un error de carga)">Borrar</button>`;
    return `<li class="open"><div><span class="symbol" data-symbol="${p.symbol}">${p.symbol}</span>${side}<span class="levels">${levels}</span></div>
      <div class="now">${now}${p.move_stop ? ' · <b>pasó el final de la 1: stop a la entrada</b>' : ''}</div>
      <div class="actions">${close}</div></li>`;
  }

  function render() {
    const opened = open();
    const closed = data.positions.filter((p) => p.closed_at != null).slice(0, CLOSED_SHOWN);
    root.innerHTML = `${limitsLine()}${renderForm()}
      <h4>Abiertas <span class="count">${opened.length}</span></h4>
      ${opened.length ? `<ul>${opened.map(row).join('')}</ul>` : '<p class="empty">Ninguna. Se abren desde el plan del panel ("Abrí esta posición").</p>'}
      ${closed.length ? `<h4>Cerradas</h4><ul>${closed.map(row).join('')}</ul>` : ''}
      <p class="help">El resultado en R se mide con el stop de la entrada, aunque después se mueva.</p>`;
  }

  function renderBadge() {
    const n = open().length;
    badge.textContent = n || '';
    badge.hidden = !n;
  }

  async function refresh() {
    try {
      data = await api('/positions');
    } catch { return; }
    renderBadge();
    if (!root.hidden) render();
    onChange?.(data.positions);
  }

  async function act(request) {
    try {
      await request();
      await refresh();
    } catch (err) {
      alert(err.message);
    }
  }

  root.addEventListener('input', (e) => {
    const f = e.target.closest('.position-form');
    if (!f || !form) return;
    const { name, value } = e.target;
    form[name] = name === 'side' || name === 'note' ? value : Number(value);
    if (name === 'entry' || name === 'stop') {
      form.shares = sizeFor(form);
      f.querySelector('input[name="shares"]').value = form.shares ? +form.shares.toFixed(6) : '';
    }
    f.querySelector('.size').textContent = form.entry && form.stop ? `Con el 1%: ${qty(sizeFor(form))} (${usd.format(sizeFor(form) * form.entry)} USD)` : '';
  });

  root.addEventListener('submit', (e) => {
    e.preventDefault();
    if (e.target.classList.contains('position-form')) {
      const body = { ...form };
      if (!body.target) delete body.target;
      act(async () => {
        await api('/positions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        form = null;
      });
    } else if (e.target.classList.contains('close-form')) {
      const exit_price = Number(e.target.querySelector('input').value);
      const id = e.target.dataset.id;
      act(async () => {
        await api(`/positions/${id}/close`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ exit_price }) });
        closing = null;
      });
    }
  });

  root.addEventListener('click', (e) => {
    const sym = e.target.closest('[data-symbol]');
    if (sym) { root.hidden = true; onPick(sym.dataset.symbol); return; }
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    const id = Number(b.dataset.id);
    const p = data.positions.find((x) => x.id === id);
    switch (b.dataset.act) {
      case 'cancel': form = null; render(); break;
      case 'close': closing = id; render(); root.querySelector('.close-form input')?.select(); break;
      case 'cancel-close': closing = null; render(); break;
      case 'breakeven':
        act(() => api(`/positions/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ stop: p.entry }) }));
        break;
      case 'delete':
        if (confirm(`¿Borrar la posición de ${p.symbol}? No queda en el diario.`)) act(() => api(`/positions/${id}`, { method: 'DELETE' }));
        break;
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
  setInterval(refresh, 60_000);

  return {
    refresh,
    // Abre el formulario con el plan del paso 5 cargado.
    openFrom(symbol, plan) {
      form = {
        symbol, side: plan.side, entry: plan.entry, stop: plan.stop, target: plan.target,
        partial: plan.partial, breakeven: plan.breakeven, shares: plan.shares, kind: plan.kind, setup_tf: plan.setup_tf, note: '',
      };
      root.hidden = false;
      render();
    },
  };
}
