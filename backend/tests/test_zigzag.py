from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.zigzag import zigzag, zigzag_by_threshold
from app.models import Candle


def bar(high: float, low: float) -> Candle:
    mid = (high + low) / 2
    return Candle(time=0, open=mid, high=high, low=low, close=mid, volume=0)


def bars(*pairs: tuple[float, float]) -> list[Candle]:
    return [bar(h, lo).model_copy(update={"time": i * 60}) for i, (h, lo) in enumerate(pairs)]


def summary(pivots):
    return [(p.index, p.kind, p.price, p.confirmed) for p in pivots]


def test_pivotes_conocidos_con_umbral_fijo():
    candles = bars(
        (101, 99),  # 0: arranque
        (104, 102),  # 1: sube 5 desde el mínimo 99 → el 99 es pivote
        (108, 106),  # 2: máximo
        (106, 104),  # 3: baja 4, no alcanza
        (102, 100),  # 4: baja 8 desde 108 → el 108 es pivote
        (99, 97),  # 5: mínimo
        (101, 99),  # 6: sube 4, no alcanza
        (103, 101),  # 7: sube 6 desde 97 → el 97 es pivote; 103 queda provisorio
    )
    pivots = zigzag_by_threshold(candles, [5.0] * len(candles))
    assert summary(pivots) == [
        (0, "low", 99, True),
        (2, "high", 108, True),
        (5, "low", 97, True),
        (7, "high", 103, False),
    ]
    assert pivots[1].time == 120


def test_la_vela_que_estira_el_extremo_no_lo_confirma():
    candles = bars((101, 99), (106, 104), (110, 100))
    # La vela 2 hace un máximo nuevo y también baja 10: solo estira el máximo.
    pivots = zigzag_by_threshold(candles, [5.0] * 3)
    assert summary(pivots) == [(0, "low", 99, True), (2, "high", 110, False)]


def test_sin_umbral_no_hay_pivotes():
    candles = bars((101, 99), (110, 90))
    assert zigzag_by_threshold(candles, [None, None]) == []
    assert zigzag(candles, atr_len=14) == []


# Series al azar: cada vela arranca donde cerró la anterior y se mueve un poco.
moves = st.lists(
    st.tuples(
        st.floats(-3, 3, allow_nan=False),
        st.floats(0.1, 2, allow_nan=False),
        st.floats(0.1, 2, allow_nan=False),
    ),
    min_size=20,
    max_size=200,
)


def random_candles(steps) -> list[Candle]:
    price, out = 100.0, []
    for i, (move, up, down) in enumerate(steps):
        close = max(1.0, price + move)
        high = max(price, close) + up
        low = max(0.5, min(price, close) - down)
        out.append(Candle(time=i * 60, open=price, high=high, low=low, close=close, volume=0))
        price = close
    return out


def check_shape(candles, pivots):
    for a, b in zip(pivots, pivots[1:], strict=False):
        assert a.kind != b.kind, "los pivotes alternan máximo y mínimo"
        assert a.index < b.index
    for p in pivots:
        c = candles[p.index]
        assert p.price == (c.high if p.kind == "high" else c.low)
    assert all(p.confirmed for p in pivots[:-1])
    if pivots:
        assert not pivots[-1].confirmed


@settings(max_examples=300)
@given(moves, st.floats(0.5, 6))
def test_forma_del_zigzag(steps, mult):
    candles = random_candles(steps)
    check_shape(candles, zigzag(candles, 14, mult))


@settings(max_examples=300)
@given(moves, st.floats(1.01, 5))
def test_cada_pivote_es_el_extremo_de_su_tramo(steps, factor):
    # Vale si ninguna vela sola cubre el umbral. Una vela más grande puede estirar un
    # extremo y a la vez pasar el pivote anterior, y el zigzag no la parte en dos.
    candles = random_candles(steps)
    threshold = factor * max(c.high - c.low for c in candles)
    pivots = zigzag_by_threshold(candles, [threshold] * len(candles))
    check_shape(candles, pivots)
    for prev, p, nxt in zip(pivots, pivots[1:], pivots[2:], strict=False):
        span = candles[prev.index : nxt.index + 1]
        if p.kind == "high":
            assert p.price == max(c.high for c in span)
        else:
            assert p.price == min(c.low for c in span)


@settings(max_examples=500)
@given(moves, st.floats(0.5, 4), st.floats(0.1, 4))
def test_mas_multiplicador_nunca_da_mas_pivotes(steps, low_mult, extra):
    candles = random_candles(steps)
    assert len(zigzag(candles, 14, low_mult + extra)) <= len(zigzag(candles, 14, low_mult))
