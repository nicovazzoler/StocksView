"""Zigzag por ATR: marca un pivote cuando el precio se da vuelta más de mult × ATR."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.engine.atr import atr
from app.models import Candle, Pivot


@dataclass
class _Extreme:
    index: int
    price: float
    kind: Literal["high", "low"]


def zigzag(candles: Sequence[Candle], atr_len: int = 14, atr_mult: float = 2.0) -> list[Pivot]:
    """Pivotes alternados máximo/mínimo con umbral atr_mult × el ATR de cada vela."""
    if atr_mult <= 0:
        raise ValueError("atr_mult tiene que ser mayor que 0")
    thresholds = [None if a is None else atr_mult * a for a in atr(candles, atr_len)]
    return zigzag_by_threshold(candles, thresholds)


def zigzag_by_threshold(
    candles: Sequence[Candle], thresholds: Sequence[float | None]
) -> list[Pivot]:
    """Pivotes alternados máximo/mínimo. El último es provisorio (confirmed=False).

    Usa el máximo y el mínimo de cada vela, y el umbral de la vela donde el precio se
    da vuelta. Arranca en la primera vela con umbral (antes el ATR no tiene valor).

    Casos borde:
    - Una vela que estira el extremo no lo confirma en esa misma vela, aunque su otra
      punta ya esté lejos: con una sola vela no se sabe qué llegó primero.
    - Al principio no hay tendencia: el primer pivote es la punta (máximo o mínimo) de
      la que el precio se alejó primero el umbral. Si una sola vela cubre el umbral
      para los dos lados, se espera a la siguiente.
    """
    start = next((i for i, t in enumerate(thresholds) if t is not None), None)
    if start is None or start >= len(candles):
        return []

    pivots: list[Pivot] = []

    def add(extreme: _Extreme, confirmed: bool) -> None:
        pivots.append(
            Pivot(
                time=candles[extreme.index].time,
                price=extreme.price,
                kind=extreme.kind,
                index=extreme.index,
                confirmed=confirmed,
            )
        )

    hi = _Extreme(start, candles[start].high, "high")
    lo = _Extreme(start, candles[start].low, "low")
    current: _Extreme | None = None  # extremo que se viene estirando, todavía sin confirmar

    for i in range(start + 1, len(candles)):
        c = candles[i]
        threshold = thresholds[i]

        if current is None:
            if c.high > hi.price:
                hi = _Extreme(i, c.high, "high")
            if c.low < lo.price:
                lo = _Extreme(i, c.low, "low")
            from_low = hi.index == i and c.high - lo.price >= threshold
            from_high = lo.index == i and hi.price - c.low >= threshold
            if from_low and from_high:
                continue
            if from_low:
                add(lo, confirmed=True)
                current = hi
            elif from_high:
                add(hi, confirmed=True)
                current = lo
        elif current.kind == "high":
            if c.high > current.price:
                current = _Extreme(i, c.high, "high")
            elif current.price - c.low >= threshold:
                add(current, confirmed=True)
                current = _Extreme(i, c.low, "low")
        else:
            if c.low < current.price:
                current = _Extreme(i, c.low, "low")
            elif c.high - current.price >= threshold:
                add(current, confirmed=True)
                current = _Extreme(i, c.high, "high")

    if current is not None:
        add(current, confirmed=False)
    return pivots
