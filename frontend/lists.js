// Listas que se arman solas desde Yahoo (un país o el top mundial): agregar, actualizar, quitar.
const date = new Intl.DateTimeFormat('es-AR', { timeZone: 'UTC', day: '2-digit', month: '2-digit', year: '2-digit' });

export function createLists(root, button, { api, onChange, setStatus }) {
  let catalog = [];
  const busy = new Set();

  function render() {
    const rows = catalog.map((l) => {
      const state = busy.has(l.id)
        ? '<span class="when">armando…</span>'
        : l.added ? `<span class="when">${date.format(l.updated_at * 1000)}</span>` : '';
      const actions = l.added
        ? `<button type="button" data-act="add" data-id="${l.id}" title="Volver a armarla con el market cap de hoy" ${busy.has(l.id) ? 'disabled' : ''}>Actualizar</button>
           <button type="button" data-act="remove" data-id="${l.id}" class="ghost" ${busy.has(l.id) ? 'disabled' : ''}>Quitar</button>`
        : `<button type="button" data-act="add" data-id="${l.id}" ${busy.has(l.id) ? 'disabled' : ''}>Agregar</button>`;
      return `<li class="${l.added ? 'added' : ''}"><span class="name">${l.name}</span>${state}<span class="actions">${actions}</span></li>`;
    }).join('');
    root.innerHTML = `<p class="help">Cada país trae su índice, su ETF y las 10 de mayor market cap (según Yahoo).</p><ul>${rows}</ul>`;
  }

  async function refresh() {
    catalog = await api('/lists');
    render();
  }

  root.addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    const { id, act } = b.dataset;
    busy.add(id);
    render();
    try {
      const groups = await api(`/lists/${id}`, { method: act === 'add' ? 'POST' : 'DELETE' });
      onChange(groups);
    } catch (err) {
      setStatus(`<span class="warning">${err.message}</span>`);
    } finally {
      busy.delete(id);
      await refresh();
    }
  });

  button.addEventListener('click', async (e) => {
    e.stopPropagation();
    root.hidden = !root.hidden;
    if (!root.hidden) await refresh();
  });
  document.addEventListener('click', (e) => {
    if (!root.hidden && !e.composedPath().includes(root) && e.target !== button) root.hidden = true;
  });
}
