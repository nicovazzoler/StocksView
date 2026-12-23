import math

import pytest
from conftest import candle, ts
from hypothesis import given, settings
from hypothesis import strategies as st
from test_waves import path
from test_zigzag import moves, random_candles

from app.engine.mtf import DEGREES as WAVE_DEGREES
from app.engine.mtf import (
    PRICE_SLACK,
    TOLERANCE_BARS,
    YEAR,
    degree_pivots,
    frame_for,
    top_down,
    wave_in_progress,
)
from app.engine.waves import WINDOW, find_counts
from app.engine.zigzag import zigzag, zigzag_by_threshold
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


def ondas(years: int, start: str, big: int = 240) -> list[Candle]:
    """Diarias con ondas chicas de 20 días dentro de ondas grandes de `big` días."""
    t0 = ts(f"{start} 00:00")
    return [
        candle(
            t0 + i * 86_400,
            price=100 + 30 * math.sin(2 * math.pi * i / big) + 3 * math.sin(2 * math.pi * i / 20),
        )
        for i in range(years * 365)
    ]


def test_1d_agranda_el_zigzag_hasta_cubrir_el_primario():
    candles = ondas(3, "2023-01-02")
    span = WAVE_DEGREES[TF.D1].years * YEAR
    fine = zigzag(candles, 14, 2.0)
    pivots, mult = degree_pivots(candles, WAVE_DEGREES[TF.D1], 14, 2.0)

    assert candles[-1].time - fine[-WINDOW].time < span
    assert mult > 2.0
    assert candles[-1].time - pivots[-WINDOW].time >= span


def test_1w_mira_toda_la_historia():
    # Ondas grandes de 3 años: en 12 años entran en la ventana de 20 pivotes.
    candles = ondas(12, "2014-01-02", big=3 * 365)
    pivots, mult = degree_pivots(candles, WAVE_DEGREES[TF.W1], 14, 2.0)
    assert len(pivots) <= WAVE_DEGREES[TF.W1].window
    assert len(zigzag(candles, 14, 2.0)) > WAVE_DEGREES[TF.W1].window


def test_si_no_hay_grado_mayor_no_sigue_agrandando():
    # Ondas grandes de 240 días: de 4×ATR en adelante el zigzag casi no pierde pivotes.
    candles = ondas(12, "2014-01-02")
    assert degree_pivots(candles, WAVE_DEGREES[TF.W1], 14, 2.0)[1] == 4.0


def test_con_poca_historia_el_zigzag_queda_como_se_pidio():
    start = ts("2026-01-02 00:00")
    candles = [candle(start + i * 86_400, price=100 + (i % 9)) for i in range(60)]
    assert degree_pivots(candles, WAVE_DEGREES[TF.D1], 14, 2.0)[1] == 2.0


def test_1w_cuenta_en_escala_log():
    # Impulso que va por la 5, armado en ln(precio): 2 = 55% de la 1, 3 = 161,8%, 4 = 30%.
    logs = (0, 1, 0.45, 0.45 + 1.618, 0.45 + 1.618 * 0.7)
    candles = [
        c.model_copy(update={"time": c.time * 168})  # velas semanales
        # Un tramo de bajada antes, para que el ATR ya tenga valor en el inicio de la 1.
        for c in path(*(10 * math.exp(x) for x in (0.4, *logs)), steps=20)
    ]

    level = top_down({TF.W1: candles})[TF.W1][1]

    best = level.counts[0]
    assert (best.type, best.direction, best.current) == ("impulse", "up", "wave_5")
    # La 5 de 61,8–100% de la 1 en porcentaje, desde el final de la 4. En puntos daría 59–66.
    end4 = 10 * math.exp(logs[4])
    assert best.zone.low == pytest.approx(end4 * math.exp(0.618), rel=1e-3)
    assert best.zone.high == pytest.approx(end4 * math.e, rel=1e-3)
    assert best.zone.label.endswith("(en escala log)")
    assert best.waves[0].from_ == pytest.approx(10, rel=1e-3)
    assert best.invalidation.price == pytest.approx(10 * math.e, rel=1e-3)  # final de la 1
