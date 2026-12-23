// Gráfico de velas o bastones con volumen, medias de 20 y 50, zigzag y conteo, sobre Lightweight Charts.
import {
  BarSeries,
  CandlestickSeries,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  PriceScaleMode,
  createChart,
  createSeriesMarkers,
} from './vendor/lightweight-charts.standalone.production.mjs';
import { createCount, createZigzag } from './overlays.js';

const UP = '#22ab94';
const DOWN = '#f23645';
const MA20 = '#2962ff';
const MA50 = '#ff9800';
const TRIGGER = '#0097a7';
const MARK = '#f5a623';
const ENTRY = '#2962ff';
const MINE = '#7e57c2';
// A cuántos píxeles de un pivote cuenta un toque como "sobre el pivote".
const HIT_PX = 14;
const INTRADAY = new Set(['4h', '1h', '15m', '5m']);

const price = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const volume = new Intl.NumberFormat('es-AR', { notation: 'compact', maximumFractionDigits: 1 });
const dayFmt = new Intl.DateTimeFormat('es-AR', { timeZone: 'UTC', weekday: 'short', day: '2-digit', month: 'short', year: '2-digit' });
const timeFmt = new Intl.DateTimeFormat('es-AR', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hour12: false });

function sma(candles, length) {
  const out = [];
  let sum = 0;
  for (let i = 0; i < candles.length; i++) {
    sum += candles[i].close;
    if (i >= length) sum -= candles[i - length].close;
    if (i >= length - 1) out.push({ time: candles[i].time, value: sum / length });
  }
  return out;
}

export function createViewer(container, legend) {
  let tf = '1D';
  let symbol = '';
  let candles = [];
  let style = 'candles';

  const chart = createChart(container, {
    autoSize: true,
    layout: {
      background: { color: '#ffffff' },
      textColor: '#131722',
      fontSize: 12,
      panes: { separatorColor: '#e0e3eb', enableResize: true },
      attributionLogo: true,
    },
    grid: {
      vertLines: { visible: false },
      horzLines: { color: '#d6d9e0' },
    },
    crosshair: {
      mode: CrosshairMode.Normal,
      vertLine: { style: LineStyle.Dashed, color: '#9598a1', labelBackgroundColor: '#131722' },
      horzLine: { style: LineStyle.Dashed, color: '#9598a1', labelBackgroundColor: '#131722' },
    },
    rightPriceScale: { borderVisible: false },
    timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false, rightOffset: 5 },
    localization: {
      locale: 'es-AR',
      timeFormatter: (t) => (INTRADAY.has(tf) ? `${dayFmt.format(t * 1000)} ${timeFmt.format(t * 1000)}` : dayFmt.format(t * 1000)),
    },
  });

  // Formato por serie y no global: si no, la escala del volumen sale con decimales de precio.
  const priceFormat = { type: 'custom', minMove: 0.01, formatter: (p) => price.format(p) };
  const colors = { upColor: UP, downColor: DOWN, priceLineStyle: LineStyle.Dotted, priceFormat };
  const series = {
    candles: chart.addSeries(CandlestickSeries, {
      ...colors, borderVisible: false, wickUpColor: UP, wickDownColor: DOWN,
    }),
    bars: chart.addSeries(BarSeries, { ...colors, thinBars: false, visible: false }),
  };
  const lineOpts = { lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat };
  const ma20 = chart.addSeries(LineSeries, { ...lineOpts, color: MA20 });
  const ma50 = chart.addSeries(LineSeries, { ...lineOpts, color: MA50 });
  const vol = chart.addSeries(HistogramSeries, {
    priceFormat: { type: 'custom', minMove: 1, formatter: (v) => volume.format(v) },
    priceLineVisible: false, lastValueVisible: false,
  }, 1);
  chart.panes()[1].setStretchFactor(0.22);
  const zigzag = createZigzag(chart, priceFormat);
  const count = createCount(chart, priceFormat);
  let triggerLines = [];
  let planLines = [];
  let positionLines = [];
  let zigzagLabel = '';
  let pivots = [];
  const markers = [createSeriesMarkers(series.candles, []), createSeriesMarkers(series.bars, [])];
  let clickHandler = null;

  function nearestPivot(point) {
    let best = null;
    let bestDist = HIT_PX;
    for (const p of pivots) {
      const x = chart.timeScale().timeToCoordinate(p.time);
      const y = series.candles.priceToCoordinate(p.price);
      if (x == null || y == null) continue;
      const dist = Math.hypot(x - point.x, y - point.y);
      if (dist < bestDist) { best = p; bestDist = dist; }
    }
    return best;
  }

  // Toques sobre el gráfico con eventos del navegador y no con subscribeClick: la librería
  // descarta un segundo clic en otro lugar dentro de medio segundo (lo toma como arrastre).
  let down = null;
  container.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY }; });
  container.addEventListener('pointerup', (e) => {
    if (!clickHandler || !down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
    const rect = container.getBoundingClientRect();
    const point = { x: e.clientX - rect.left, y: e.clientY - rect.top };
    if (point.y > chart.panes()[0].getHeight()) return; // el volumen no se edita
    const time = chart.timeScale().coordinateToTime(point.x);
    clickHandler({ time: time ?? null, pivot: nearestPivot(point) });
  });

  function renderLegend(bar, i) {
    if (!bar) { legend.innerHTML = ''; return; }
    const dir = bar.close >= bar.open ? 'up' : 'down';
    const cell = (label, v) => `<span class="pair"><span class="label">${label}</span><span class="value ${dir}">${price.format(v)}</span></span>`;
    const maAt = (data) => data.find((d) => d.time === bar.time)?.value;
    const m20 = maAt(ma20Data);
    const m50 = maAt(ma50Data);
    legend.innerHTML = `
      <div><span class="title">${symbol} · ${tf}</span>${cell('A', bar.open)}${cell('Máx', bar.high)}${cell('Mín', bar.low)}${cell('C', bar.close)}<span class="pair"><span class="label">Vol</span><span class="value">${volume.format(candles[i]?.volume ?? 0)}</span></span></div>
      <div><span class="ma20">Media 20${m20 ? ` ${price.format(m20)}` : ''}</span><span class="ma50">Media 50${m50 ? ` ${price.format(m50)}` : ''}</span>${zigzagLabel ? `<span class="zz">${zigzagLabel}</span>` : ''}</div>`;
  }

  let ma20Data = [];
  let ma50Data = [];
  let ohlc = [];

  chart.subscribeCrosshairMove((param) => {
    if (!param.time) { renderLegend(ohlc.at(-1), ohlc.length - 1); return; }
    const i = ohlc.findIndex((c) => c.time === param.time);
    renderLegend(ohlc[i], i);
  });

  // En 5m: el último máximo y mínimo menor, que son el gatillo del paso 4. Van en las dos
  // series de precio porque solo una está visible (velas o bastones).
  function setTrigger(trigger) {
    for (const [s, line] of triggerLines) s.removePriceLine(line);
    triggerLines = [];
    if (!trigger) return;
    for (const [pivot, title] of [[trigger.high, 'Máx. menor'], [trigger.low, 'Mín. menor']]) {
      if (!pivot) continue;
      for (const s of [series.candles, series.bars]) {
        const line = s.createPriceLine({
          price: pivot.price, color: TRIGGER, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title,
        });
        triggerLines.push([s, line]);
      }
    }
  }

  // Paso 5: entrada, stop y objetivo del setup. Son precios, así que se ven en cualquier
  // temporalidad.
  function setPlan(plan) {
    for (const [s, line] of planLines) s.removePriceLine(line);
    planLines = [];
    if (!plan) return;
    const lines = [
      [plan.entry, ENTRY, plan.triggered ? 'Entrada' : 'Entrada si rompe', LineStyle.Solid],
      [plan.stop, DOWN, 'Stop', LineStyle.Solid],
      [plan.target, UP, 'Objetivo', LineStyle.Solid],
      [plan.partial, UP, 'Parcial', LineStyle.Dashed],
    ];
    for (const [value, color, title, lineStyle] of lines) {
      if (value == null) continue;
      for (const s of [series.candles, series.bars]) {
        planLines.push([s, s.createPriceLine({ price: value, color, lineWidth: 2, lineStyle, axisLabelVisible: true, title })]);
      }
    }
  }

  // La posición abierta en este símbolo: entrada, stop (el actual) y objetivo.
  function setPosition(p) {
    for (const [s, line] of positionLines) s.removePriceLine(line);
    positionLines = [];
    if (!p) return;
    for (const [value, title] of [[p.entry, 'Mi entrada'], [p.stop, 'Mi stop'], [p.target, 'Mi objetivo']]) {
      if (value == null) continue;
      for (const s of [series.candles, series.bars]) {
        positionLines.push([s, s.createPriceLine({ price: value, color: MINE, lineWidth: 1, lineStyle: LineStyle.LargeDashed, axisLabelVisible: true, title })]);
      }
    }
  }

  return {
    setTrigger,
    setPlan,
    setPosition,

    setData(data, newSymbol, newTf) {
      const sameView = newSymbol === symbol && newTf === tf;
      symbol = newSymbol;
      tf = newTf;
      candles = data;
      // Otro gráfico: los pivotes y el conteo del anterior no sirven hasta el análisis nuevo.
      if (!sameView) {
        // 1W abarca décadas: en escala lineal, los primeros ciclos quedan aplastados contra el piso.
        chart.priceScale('right').applyOptions({
          mode: tf === '1W' ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
        });
        zigzag.clear();
        count.setCount(null);
        setTrigger(null);
        pivots = [];
      }
      // Los tiempos van tal cual: Lightweight Charts los dibuja en UTC.
      ohlc = data.map((c) => ({ time: c.time, open: c.open, high: c.high, low: c.low, close: c.close }));
      series.candles.setData(ohlc);
      series.bars.setData(ohlc);
      ma20Data = sma(ohlc, 20);
      ma50Data = sma(ohlc, 50);
      ma20.setData(ma20Data);
      ma50.setData(ma50Data);
      vol.setData(ohlc.map((c, i) => ({
        time: c.time,
        value: data[i].volume,
        color: c.close >= c.open ? 'rgba(34, 171, 148, 0.3)' : 'rgba(242, 54, 69, 0.3)',
      })));
      // Al cambiar de acción o temporalidad, las últimas velas que entran cómodas (~8 px cada una).
      if (!sameView && ohlc.length) {
        const visible = Math.max(40, Math.min(150, Math.round(container.clientWidth / 8)));
        chart.timeScale().setVisibleLogicalRange({ from: ohlc.length - visible, to: ohlc.length + 5 });
      }
      renderLegend(ohlc.at(-1), ohlc.length - 1);
    },

    setPivots(newPivots, label) {
      pivots = newPivots;
      zigzag.setPivots(pivots);
      zigzagLabel = label;
      renderLegend(ohlc.at(-1), ohlc.length - 1);
    },

    setZigzagVisible(visible, label) {
      zigzag.setVisible(visible);
      zigzagLabel = visible ? label : '';
      renderLegend(ohlc.at(-1), ohlc.length - 1);
    },

    setCount(selected) {
      count.setCount(selected);
    },

    // Si el conteo arranca antes de lo que se ve (en 1W puede ser hace décadas), abre la
    // vista hasta su inicio, con un poco de aire a los costados.
    showCount(selected) {
      const ts = chart.timeScale();
      const range = ts.getVisibleRange();
      if (!selected || !range || !ohlc.length) return;
      const start = selected.waves[0].start;
      if (start >= range.from) return;
      // Por índice de vela: setVisibleRange se aplica recién en el cuadro siguiente.
      const first = Math.max(0, ohlc.findIndex((c) => c.time >= start));
      const pad = (ohlc.length - first) * 0.04;
      ts.setVisibleLogicalRange({ from: first - pad, to: ohlc.length - 1 + pad });
    },

    setCountVisible(visible) {
      count.setVisible(visible);
      if (!visible) count.setCount(null);
    },

    onClick(handler) {
      clickHandler = handler;
    },

    // En modo edición el cursor pasa a cruz y no se arrastra el gráfico con un toque corto.
    setEditing(editing) {
      container.classList.toggle('editing', editing);
    },

    // Pivotes elegidos mientras se edita: un círculo con su etiqueta arriba o abajo de la vela.
    setMarks(points) {
      const list = points.map((p) => ({
        time: p.time,
        position: p.kind === 'high' ? 'aboveBar' : 'belowBar',
        shape: 'circle',
        color: MARK,
        text: p.text,
        size: 1.2,
      }));
      for (const m of markers) m.setMarkers(list);
    },

    setStyle(newStyle) {
      style = newStyle;
      series.candles.applyOptions({ visible: style === 'candles' });
      series.bars.applyOptions({ visible: style === 'bars' });
    },
  };
}
