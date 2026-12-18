"""ATR con el suavizado de Wilder, el mismo que usa TradingView."""

from collections.abc import Sequence

from app.models import Candle


def true_range(candles: Sequence[Candle]) -> list[float]:
    """Rango verdadero de cada vela. La primera no tiene cierre anterior: usa máximo − mínimo."""
    out = []
    for i, c in enumerate(candles):
        if i == 0:
            out.append(c.high - c.low)
        else:
            prev_close = candles[i - 1].close
            out.append(max(c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close)))
    return out


def atr(candles: Sequence[Candle], length: int = 14) -> list[float | None]:
    """ATR de cada vela; None hasta tener `length` velas.

    El primer valor es el promedio simple de los primeros `length` rangos, y desde ahí
    cada vela pesa 1/length: ATR = (ATR anterior × (length − 1) + TR) / length.
    """
    if length < 1:
        raise ValueError("length tiene que ser al menos 1")
    tr = true_range(candles)
    out: list[float | None] = [None] * len(tr)
    if len(tr) < length:
        return out
    value = sum(tr[:length]) / length
    out[length - 1] = value
    for i in range(length, len(tr)):
        value = (value * (length - 1) + tr[i]) / length
        out[i] = value
    return out
