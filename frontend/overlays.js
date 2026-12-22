// Dibujos sobre las velas que vienen del motor: el zigzag y el conteo elegido.
import { LineSeries, LineStyle } from './vendor/lightweight-charts.standalone.production.mjs';

export const ZIGZAG_COLOR = '#7e57c2';

export function createZigzag(chart, priceFormat) {
  const opts = {
    color: ZIGZAG_COLOR,
    lineWidth: 2,
    pointMarkersVisible: true,
    pointMarkersRadius: 3,
    priceLineVisible: false,
    lastValueVisible: false,
    crosshairMarkerVisible: false,
    priceFormat,
  };
  const confirmed = chart.addSeries(LineSeries, opts);
  // El último tramo va punteado: su pivote final puede moverse con la vela siguiente.
  const provisional = chart.addSeries(LineSeries, { ...opts, lineStyle: LineStyle.Dashed });

  const point = (p) => ({ time: p.time, value: p.price });

  return {
    setPivots(pivots) {
      const done = pivots.filter((p) => p.confirmed);
      const last = pivots.at(-1);
      confirmed.setData(done.map(point));
      provisional.setData(last && !last.confirmed ? [...done.slice(-1), last].map(point) : []);
    },
    clear() {
      confirmed.setData([]);
      provisional.setData([]);
    },
    setVisible(visible) {
      confirmed.applyOptions({ visible });
      provisional.applyOptions({ visible });
    },
  };
}

export const COUNT_COLOR = '#d81b60';
const INVALID_COLOR = '#f23645';

// El conteo elegido: la línea que une sus puntos, las etiquetas, la zona y la invalidación.
export function createCount(chart, priceFormat) {
  const line = chart.addSeries(LineSeries, {
    color: COUNT_COLOR,
    lineWidth: 2,
    priceLineVisible: false,
    lastValueVisible: false,
    crosshairMarkerVisible: false,
    priceFormat,
  });
  const drawing = new CountPrimitive();
  line.attachPrimitive(drawing);
  let invalidation = null;

  function clearInvalidation() {
    if (invalidation) line.removePriceLine(invalidation);
    invalidation = null;
  }

  return {
    setCount(count) {
      clearInvalidation();
      drawing.setCount(count);
      if (!count) { line.setData([]); return; }
      const first = count.waves[0];
      line.setData([{ time: first.start, value: first.from }, ...count.waves.map((w) => ({ time: w.end, value: w.to }))]);
      if (count.invalidation) {
        invalidation = line.createPriceLine({
          price: count.invalidation.price,
          color: INVALID_COLOR,
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: 'Invalida',
        });
      }
    },
    setVisible(visible) {
      line.applyOptions({ visible });
    },
  };
}

// Plugin de Lightweight Charts: dibuja la zona de Fibonacci debajo de las velas y las
// etiquetas de las ondas encima. Va pegado a la serie de la línea del conteo.
class CountPrimitive {
  constructor() {
    this.count = null;
    this.series = null;
    this.chart = null;
    this.requestUpdate = null;
    this.views = [new ZoneView(this), new LabelsView(this)];
  }

  attached({ chart, series, requestUpdate }) {
    this.chart = chart;
    this.series = series;
    this.requestUpdate = requestUpdate;
  }

  detached() {
    this.chart = this.series = this.requestUpdate = null;
  }

  setCount(count) {
    this.count = count;
    this.requestUpdate?.();
  }

  updateAllViews() {}

  paneViews() {
    return this.count ? this.views : [];
  }

  // Que la escala de precios deje ver la zona y la invalidación aunque estén lejos.
  autoscaleInfo() {
    const c = this.count;
    if (!c) return null;
    const prices = [c.zone?.low, c.zone?.high, c.invalidation?.price].filter((p) => p != null);
    if (!prices.length) return null;
    return { priceRange: { minValue: Math.min(...prices), maxValue: Math.max(...prices) } };
  }

  x(time) {
    return this.chart.timeScale().timeToCoordinate(time);
  }

  y(price) {
    return this.series.priceToCoordinate(price);
  }
}

class ZoneView {
  constructor(source) { this.source = source; }
  zOrder() { return 'bottom'; }
  renderer() {
    const { source } = this;
    return {
      draw(target) {
        const zone = source.count?.zone;
        if (!zone) return;
        target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
          const x0 = Math.max(0, source.x(zone.start) ?? 0);
          const yTop = source.y(zone.high);
          const yBottom = source.y(zone.low);
          if (yTop == null || yBottom == null || x0 >= mediaSize.width) return;
          ctx.fillStyle = 'rgba(216, 27, 96, 0.10)';
          ctx.fillRect(x0, yTop, mediaSize.width - x0, Math.max(1, yBottom - yTop));
          ctx.strokeStyle = 'rgba(216, 27, 96, 0.45)';
          ctx.lineWidth = 1;
          ctx.setLineDash([4, 3]);
          for (const y of [yTop, yBottom]) {
            ctx.beginPath();
            ctx.moveTo(x0, Math.round(y) + 0.5);
            ctx.lineTo(mediaSize.width, Math.round(y) + 0.5);
            ctx.stroke();
          }
          ctx.setLineDash([]);
          ctx.font = '11px -apple-system, BlinkMacSystemFont, "Trebuchet MS", Roboto, sans-serif';
          ctx.fillStyle = COUNT_COLOR;
          ctx.textBaseline = 'bottom';
          ctx.fillText(zone.label, x0 + 6, yTop - 3);
        });
      },
    };
  }
}

class LabelsView {
  constructor(source) { this.source = source; }
  zOrder() { return 'top'; }
  renderer() {
    const { source } = this;
    return {
      draw(target) {
        const waves = source.count?.waves;
        if (!waves) return;
        target.useMediaCoordinateSpace(({ context: ctx }) => {
          ctx.font = 'bold 13px -apple-system, BlinkMacSystemFont, "Trebuchet MS", Roboto, sans-serif';
          ctx.textAlign = 'center';
          for (const w of waves) {
            const x = source.x(w.end);
            const y = source.y(w.to);
            if (x == null || y == null) continue;
            // Un final que sube se etiqueta arriba del pivote; uno que baja, abajo.
            const top = w.to > w.from;
            const cy = top ? y - 14 : y + 14;
            ctx.beginPath();
            ctx.arc(x, cy, 9, 0, Math.PI * 2);
            ctx.fillStyle = '#ffffff';
            ctx.fill();
            ctx.lineWidth = 1.5;
            ctx.strokeStyle = COUNT_COLOR;
            ctx.stroke();
            ctx.fillStyle = COUNT_COLOR;
            ctx.textBaseline = 'middle';
            ctx.fillText(w.label, x, cy + 0.5);
          }
        });
      },
    };
  }
}
