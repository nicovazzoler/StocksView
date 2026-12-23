"""Decide cuándo pedirle velas a Yahoo y cuándo alcanza con la base."""

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.data.cache import CandleCache
from app.data.markets import market_for
from app.data.provider import CandleProvider, ProviderError
from app.data.resample import resample_4h
from app.models import Candle, Timeframe
from app.timing import record_yahoo

log = logging.getLogger("stocksview.data")

# Margen después del cierre para que Yahoo termine de publicar la última vela.
CLOSE_GRACE = timedelta(minutes=15)
# Al refrescar se vuelve a pedir un poco antes de la última vela guardada,
# para completar huecos y cerrar la vela que estaba en curso.
OVERLAP_DAYS = 5
# Primera carga de 1D y 1W: alcanza y sobra para contar ciclos.
DAILY_HISTORY_YEARS = 30


@dataclass
class CandlesResult:
    candles: list[Candle]
    source: str  # "cache" o "yahoo"
    last_fetch: int | None
    warning: str | None = None
    # Se devolvió lo guardado y Yahoo se está consultando por detrás.
    refreshing: bool = False


class CandleService:
    def __init__(
        self,
        cache: CandleCache,
        provider: CandleProvider,
        clock: Callable[[], float] = time.time,
        run_later: Callable[[Callable[[], None]], object] | None = None,
    ):
        self.cache = cache
        self.provider = provider
        self.clock = clock
        # Dos hilos: alcanza para el gráfico y el semáforo sin que Yahoo nos tome por un bot.
        self.run_later = run_later or ThreadPoolExecutor(2, thread_name_prefix="yahoo").submit
        self._guard = threading.Lock()
        self._locks: dict[tuple[str, Timeframe], threading.Lock] = {}
        self._pending: set[tuple[str, Timeframe]] = set()

    def get(
        self,
        symbol: str,
        tf: Timeframe,
        start: int | None = None,
        end: int | None = None,
        limit: int | None = None,
        force: bool = False,
        wait: bool = True,
    ) -> CandlesResult:
        """Velas de la base, pidiéndole antes a Yahoo lo que falte.

        Con `wait=False`, si ya hay velas guardadas se devuelven sin esperar a Yahoo y el
        pedido sigue por detrás: cambiar de gráfico no queda colgado de un Yahoo lento.
        """
        # La 4h no existe en Yahoo: se guarda la 1h y se arma al leer.
        base_tf = Timeframe.H1 if tf is Timeframe.H4 else tf
        source, warning, refreshing = "cache", None, False
        saved = self.cache.last_time(symbol, base_tf) is not None
        if saved and not wait and not force:
            refreshing = self._refresh_later(symbol, base_tf)
            attempt = self.cache.last_attempt(symbol, base_tf)
            if attempt and not attempt.ok and not refreshing:
                warning = attempt.error
        else:
            try:
                if self.refresh(symbol, base_tf, force=force):
                    source = "yahoo"
            except ProviderError as exc:
                warning = str(exc)

        if tf is Timeframe.H4:
            # El límite se aplica después de agrupar: 4 velas de 1h por cada 4h, con margen.
            base_limit = limit * 4 + 8 if limit else None
            hourly = self.cache.get(symbol, base_tf, start, end, base_limit)
            candles = resample_4h(hourly, market_for(symbol))
            if limit:
                candles = candles[-limit:]
        else:
            candles = self.cache.get(symbol, base_tf, start, end, limit)

        if not candles and warning:
            raise ProviderError(warning)
        last = self.cache.last_success(symbol, base_tf)
        return CandlesResult(candles, source, last, warning, refreshing)

    def refreshing(self, symbol: str) -> bool:
        """Si queda algún pedido a Yahoo de este símbolo en camino."""
        with self._guard:
            return any(s == symbol for s, _ in self._pending)

    def _refresh_later(self, symbol: str, tf: Timeframe) -> bool:
        """Encola el pedido a Yahoo si hace falta. Devuelve True si hay uno en camino."""
        key = (symbol, tf)
        now = datetime.fromtimestamp(self.clock(), UTC)
        with self._guard:
            if key in self._pending:
                return True
            if not self._is_stale(symbol, tf, now):
                return False
            self._pending.add(key)

        def run() -> None:
            try:
                self.refresh(symbol, tf)
            except ProviderError:
                pass  # ya quedó en fetch_log y en el log
            finally:
                with self._guard:
                    self._pending.discard(key)

        self.run_later(run)
        return True

    def refresh(self, symbol: str, tf: Timeframe, force: bool = False) -> bool:
        """Pide a Yahoo si hace falta. Devuelve True si pidió."""
        with self._guard:
            lock = self._locks.setdefault((symbol, tf), threading.Lock())
        # Si otro pedido ya está trayendo esta serie, se espera a que termine y, como
        # quedó al día, no se repite.
        with lock:
            return self._refresh(symbol, tf, force)

    def _refresh(self, symbol: str, tf: Timeframe, force: bool) -> bool:
        now = datetime.fromtimestamp(self.clock(), UTC)
        last_time = self.cache.last_time(symbol, tf)
        if last_time is not None and not force and not self._is_stale(symbol, tf, now):
            log.info("%s %s: de la base", symbol, tf)
            return False

        start = self._fetch_start(tf, now, last_time)
        stamp = int(now.timestamp())
        started = time.perf_counter()
        try:
            result = self.provider.fetch(symbol, tf, start)
        except ProviderError as exc:
            record_yahoo(time.perf_counter() - started)
            self.cache.log_fetch(symbol, tf, stamp, int(start.timestamp()), 0, str(exc))
            log.warning("%s %s: %s", symbol, tf, exc)
            raise

        record_yahoo(time.perf_counter() - started)
        for split in result.splits:
            if self.cache.apply_split(symbol, split):
                log.info("%s: split %s aplicado a las velas guardadas", symbol, split.ratio)
        rows = self.cache.upsert(symbol, tf, result.candles, stamp)
        self.cache.log_fetch(symbol, tf, stamp, int(start.timestamp()), rows, None)
        log.info("%s %s: de Yahoo, %d velas", symbol, tf, rows)
        return True

    def _is_stale(self, symbol: str, tf: Timeframe, now: datetime) -> bool:
        attempt = self.cache.last_attempt(symbol, tf)
        if attempt is None:
            return True
        last = datetime.fromtimestamp(attempt.requested_at, UTC)
        market = market_for(symbol)
        # Como mucho un pedido cada refresh_seconds, también si el último falló:
        # si Yahoo bloquea, no se insiste en cada recarga.
        if now - last < timedelta(seconds=tf.spec.refresh_seconds):
            return False
        if market.is_open(now):
            return True
        # Cerrado: se pide hasta tener un pedido posterior al cierre, que trae la vela final.
        return last < market.last_close(now) + CLOSE_GRACE

    def _fetch_start(self, tf: Timeframe, now: datetime, last_time: int | None) -> datetime:
        lookback = tf.spec.max_lookback_days
        oldest = (
            now - timedelta(days=lookback)
            if lookback
            else now - timedelta(days=365 * DAILY_HISTORY_YEARS)
        )
        if last_time is None:
            return oldest
        return max(oldest, datetime.fromtimestamp(last_time, UTC) - timedelta(days=OVERLAP_DAYS))
