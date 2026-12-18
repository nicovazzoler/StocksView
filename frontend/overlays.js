// Dibujos sobre las velas que vienen del motor: por ahora, el zigzag.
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
