// Edición a mano: mover pivotes, marcar el conteo punto por punto y cambiar las zonas.
// Todo se guarda en el backend por acción y temporalidad, y el análisis se recalcula.

const ZONES = [
  ['wave2', 'Fin de la 2', 'retroceso de la 1'],
  ['wave3_zone', 'Fin de la 3', 'veces la 1'],
  ['wave4', 'Fin de la 4', 'retroceso de la 3'],
  ['wave5', 'Fin de la 5', 'veces la 1'],
  ['correction_zone', 'Corrección tras la 5', 'retroceso del impulso'],
  ['wave_b', 'Fin de la B', 'retroceso de la A'],
  ['wave_c', 'Fin de la C', 'veces la A'],
];
const MAX_POINTS = { impulse: 6, abc: 4 };
const LABELS = { impulse: ['0', '1', '2', '3', '4', '5'], abc: ['0', 'A', 'B', 'C'] };
const pct = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 1 });

const empty = () => ({ moves: [], count: null, zones: {} });

export function createEditor(root, { api, viewer, onSaved, setStatus }) {
  let view = { symbol: '', tf: '' };
  let override = empty();
  let notes = [];
  let defaults = null;
  // mode: null | 'move' | 'count'. En 'move', picked es el pivote elegido; en 'count', los puntos.
  let mode = null;
  let picked = null;
  let kind = 'impulse';
  let points = [];

  // El tiempo original (del zigzag automático) de un pivote que quizás ya se movió.
  const originalTime = (time) => override.moves.find((m) => m.to_time === time)?.from_time ?? time;

  function hint() {
    if (mode === 'move') return picked ? 'Tocá la vela a la que va el pivote.' : 'Tocá el pivote que querés mover.';
    if (mode === 'count') {
      const next = LABELS[kind][points.length];
      return next ? `Tocá el pivote del ${next}.` : 'Listo: guardalo.';
    }
    return '';
  }

  function marks() {
    if (mode === 'move' && picked) return [{ ...picked, text: 'mover' }];
    if (mode === 'count') return points.map((p, i) => ({ ...p, text: LABELS[kind][i] }));
    return [];
  }

  function render() {
    viewer.setEditing(Boolean(mode));
    viewer.setMarks(marks());
    const edited = override.moves.length || override.count || Object.keys(override.zones).length;
    const noCount = view.tf === '5m';
    const warnings = notes.map((n) => `<p class="warning">${n}</p>`).join('');
    let body;
    if (mode === 'move') {
      body = `<p class="hint">${hint()}</p><div class="actions"><button type="button" data-act="cancel">Cancelar</button></div>`;
    } else if (mode === 'count') {
      body = `<div class="segmented kind">
          <button type="button" data-kind="impulse" class="${kind === 'impulse' ? 'active' : ''}">Impulso</button>
          <button type="button" data-kind="abc" class="${kind === 'abc' ? 'active' : ''}">ABC</button></div>
        <p class="hint">${hint()}</p>
        <div class="actions">
          <button type="button" data-act="save-count" class="primary" ${points.length < 2 ? 'disabled' : ''}>Guardar conteo</button>
          <button type="button" data-act="undo" ${points.length ? '' : 'disabled'}>Deshacer punto</button>
          <button type="button" data-act="cancel">Cancelar</button></div>`;
    } else {
      body = `<div class="actions">
          <button type="button" data-act="move">Mover pivote</button>
          <button type="button" data-act="count" ${noCount ? 'disabled title="En 5m no se cuentan ondas"' : ''}>Marcar conteo</button>
          ${override.count ? '<button type="button" data-act="drop-count">Quitar conteo a mano</button>' : ''}
        </div>
        ${noCount ? '' : zonesForm()}
        ${edited ? '<button type="button" data-act="reset" class="reset">Volver al automático</button>' : ''}`;
    }
    const badge = edited ? '<span class="badge">con cambios</span>' : '';
    root.innerHTML = `<h3>A mano ${badge}</h3>${warnings}${body}`;
  }

  function zonesForm() {
    if (!defaults) return '';
    const rows = ZONES.map(([key, name, of]) => {
      const z = override.zones[key] ?? defaults[key];
      const changed = key in override.zones ? ' class="changed"' : '';
      const input = (side) => `<input type="number" step="0.1" min="0" max="500" inputmode="decimal" data-zone="${key}" data-side="${side}" value="${pct.format(z[side] * 100).replace(',', '.')}">`;
      return `<tr${changed}><td>${name}<div class="of">${of}</div></td><td>${input('low')}</td><td>–</td><td>${input('high')} %</td></tr>`;
    }).join('');
    return `<details class="zones"${Object.keys(override.zones).length ? ' open' : ''}><summary>Zonas de Fibonacci</summary>
      <table>${rows}</table>
      <div class="actions"><button type="button" data-act="save-zones">Guardar zonas</button></div></details>`;
  }

  async function save(next) {
    const params = new URLSearchParams(view);
    const isEmpty = !next.moves.length && !next.count && !Object.keys(next.zones).length;
    try {
      if (isEmpty) {
        await api(`/overrides?${params}`, { method: 'DELETE' });
      } else {
        await api(`/overrides?${params}`, {
          method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next),
        });
      }
      override = next;
      mode = null;
      picked = null;
      points = [];
      render();
      onSaved();
    } catch (err) {
      setStatus(`<span class="warning">No se pudo guardar: ${err.message}</span>`);
    }
  }

  function zonesFromForm() {
    const zones = {};
    for (const [key] of ZONES) {
      const value = (side) => Number(root.querySelector(`[data-zone="${key}"][data-side="${side}"]`).value) / 100;
      const low = value('low');
      const high = value('high');
      if (!(low > 0 && high > 0)) continue;
      const base = defaults[key];
      // Solo se guarda lo que cambió: el resto sigue a la configuración del motor.
      if (Math.abs(low - base.low) > 1e-6 || Math.abs(high - base.high) > 1e-6) zones[key] = { low, high };
    }
    return zones;
  }

  root.addEventListener('click', (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    if (button.dataset.kind) {
      kind = button.dataset.kind;
      points = points.slice(0, MAX_POINTS[kind]);
      render();
      return;
    }
    switch (button.dataset.act) {
      case 'move': mode = 'move'; picked = null; break;
      case 'count': mode = 'count'; points = []; break;
      case 'cancel': mode = null; picked = null; points = []; break;
      case 'undo': points = points.slice(0, -1); break;
      case 'save-count':
        save({ ...override, count: { type: kind, points: points.map((p) => originalTime(p.time)) } });
        return;
      case 'drop-count': save({ ...override, count: null }); return;
      case 'save-zones': save({ ...override, zones: zonesFromForm() }); return;
      case 'reset': save(empty()); return;
      default: return;
    }
    render();
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && mode) { mode = null; picked = null; points = []; render(); }
  });

  // Toques en el gráfico: `pivot` es el pivote del zigzag más cercano al toque, si hay uno.
  function onChartClick({ time, pivot }) {
    if (mode === 'move') {
      if (!picked) {
        if (pivot) picked = pivot;
      } else if (time != null && time !== picked.time) {
        const from = originalTime(picked.time);
        const moves = override.moves.filter((m) => m.from_time !== from);
        // Volver a la vela original es deshacer el movimiento.
        if (time !== from) moves.push({ from_time: from, to_time: time });
        save({ ...override, moves });
        return;
      }
    } else if (mode === 'count' && pivot) {
      const last = points.at(-1);
      if (last && (pivot.time <= last.time || pivot.kind === last.kind)) {
        setStatus('<span class="warning">El punto siguiente tiene que ser posterior y del otro lado (máximo ↔ mínimo).</span>');
        return;
      }
      if (points.length < MAX_POINTS[kind]) points.push(pivot);
    } else {
      return;
    }
    render();
  }

  return {
    onChartClick,
    async loadDefaults() {
      defaults = await api('/zones');
      render();
    },
    // Lo que trae /api/analysis del gráfico en pantalla.
    setAnalysis(data) {
      const changed = data.symbol !== view.symbol || data.tf !== view.tf;
      view = { symbol: data.symbol, tf: data.tf };
      override = data.override ?? empty();
      notes = data.edit_notes ?? [];
      if (changed) { mode = null; picked = null; points = []; }
      render();
    },
  };
}
