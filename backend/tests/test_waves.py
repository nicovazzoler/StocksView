from hypothesis import given, settings
from hypothesis import strategies as st
from test_zigzag import moves, random_candles

from app.engine.fib import pct, pct_range, projection, retracement
from app.engine.waves import find_counts
from app.engine.zigzag import zigzag, zigzag_by_threshold
from app.models import Candle


def path(*points: float, steps: int = 6) -> list[Candle]:
    """Velas sin mecha que van en línea recta de un punto al siguiente."""
    prices = [points[0]]
    for a, b in zip(points, points[1:], strict=False):
        prices += [a + (b - a) * k / steps for k in range(1, steps + 1)]
    out, prev = [], prices[0]
    for i, close in enumerate(prices):
        out.append(
            Candle(
                time=i * 3600,
                open=prev,
                high=max(prev, close),
                low=min(prev, close),
                close=close,
                volume=0,
            )
        )
        prev = close
    return out


def counts_for(candles: list[Candle], top: int = 3):
    pivots = zigzag_by_threshold(candles, [2.0] * len(candles))
    return find_counts(candles, pivots, top=top)


# Impulso de libro: 2 = 55% de la 1, 3 = 161,8% de la 1, 4 = 30% de la 3, 5 = la 1.
W3 = 16.18
TEXTBOOK = (100, 110, 104.5, 104.5 + W3, 104.5 + W3 * 0.7, 104.5 + W3 * 0.7 + 10)


def test_el_impulso_de_libro_sale_primero():
    counts = counts_for(path(*TEXTBOOK))
    best = counts[0]
    assert (best.type, best.direction, best.current) == ("impulse", "up", "after_5")
    assert [w.label for w in best.waves] == ["1", "2", "3", "4", "5"]
    assert [w.to for w in best.waves] == list(TEXTBOOK[1:])
    assert best.score == 1.0
    assert all(c.score < best.score for c in counts[1:])
    assert best.invalidation is None


def test_en_la_4_marca_zona_e_invalidacion():
    candles = path(100, 110, 104.5, 120.68, 117.5)
    count = next(c for c in counts_for(candles, top=50) if c.current == "wave_4")
    assert count.type == "impulse" and count.direction == "up"
    assert count.invalidation.price == 110
    assert "rango de la 1" in count.invalidation.rule
    w3 = 120.68 - 104.5
    assert (count.zone.low, count.zone.high) == (
        round(120.68 - w3 * 0.382, 4),
        round(120.68 - w3 * 0.236, 4),
    )
    assert count.zone.start == count.waves[-1].end


def test_la_4_dentro_de_la_1_no_es_conteo():
    # La 4 baja a 108, debajo del final de la 1 (110).
    candles = path(100, 110, 104, 120, 108, 112)
    for c in counts_for(candles, top=100):
        if c.type == "impulse" and c.direction == "up" and len(c.waves) >= 4:
            assert c.waves[3].to > c.waves[0].to


def test_la_onda_en_curso_no_puede_estirar_la_anterior():
    # Después del 120 el precio hace 123: la 3 no terminó en 120.
    candles = path(100, 110, 104.5, 120, 117, 123)
    for c in counts_for(candles, top=100):
        assert not (c.current == "wave_4" and c.waves[-1].to == 120)


def test_impulso_bajista_es_el_espejo_del_alcista():
    mirrored = [200 - p for p in TEXTBOOK]
    best = counts_for(path(*mirrored))[0]
    assert (best.type, best.direction, best.current) == ("impulse", "down", "after_5")
    assert best.score == 1.0


def test_sin_pivotes_suficientes_no_hay_conteos():
    assert counts_for(path(100, 110)) == []


def test_fibonacci():
    assert retracement(100, 110, 0.382, 0.618) == (103.82, 106.18)
    assert projection(100, -10, 1, 1.618) == (83.82, 90)
    assert pct(0.382) == "38,2%"
    assert pct(1.0) == "100%"
    assert pct_range(0.236, 0.382) == "23,6–38,2%"


def check_rules(count) -> None:
    """Las 3 reglas, escritas de nuevo acá para no confiar en rules.py."""
    sign = 1 if count.direction == "up" else -1
    v = [sign * count.waves[0].from_] + [sign * w.to for w in count.waves]
    for i, (a, b) in enumerate(zip(v, v[1:], strict=False)):
        assert (b > a) == (i % 2 == 0), "cada onda va para su lado"
    for prev, nxt in zip(count.waves, count.waves[1:], strict=False):
        assert prev.end == nxt.start and prev.to == nxt.from_
    lengths = [
        b - a if i % 2 == 0 else a - b for i, (a, b) in enumerate(zip(v, v[1:], strict=False))
    ]
    if count.type == "impulse":
        assert v[2] > v[0], "la 2 no pasa el inicio de la 1"
        if len(v) >= 4:
            w1, w3 = lengths[0], lengths[2]
            if len(v) == 6:
                assert not (w3 < w1 and w3 < lengths[4]), "la 3 no es la más corta"
            else:
                assert w3 >= w1, "con la 5 sin terminar, la 3 no es más corta que la 1"
        if len(v) >= 5:
            assert v[4] > v[1], "la 4 no entra en la 1"
    else:
        assert v[2] > v[0], "la B no pasa el inicio de la A"
        if len(v) == 4:
            assert v[3] > v[1], "la C pasa el final de la A"
    assert 0 <= count.score <= 1
    if count.zone:
        assert count.zone.low <= count.zone.high


@settings(max_examples=300, deadline=None)
@given(moves, st.floats(0.5, 4))
def test_ningun_conteo_rompe_las_reglas(steps, mult):
    candles = random_candles(steps)
    pivots = zigzag(candles, 14, mult)
    counts = find_counts(candles, pivots, top=1000)
    for count in counts:
        check_rules(count)
    scores = [c.score for c in find_counts(candles, pivots)]
    assert scores == sorted(scores, reverse=True)


def test_abc_de_libro_y_su_techo_de_puntaje():
    # B = 50% de la A y C = 130% de la A: perfecto, pero con 2 guías no pasa de 0,71.
    best = counts_for(path(100, 90, 95, 82))[0]
    assert (best.type, best.direction, best.current) == ("abc", "down", "after_C")
    assert best.score == 0.707
