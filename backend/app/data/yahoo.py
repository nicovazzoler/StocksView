"""Velas de Yahoo Finance vía yfinance."""

from datetime import UTC, datetime

import pandas as pd
import yfinance as yf

from app.data.provider import FetchResult, ProviderError, Split
from app.models import Candle, Timeframe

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
