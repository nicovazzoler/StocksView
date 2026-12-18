import pytest

from app.engine.atr import atr, true_range
from app.models import Candle


def bar(high: float, low: float, close: float | None = None) -> Candle:
    close = (high + low) / 2 if close is None else close
    return Candle(time=0, open=close, high=high, low=low, close=close, volume=0)


def test_rango_verdadero_usa_el_cierre_anterior_si_hubo_hueco():
    # La segunda vela abre con hueco: el rango verdadero va desde el cierre anterior (100).
    candles = [bar(101, 99, close=100), bar(106, 104)]
    assert true_range(candles) == [2, 6]


def test_atr_de_wilder():
    # Rangos de 2, 4, 6 y 8 sin huecos: el primero es el promedio, después pesa 1/3.
    candles = [bar(102, 100, 101), bar(103, 99, 101), bar(104, 98, 101), bar(105, 97, 101)]
    assert true_range(candles) == [2, 4, 6, 8]
    assert atr(candles, 3) == [None, None, 4, pytest.approx(16 / 3)]


def test_sin_velas_suficientes_no_hay_atr():
    assert atr([bar(101, 99)] * 3, 14) == [None, None, None]
