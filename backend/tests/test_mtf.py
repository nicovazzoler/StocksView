from hypothesis import given, settings
from hypothesis import strategies as st
from test_waves import path
from test_zigzag import moves, random_candles

from app.engine.mtf import PRICE_SLACK, TOLERANCE_BARS, frame_for, top_down, wave_in_progress
from app.engine.waves import find_counts
from app.engine.zigzag import zigzag_by_threshold
from app.models import Candle, Timeframe

TF = Timeframe


def counts(candles, threshold, **kw):
    return find_counts(candles, zigzag_by_threshold(candles, [threshold] * len(candles)), **kw)


# Impulso grande 1-2-3 y, adentro de la 4, un ABC chico: 117, 119 y 114,6.
DEGREES = path(100, 110, 104.5, 120.68, 117, 119, 114.6)


def test_el_abc_chico_encaja_en_la_4_grande():
    parent = next(c for c in counts(DEGREES, 5, top=50) if c.current == "wave_4")
    assert parent.type == "impulse" and parent.direction == "up"

    frame = frame_for(parent, TF.H4, TF.H1)
    child = counts(DEGREES, 1.5, frame=frame)[0]

    assert (child.type, child.direction, child.current) == ("abc", "down", "after_C")
    assert [w.to for w in child.waves] == [117, 119, 114.6]
    assert child.waves[0].start == parent.waves[-1].end


def test_una_4_chica_que_entra_en_la_1_grande_no_encaja():
    # La C baja a 108: pasa el final de la 1 grande (110).
    candles = path(100, 110, 104.5, 120.68, 117, 119, 108)
    parents = [c for c in counts(candles, 5, top=50) if c.current == "wave_4"]
    for parent in parents:
        frame = frame_for(parent, TF.H4, TF.H1)
        for child in counts(candles, 1.5, frame=frame, top=50):
            assert all(w.to > 110 for w in child.waves)


def aggregate(candles: list[Candle], size: int, seconds: int) -> list[Candle]:
    """Velas grandes juntando `size` chicas, como 1D sale de 4h."""
    out = []
    for i in range(0, len(candles), size):
        group = candles[i : i + size]
        out.append(
            Candle(
                time=group[0].time // seconds * seconds,
                open=group[0].open,
                high=max(c.high for c in group),
                low=min(c.low for c in group),
                close=group[-1].close,
                volume=0,
            )
        )
    return out


@settings(max_examples=200, deadline=None)
@given(moves, st.floats(1, 3))
def test_cada_conteo_cae_dentro_de_su_onda_mayor(steps, mult):
    # 4h al azar y 1D armado con sus velas: el mismo mercado en dos grados.
    h4 = [c.model_copy(update={"time": i * 14_400}) for i, c in enumerate(random_candles(steps))]
    d1 = aggregate(h4, 6, 86_400)
    chain = top_down({TF.D1: d1, TF.H4: h4}, atr_len=5, atr_mult=mult)
    level = chain[TF.H4][1]
    if level.fit != "fits":
        assert not level.counts
        return
    parent = chain[TF.D1][1].counts[0]
    assert level.parent == parent
    start = parent.waves[-1]
    moving, shapes = wave_in_progress(parent)
    for count in level.counts:
        assert (count.type, count.direction) in shapes
        first = count.waves[0]
        assert start.end - TOLERANCE_BARS * 14_400 <= first.start
        assert first.start <= start.end + 86_400 + TOLERANCE_BARS * 14_400
        prices = [first.from_] + [w.to for w in count.waves]
        slack = abs(start.to) * PRICE_SLACK
        if moving == "up":
            assert min(prices) >= start.to - slack
        else:
            assert max(prices) <= start.to + slack
