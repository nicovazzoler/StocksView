// Panel del costado: el semáforo del método de 5 pasos y los mejores conteos del gráfico.
// Tocás un conteo y se dibuja.
const price = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const score = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat('es-AR', { style: 'percent', maximumFractionDigits: 1 });

const NAMES = {
  'impulse-up': 'Impulso alcista',
  'impulse-down': 'Impulso bajista',
  'abc-up': 'ABC alcista',
  'abc-down': 'ABC bajista',
};
const WHERE = {
  wave_2: 'en la 2',
  wave_3: 'en la 3',
  wave_4: 'en la 4',
  wave_5: 'en la 5',
  after_5: 'terminó la 5',
  wave_B: 'en la B',
  wave_C: 'en la C',
  after_C: 'terminó la C',
};
const SIDES = { long: 'largos', short: 'cortos' };
const STATUS_HELP = {
  ok: 'Sí', wait: 'Todavía no', no: 'No', skipped: 'No se mira: cortó antes', pending: 'Pendiente',
};
const usd = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 0 });
const qty = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 2 });
const qtySmall = new Intl.NumberFormat('es-AR', { maximumSignificantDigits: 4 });
const SETUPS = { wave_3: 'Setup de onda 3', wave_5: 'Setup de onda 5', abc_end: 'Fin de la corrección' };
const SCORE_HELP = 'Qué tan cerca caen sus proporciones de las guías de Elliott, de 0 a 1. No es una probabilidad.';

export const countTitle = (c) => `${NAMES[`${c.type}-${c.direction}`]} · ${WHERE[c.current]}`;

export function createPanel(root, { onSelect, onOpenPosition }) {
  let counts = [];
  let selected = null;
  let context = {};
  let method = null;
  let summary = null;
  let manualId = null;

  root.addEventListener('click', (e) => {
    if (e.target.closest('[data-act="open-position"]')) {
      e.stopPropagation(); // que el clic no cierre el diario que se abre
      onOpenPosition?.(method.plan);
      return;
    }
    if (e.target.closest('.panel-head')) {
      root.parentElement.classList.toggle('collapsed');
      return;
    }
    const item = e.target.closest('[data-id]');
    if (!item) return;
    selected = item.dataset.id;
    render();
    onSelect(counts.find((c) => c.id === selected) ?? null);
  });

  function guideRows(c) {
    return c.guides.map((g) => `<tr><td>${g.name}</td><td>${percent.format(g.ratio)}</td><td class="ideal">${g.ideal}</td>
      <td><span class="meter" title="${score.format(g.score)}"><span style="width:${Math.round(g.score * 100)}%"></span></span></td></tr>`).join('');
  }

  // Dónde estoy parado: la cadena, las distancias, qué falta y otras lecturas posibles.
  function renderSummary() {
    if (!summary) return '';
    const list = (items, cls) => (items.length ? `<ul class="${cls}">${items.map((t) => `<li>${t}</li>`).join('')}</ul>` : '');
    return `<section class="summary-box">
      <p class="headline">${summary.headline}</p>
      ${list(summary.chain, 'chain')}
      ${list(summary.distances, 'distances')}
      <p class="next"><span class="key">Qué falta</span> ${summary.next}</p>
      ${summary.doubts.length ? `<p class="doubts-title">Otras lecturas</p>${list(summary.doubts, 'doubts')}` : ''}
    </section>`;
  }

  function renderMethod() {
    if (!method) return '';
    const side = method.side ? `solo ${SIDES[method.side]}` : 'no opero';
    const steps = method.steps.map((s) => `<li class="step ${s.status}" title="${STATUS_HELP[s.status]}">
      <span class="dot"></span><span class="name">${s.number}. ${s.name}</span>
      <div class="detail">${s.detail}</div></li>`).join('');
    return `<section class="method"><h3>Método <span class="side">${side}</span></h3><ol class="steps">${steps}</ol>${renderPlan()}</section>`;
  }

  // Paso 5: entrada, stop, objetivo y tamaño. Aparece desde que el precio está en la zona.
  function renderPlan() {
    const p = method.plan;
    if (!p) return '';
    const ok = method.steps.every((s) => s.status === 'ok');
    const rows = [
      [p.triggered ? 'Entrada' : 'Entrada si rompe', price.format(p.entry)],
      ['Stop', `<span class="invalid">${price.format(p.stop)}</span> · ${p.stop_rule}`],
      ['Objetivo', `${price.format(p.target)} · ${p.target_rule}`],
      p.partial != null ? ['Parcial', `${price.format(p.partial)} · la mitad, en 100% de la 1`] : null,
      p.breakeven != null ? ['Mover stop', `a la entrada al pasar ${price.format(p.breakeven)}`] : null,
      ['Paga', `${score.format(p.reward_risk)} veces el riesgo`],
      ['Tamaño', `${(p.shares < 1 ? qtySmall : qty).format(p.shares)} ${p.units} · ${usd.format(p.notional)} USD · arriesga ${usd.format(p.risk_usd)} USD`],
    ].filter(Boolean).map(([k, v]) => `<tr><td class="key">${k}</td><td>${v}</td></tr>`).join('');
    const title = ok ? `Oportunidad de ${p.side === 'long' ? 'compra' : 'venta'}` : 'Si se dan los pasos';
    return `<div class="plan ${ok ? 'go' : ''}"><div class="plan-title">${title} <span class="setup">${SETUPS[p.kind]} (${p.setup_tf})</span></div><table>${rows}</table>
      <button type="button" class="open-position" data-act="open-position">Abrí esta posición</button></div>`;
  }

  // Para 4h, 1h y 15m: en qué onda de la temporalidad de arriba se está contando.
  function renderContext() {
    const { parent, parent_tf: tf } = context;
    return parent ? `<div class="context">Dentro de <b>${countTitle(parent)}</b> de ${tf}</div>` : '';
  }

  function render() {
    const current = counts.find((c) => c.id === selected);
    const failed = method?.steps.find((s) => s.status !== 'ok');
    const go = method && !failed && method.plan;
    const summary = failed
      ? `${failed.number}. ${failed.name}: ${STATUS_HELP[failed.status].toLowerCase()}`
      : go ? `Oportunidad de ${method.plan.side === 'long' ? 'compra' : 'venta'}` : (current ? countTitle(current) : '');
    const head = `<button class="panel-head" type="button">Análisis<span class="summary">${summary}</span><span class="chevron">▾</span></button>`;
    const top = `${head}<div class="panel-body">${renderSummary()}${renderMethod()}<h3>Conteos</h3>${renderContext()}`;
    if (!counts.length) {
      const empty = context.note ?? 'Sin conteos que cumplan las reglas con este zigzag. Probá otro multiplicador del ATR.';
      root.innerHTML = `${top}<p class="empty">${empty}</p></div>`;
      return;
    }
    const items = counts.map((c) => {
      const active = c.id === selected;
      const lines = [
        c.manual && !c.rules_ok ? `<div class="meta broken">Rompe una regla: ${c.broken_rule}.</div>` : '',
        c.zone ? `<div class="meta"><span class="key">Zona</span> ${price.format(c.zone.low)} – ${price.format(c.zone.high)}</div>` : '',
        c.invalidation
          ? `<div class="meta"><span class="key">Invalida</span> <span class="invalid">${price.format(c.invalidation.price)}</span></div>`
          : '<div class="meta"><span class="key">Invalida</span> sin regla: la estructura terminó</div>',
      ];
      const detail = active ? `
        ${c.zone ? `<div class="note">${c.zone.label}</div>` : ''}
        ${c.invalidation ? `<div class="note">Si cruza ${price.format(c.invalidation.price)}: ${c.invalidation.rule}.</div>` : ''}
        <table class="guides">${guideRows(c)}</table>` : '';
      return `<li><button type="button" data-id="${c.id}" class="${active ? 'active' : ''}">
        <div class="row"><span class="name">${countTitle(c)}${c.manual ? ' <span class="badge">a mano</span>' : ''}</span><span class="score" title="${SCORE_HELP}">${score.format(c.score)}</span></div>
        ${lines.join('')}${detail}</button></li>`;
    }).join('');
    root.innerHTML = `${top}<ol class="counts">${items}</ol></div>`;
  }

  return {
    // Conserva el elegido si sigue en la lista nueva; si no, elige el mejor. Un conteo
    // recién marcado a mano se elige solo.
    // `ctx` trae parent, parent_tf, fit y note de /api/analysis.
    setCounts(newCounts, ctx = {}) {
      counts = newCounts;
      context = ctx;
      const manual = counts.find((c) => c.manual);
      if (manual && manual.id !== manualId) selected = manual.id;
      manualId = manual?.id ?? null;
      if (!counts.some((c) => c.id === selected)) selected = counts[0]?.id ?? null;
      render();
      return counts.find((c) => c.id === selected) ?? null;
    },
    setMethod(newMethod, newSummary = null) {
      method = newMethod;
      summary = newSummary;
      render();
    },
    setVisible(visible) {
      root.parentElement.hidden = !visible;
    },
  };
}
