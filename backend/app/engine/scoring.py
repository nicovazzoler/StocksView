"""Puntaje de un conteo según qué tan cerca caen sus proporciones de las guías de Elliott."""

from collections.abc import Sequence
from math import sqrt

from app.config import Guide, WaveGuides
from app.engine.fib import pct_range, ratio
from app.models import GuideScore


def guide_score(value: float, guide: Guide) -> float:
    """1 dentro del rango ideal; afuera baja en línea recta hasta 0 a `tolerance`."""
    if guide.low <= value <= guide.high:
        return 1.0
    distance = guide.low - value if value < guide.low else value - guide.high
    return max(0.0, 1.0 - distance / guide.tolerance)


def score_impulse(v: Sequence[float], g: WaveGuides) -> tuple[float, list[GuideScore]]:
    """Puntaje de 0 a 1 de un impulso con signo v = [inicio, fin de 1, ...] (3 a 6 puntos)."""
    w = [abs(b - a) for a, b in zip(v, v[1:], strict=False)]
    out: list[tuple[GuideScore, float]] = []

    def add(name: str, value: float, guide: Guide) -> None:
        item = GuideScore(
            name=name,
            ratio=round(value, 3),
            ideal=pct_range(guide.low, guide.high),
            score=round(guide_score(value, guide), 3),
        )
        out.append((item, guide.weight))

    if len(w) >= 2:
        add("2 / 1", ratio(w[1], w[0]), g.wave2)
    if len(w) >= 3:
        add("3 / 1", ratio(w[2], w[0]), g.wave3)
    if len(w) >= 4:
        add("4 / 3", ratio(w[3], w[2]), g.wave4)
        gap = abs(ratio(w[1], w[0]) - ratio(w[3], w[2]))
        alternation = min(1.0, gap / g.alternation_gap)
        out.append(
            (
                GuideScore(
                    name="Alternancia 2 y 4",
                    ratio=round(gap, 3),
                    ideal=f"≥ {pct_range(g.alternation_gap, g.alternation_gap)} de diferencia",
                    score=round(alternation, 3),
                ),
                g.alternation_weight,
            )
        )
    if len(w) == 5:
        add("5 / 1", ratio(w[4], w[0]), g.wave5)
    return _combine(out, _full_weight(g))


def score_abc(v: Sequence[float], g: WaveGuides) -> tuple[float, list[GuideScore]]:
    """Puntaje de 0 a 1 de un ABC con signo v = [inicio, fin de A, fin de B(, fin de C)]."""
    w = [abs(b - a) for a, b in zip(v, v[1:], strict=False)]
    out: list[tuple[GuideScore, float]] = []
    for name, value, guide in (
        ("B / A", ratio(w[1], w[0]) if len(w) >= 2 else None, g.wave_b),
        ("C / A", ratio(w[2], w[0]) if len(w) == 3 else None, g.wave_c),
    ):
        if value is None:
            continue
        item = GuideScore(
            name=name,
            ratio=round(value, 3),
            ideal=pct_range(guide.low, guide.high),
            score=round(guide_score(value, guide), 3),
        )
        out.append((item, guide.weight))
    return _combine(out, _full_weight(g))


def _full_weight(g: WaveGuides) -> float:
    """Peso de todas las guías de un impulso completo: la vara contra la que se mide todo."""
    return g.wave2.weight + g.wave3.weight + g.wave4.weight + g.wave5.weight + g.alternation_weight


def _combine(items: list[tuple[GuideScore, float]], full_weight: float) -> tuple[float, list]:
    """Promedio pesado de las guías, achicado según cuánta evidencia hay.

    Con menos guías es más fácil sacar 1, así que el promedio se multiplica por la raíz de
    la fracción del peso medido sobre el de un impulso completo. Un ABC (2 guías) llega como
    mucho a 0,71, igual que un impulso que va por la 4.
    """
    used = sum(weight for _, weight in items)
    if not used:
        return 0.0, []
    average = sum(item.score * weight for item, weight in items) / used
    coverage = sqrt(min(1.0, used / full_weight))
    return round(average * coverage, 3), [item for item, _ in items]
