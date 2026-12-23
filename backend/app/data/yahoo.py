"""Velas de Yahoo Finance vía yfinance."""

import logging
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

import pandas as pd
import yfinance as yf

from app.data.provider import FetchResult, ProviderError, Split
from app.models import Candle, Timeframe

log = logging.getLogger("stocksview.lists")

# yfinance por defecto loguea los errores y devuelve un DataFrame vacío;
# así los levanta como excepción y se distingue "falló" de "no hay velas".
yf.config.debug.hide_exceptions = False


class YahooProvider:
    def fetch(self, symbol: str, tf: Timeframe, start: datetime) -> FetchResult:
        interval = tf.spec.yahoo_interval
        if interval is None:
            raise ValueError(f"{tf} no se pide a Yahoo")
        try:
            frame = yf.Ticker(symbol).history(
                interval=interval,
                start=start,
                # Open/High/Low/Close de Yahoo vienen ajustados por splits; los
                # dividendos solo afectan "Adj Close", que no se usa.
                auto_adjust=False,
                prepost=False,
                actions=True,
                timeout=20,
            )
        except Exception as exc:
            raise ProviderError(f"Yahoo falló con {symbol} {tf}: {exc}") from exc
        return FetchResult(
            candles=frame_to_candles(frame, intraday=tf.is_intraday),
            splits=frame_to_splits(frame),
        )


def _epoch(ts: pd.Timestamp, intraday: bool) -> int:
    if intraday:
        return int(ts.timestamp())
    # Diaria y semanal: la fecha de rueda a medianoche UTC, sin la zona del mercado.
    return int(datetime(ts.year, ts.month, ts.day, tzinfo=UTC).timestamp())


def frame_to_candles(frame: pd.DataFrame, intraday: bool) -> list[Candle]:
    if frame.empty:
        return []
    frame = frame.dropna(subset=["Open", "High", "Low", "Close"])
    return [
        Candle(
            time=_epoch(ts, intraday),
            open=float(row.Open),
            high=float(row.High),
            low=float(row.Low),
            close=float(row.Close),
            volume=float(row.Volume) if pd.notna(row.Volume) else 0.0,
        )
        for ts, row in zip(frame.index, frame.itertuples(index=False), strict=True)
    ]


def frame_to_splits(frame: pd.DataFrame) -> list[Split]:
    if frame.empty or "Stock Splits" not in frame:
        return []
    splits = frame["Stock Splits"]
    return [
        Split(time=_epoch(ts, intraday=False), ratio=float(ratio))
        for ts, ratio in splits[splits > 0].items()
    ]


class YahooLists:
    """El screener y los datos de empresa de Yahoo, para armar las listas."""

    def screen(self, region: str, size: int, offset: int = 0) -> list[dict]:
        query = yf.EquityQuery(
            "and",
            [
                yf.EquityQuery("eq", ["region", region]),
                yf.EquityQuery("gt", ["intradaymarketcap", 1e9]),
            ],
        )
        try:
            result = yf.screen(
                query, sortField="intradaymarketcap", sortAsc=False, size=size, offset=offset
            )
        except Exception as exc:
            raise ProviderError(f"El screener de Yahoo falló ({region}): {exc}") from exc
        return result.get("quotes", [])

    def details(self, symbols: Sequence[str]) -> dict[str, dict]:
        out = {}
        for symbol in symbols:
            try:
                info = yf.Ticker(symbol).info
            except Exception as exc:
                log.warning("Yahoo no dio datos de %s: %s", symbol, exc)
                continue
            out[symbol] = {
                "marketCap": info.get("marketCap"),
                "longName": info.get("longName") or info.get("shortName"),
                "country": info.get("country"),
            }
        return out

    def search(self, query: str) -> list[dict]:
        return yf.Search(query, max_results=10, news_count=0, timeout=10, raise_errors=True).quotes

    def usd_rates(self, currencies: Iterable[str]) -> dict[str, float]:
        out = {}
        for cur in currencies:
            try:
                # "JPY=X" es cuántos yenes vale un dólar.
                out[cur] = float(yf.Ticker(f"{cur}=X").fast_info["last_price"])
            except Exception as exc:
                log.warning("Yahoo no dio el dólar en %s: %s", cur, exc)
        return out
