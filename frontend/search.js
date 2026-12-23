// Buscador del toolbar: primero lo que ya está en las listas, después lo que encuentra Yahoo.
const KIND = { index: 'Índice', etf: 'ETF', stock: 'Acción', crypto: 'Cripto' };
const LOCAL_MAX = 6;
const DEBOUNCE_MS = 250;
// Pares de exchange que Yahoo no tiene: BTCUSDT → BTC-USD (igual que yahoo_symbol en el backend).
const EXCHANGE_PAIR = /^([A-Z0-9]{2,10})(?:[-/]?(?:USDT|USDC)|\/USD)$/;
const yahooSymbol = (s) => s.replace(EXCHANGE_PAIR, '$1-USD');

export function createSearch(form, input, list, { api, groups, onPick }) {
  let results = [];
  let active = -1;
  let timer = null;
  let controller = null;

  const isKnown = (symbol) => groups().some((g) => g.items.some((i) => i.symbol === symbol));

  function local(q) {
    const seen = new Set();
    const out = [];
    for (const g of groups()) {
      for (const i of g.items) {
        if (seen.has(i.symbol)) continue;
        if (i.symbol.toLowerCase().includes(q) || (i.name || '').toLowerCase().includes(q)) {
          seen.add(i.symbol);
          out.push({ ...i, known: true });
        }
      }
    }
    // Primero los que empiezan con lo buscado: "pe" trae PETR4 antes que PEP… o APPLE.
    out.sort((a, b) => b.symbol.toLowerCase().startsWith(q) - a.symbol.toLowerCase().startsWith(q));
    return out.slice(0, LOCAL_MAX);
  }

  function render(loading) {
    if (!results.length && !loading) {
      list.innerHTML = '<li class="empty">Sin resultados. Enter agrega el ticker tal cual.</li>';
    } else {
      let lastKnown = null;
      list.innerHTML = results.map((r, i) => {
        const head = r.known !== lastKnown ? `<li class="section">${r.known ? 'En tus listas' : 'Yahoo'}</li>` : '';
        lastKnown = r.known;
        const meta = [KIND[r.kind], r.exchange].filter(Boolean).join(' · ');
        return `${head}<li class="result ${i === active ? 'active' : ''}" data-i="${i}">
          <span class="symbol">${r.symbol}</span><span class="name">${r.name ?? ''}</span><span class="meta">${meta}</span></li>`;
      }).join('') + (loading ? '<li class="section">Buscando en Yahoo…</li>' : '');
    }
    list.hidden = false;
  }

  function close() {
    list.hidden = true;
    active = -1;
    controller?.abort();
  }

  function pick(r) {
    input.value = '';
    close();
    onPick(r.symbol, r.known);
  }

  input.addEventListener('input', () => {
    clearTimeout(timer);
    controller?.abort();
    const q = input.value.trim().toLowerCase();
    if (!q) { close(); return; }
    results = local(q);
    active = results.length ? 0 : -1;
    render(true);
    timer = setTimeout(async () => {
      controller = new AbortController();
      try {
        const found = await api(`/search?${new URLSearchParams({ q })}`, { signal: controller.signal });
        const known = new Set(results.map((r) => r.symbol));
        results = [...results, ...found.filter((r) => !known.has(r.symbol)).map((r) => ({ ...r, known: isKnown(r.symbol) }))];
        if (active < 0 && results.length) active = 0;
        render(false);
      } catch (err) {
        if (err.name === 'AbortError') return;
        render(false);
      }
    }, DEBOUNCE_MS);
  });

  input.addEventListener('keydown', (e) => {
    if (list.hidden) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      active = Math.max(-1, Math.min(results.length - 1, active + step));
      render(false);
    } else if (e.key === 'Escape') {
      close();
    }
  });

  // Enter: el resultado marcado o, si no hay, el ticker tal cual se escribió.
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const typed = yahooSymbol(input.value.trim().toUpperCase());
    if (!list.hidden && results[active]) pick(results[active]);
    else if (typed) pick({ symbol: typed, known: isKnown(typed) });
  });

  list.addEventListener('mousedown', (e) => {
    const li = e.target.closest('li.result');
    if (!li) return;
    e.preventDefault(); // que el input no pierda el foco antes del click
    pick(results[Number(li.dataset.i)]);
  });
  input.addEventListener('blur', () => setTimeout(close, 100));
}
