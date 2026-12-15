"""Arma velas de 4h a partir de velas de 1h."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from app.data.markets import Market
from app.models import Candle

FOUR_HOURS = timedelta(hours=4)


def resample_4h(candles: Iterable[Candle], market: Market) -> list[Candle]:
    """Agrupa de a 4 horas contando desde la apertura de cada rueda, como TradingView.

    En EE. UU. quedan 9:30-13:30 y 13:30-16:00 (hora de Nueva York). Se calcula en
    la hora local del mercado, así el cambio de horario de verano no corre los
    cortes, y un día de media rueda da una sola vela.
    """
    buckets: dict[datetime, list[Candle]] = {}
    for candle in candles:
        local = datetime.fromtimestamp(candle.time, UTC).astimezone(market.tz)
        session_open = datetime.combine(local.date(), market.open, market.tz)
        index = (local - session_open) // FOUR_HOURS
        buckets.setdefault(session_open + index * FOUR_HOURS, []).append(candle)

    result = []
    for start, group in sorted(buckets.items()):
        group.sort(key=lambda c: c.time)
        result.append(
            Candle(
                time=int(start.timestamp()),
                open=group[0].open,
                high=max(c.high for c in group),
                low=min(c.low for c in group),
                close=group[-1].close,
                volume=sum(c.volume for c in group),
            )
        )
    return result
