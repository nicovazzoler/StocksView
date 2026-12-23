"""Conteo en escala logarítmica, para 1W.

En ciclos de décadas, una onda que va de 1 a 10 y otra de 100 a 1.000 son iguales en
porcentaje y muy distintas en puntos. Contando sobre ln(precio), cada proporción de Fibonacci
pasa a medirse en porcentaje: "la 5 igual a la 1" es "la 5 sube lo mismo en % que la 1".
"""

import math
from collections.abc import Sequence

from app.models import Candle, Count, Level, Pivot

LOG_NOTE = " (en escala log)"


def log_candles(candles: Sequence[Candle]) -> list[Candle]:
    return [
        c.model_copy(
            update={
                "open": math.log(c.open),
                "high": math.log(c.high),
                "low": math.log(c.low),
                "close": math.log(c.close),
            }
        )
        for c in candles
    ]


def log_pivots(pivots: Sequence[Pivot]) -> list[Pivot]:
    return [p.model_copy(update={"price": math.log(p.price)}) for p in pivots]


def from_log(level: Level) -> Level:
    """El nivel contado sobre ln(precio), con los precios de vuelta en dólares."""
    return level.model_copy(update={"counts": [_count(c) for c in level.counts]})


def _count(count: Count) -> Count:
    def price(x: float) -> float:
        return round(math.exp(x), 4)

    waves = [w.model_copy(update={"from_": price(w.from_), "to": price(w.to)}) for w in count.waves]
    zone = count.zone and count.zone.model_copy(
        update={
            "low": price(count.zone.low),
            "high": price(count.zone.high),
            "label": count.zone.label + LOG_NOTE,
        }
    )
    invalidation = count.invalidation and count.invalidation.model_copy(
        update={"price": price(count.invalidation.price)}
    )
    return count.model_copy(update={"waves": waves, "zone": zone, "invalidation": invalidation})
