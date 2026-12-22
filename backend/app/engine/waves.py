"""Conteos de Elliott sobre los pivotes del zigzag: arma candidatos, filtra por reglas y puntúa.

Trabaja con precios "con signo" (por -1 si el conteo es bajista), así toda onda a favor sube.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from app.config import WaveGuides
from app.engine import fib
from app.engine.rules import RULE_2, RULE_4, RULE_B, broken_abc_rule, broken_impulse_rule
from app.engine.scoring import score_abc, score_impulse
from app.models import Candle, Count, Invalidation, Pivot, Wave, Zone


@dataclass(frozen=True)
class _Shape:
    type: Literal["impulse", "abc"]
    labels: tuple[str, ...]
    broken_rule: Callable[[Sequence[float]], str | None]
    score: Callable[[Sequence[float], WaveGuides], tuple[float, list]]
    # Onda en curso según cuántas ondas ya terminaron.
    current: dict[int, str]


IMPULSE = _Shape(
    "impulse",
    ("1", "2", "3", "4", "5"),
    broken_impulse_rule,
    score_impulse,
    {1: "wave_2", 2: "wave_3", 3: "wave_4", 4: "wave_5", 5: "after_5"},
)
ABC = _Shape(
    "abc", ("A", "B", "C"), broken_abc_rule, score_abc, {1: "wave_B", 2: "wave_C", 3: "after_C"}
)


@dataclass(frozen=True)
class Frame:
    """El encuadre que pone la onda mayor a un conteo de una temporalidad más chica.

    El conteo tiene que arrancar entre `start_from` y `start_to` (tiempos UTC), tener una de
    las formas de `shapes` ((tipo, dirección)) y no sacar ningún punto de [low, high].
    """

    start_from: int
    start_to: int
    shapes: frozenset[tuple[str, str]]
    low: float | None = None
    high: float | None = None

    def holds(self, price: float) -> bool:
        return (self.low is None or price >= self.low) and (self.high is None or price <= self.high)


# Cuántos pivotes, contando desde el último, mira un conteo libre (1W y 1D).
WINDOW = 12


def find_counts(
    candles: Sequence[Candle],
    pivots: Sequence[Pivot],
    guides: WaveGuides | None = None,
    window: int = WINDOW,
    max_trailing: int = 4,
    top: int = 3,
    frame: Frame | None = None,
) -> list[Count]:
    """Los `top` mejores conteos que describen dónde está el precio ahora.

    Prueba como impulso o ABC, alcista o bajista, toda combinación de los últimos `window`
    pivotes, contiguos o no, en la que cada punto es el extremo de su tramo. Un conteo puede
    estar incompleto ("terminó la 3, estamos en la 4"), pero lo que pasó después de su último
    punto tiene que seguir encajando: la onda en curso no estiró la anterior ni rompió una
    regla, y no hay más de `max_trailing` pivotes sin contar.

    Con `frame`, en vez de los últimos `window` pivotes usa todos desde el inicio del encuadre,
    y acepta conteos de una sola onda ("terminó la 1, estamos en la 2"): sin encuadre serían
    cualquier tramo suelto, pero dentro de una onda mayor que recién empieza son lo que hay.
    """
    min_waves = 1 if frame else 2
    guides = guides or WaveGuides()
    if frame:
        base = next((i for i, p in enumerate(pivots) if p.time >= frame.start_from), len(pivots))
    else:
        base = max(0, len(pivots) - window)
    win = list(pivots[base:])
    after = _Extremes(candles)
    best: dict[tuple, Count] = {}

    for direction, sign in (("up", 1), ("down", -1)):
        start_kind = "low" if sign == 1 else "high"
        signed = [sign * p.price for p in win]
        starts = [
            i
            for i, p in enumerate(win)
            if p.kind == start_kind and (not frame or p.time <= frame.start_to)
        ]
        for shape in (IMPULSE, ABC):
            if frame and (shape.type, direction) not in frame.shapes:
                continue
            for chosen in _chains(signed, starts, shape, min_waves):
                if frame and not all(frame.holds(win[i].price) for i in chosen):
                    continue
                count = _evaluate(chosen, signed, win, sign, direction, shape, guides, after)
                if count is None or len(win) - 1 - chosen[-1] > max_trailing:
                    continue
                key = (shape.type, direction, count.current, chosen[-1])
                if key not in best or count.score > best[key].score:
                    best[key] = count

    ranked = sorted(best.values(), key=lambda c: (-c.score, -len(c.waves), -c.waves[-1].end))
    return ranked[:top]


def _chains(
    signed: list[float], starts: list[int], shape: _Shape, min_waves: int
) -> Iterator[list[int]]:
    """Índices de pivotes que pueden ser inicio, 1, 2, ... (`min_waves` ondas o más).

    Cada onda va para su lado y el tramo entre sus puntas no tiene pivotes más allá de ellas.
    """

    def extend(chosen: list[int]) -> Iterator[list[int]]:
        waves = len(chosen) - 1
        if waves >= min_waves:
            yield chosen
        if waves == len(shape.labels):
            return
        last = chosen[-1]
        rising = waves % 2 == 0  # las ondas 1, 3, 5, A y C van a favor
        lo = hi = signed[last]
        # El siguiente punto es del tipo opuesto: índices last+1, last+3, ...
        for j in range(last + 1, len(signed)):
            if (j - last) % 2 == 0:
                lo, hi = min(lo, signed[j]), max(hi, signed[j])
                continue
            # Un pivote intermedio pasó el punto de partida: ninguna j más lejos sirve.
            if (rising and lo < signed[last]) or (not rising and hi > signed[last]):
                break
            v = signed[j]
            inside = lo >= min(signed[last], v) and hi <= max(signed[last], v)
            if inside and (v > signed[last]) == rising:
                prefix = [signed[i] for i in chosen] + [v]
                if _prefix_ok(prefix, shape):
                    yield from extend([*chosen, j])
            lo, hi = min(lo, v), max(hi, v)

    for i0 in starts:
        yield from extend([i0])


def _prefix_ok(v: list[float], shape: _Shape) -> bool:
    """Reglas que, rotas en un tramo, no se arreglan agregando ondas (la 3 sí puede)."""
    if len(v) == 3 and v[2] <= v[0]:
        return False
    return not (shape is IMPULSE and len(v) == 5 and v[4] <= v[1])


class _Extremes:
    """Máximo y mínimo de las velas posteriores a cada índice, para mirar lo que pasó después."""

    def __init__(self, candles: Sequence[Candle]):
        n = len(candles)
        self.high = [float("-inf")] * (n + 1)
        self.low = [float("inf")] * (n + 1)
        for i in range(n - 1, -1, -1):
            self.high[i] = max(candles[i].high, self.high[i + 1])
            self.low[i] = min(candles[i].low, self.low[i + 1])

    def signed_after(self, index: int, sign: int) -> tuple[float, float]:
        """(lo más a favor, lo más en contra) después de la vela `index`, con signo."""
        hi, lo = self.high[index + 1], self.low[index + 1]
        return (hi, lo) if sign == 1 else (-lo, -hi)


def _evaluate(
    chosen: list[int],
    signed: list[float],
    win: list[Pivot],
    sign: int,
    direction: str,
    shape: _Shape,
    guides: WaveGuides,
    after: _Extremes,
) -> Count | None:
    v = [signed[i] for i in chosen]
    if shape.broken_rule(v):
        return None
    waves = len(v) - 1
    best_after, worst_after = after.signed_after(win[chosen[-1]].index, sign)
    # La onda en curso no puede estirar la última contada: si no, esa no terminó ahí.
    if waves % 2 == 1 and best_after > v[-1]:
        return None
    if waves % 2 == 0 and worst_after < v[-1]:
        return None
    if waves == 1 and worst_after <= v[0]:
        return None  # la 2 (o la B) en curso ya pasó el inicio
    if shape is IMPULSE and waves == 3 and worst_after <= v[1]:
        return None  # la 4 en curso ya entró en la 1
    if shape is IMPULSE and waves == 5 and worst_after <= v[0]:
        return None  # la corrección borró todo el impulso: es otra estructura
    return _build([win[i] for i in chosen], v, sign, direction, shape, guides)


def manual_count(
    pivots: Sequence[Pivot], kind: Literal["impulse", "abc"], guides: WaveGuides | None = None
) -> Count:
    """El conteo que se eligió a mano, con estos pivotes en orden (del inicio al último).

    No pasa por el filtro: si rompe una regla vuelve igual, con rules_ok=False y la regla.
    La dirección sale del primer punto: si arranca en un mínimo, es alcista.
    """
    guides = guides or WaveGuides()
    shape = IMPULSE if kind == "impulse" else ABC
    points = list(pivots)[: len(shape.labels) + 1]
    sign = 1 if points[0].kind == "low" else -1
    v = [sign * p.price for p in points]
    broken = None
    for i, (a, b) in enumerate(zip(v, v[1:], strict=False)):
        if (b > a) != (i % 2 == 0):
            broken = f"la {shape.labels[i]} va para el lado equivocado"
            break
    broken = broken or shape.broken_rule(v)
    count = _build(points, v, sign, "up" if sign == 1 else "down", shape, guides)
    return count.model_copy(
        update={
            "id": f"manual-{count.id}",
            "manual": True,
            "rules_ok": broken is None,
            "broken_rule": broken,
        }
    )


def _build(
    points: list[Pivot],
    v: list[float],
    sign: int,
    direction: str,
    shape: _Shape,
    guides: WaveGuides,
) -> Count:
    score, guide_scores = shape.score(v, guides)
    waves = len(v) - 1
    current = shape.current[waves]
    zone_range, zone_label, invalidation = _zone_and_invalidation(shape, v, guides)
    zone = None
    if zone_range:
        low, high = sorted(sign * x for x in zone_range)
        zone = Zone(low=round(low, 4), high=round(high, 4), label=zone_label, start=points[-1].time)
    return Count(
        id=f"{shape.type}-{direction}-{current}-{points[0].time}-{points[-1].time}",
        type=shape.type,
        direction=direction,
        score=score,
        waves=[
            Wave(label=label, start=a.time, end=b.time, from_=a.price, to=b.price)
            for label, a, b in zip(shape.labels, points, points[1:], strict=False)
        ],
        current=current,
        zone=zone,
        invalidation=(
            Invalidation(price=points[invalidation[0]].price, rule=invalidation[1])
            if invalidation
            else None
        ),
        guides=guide_scores,
    )


def _zone_and_invalidation(
    shape: _Shape, v: list[float], g: WaveGuides
) -> tuple[tuple[float, float] | None, str, tuple[int, str] | None]:
    """Zona de Fibonacci de la onda en curso (con signo) y qué punto la invalida y por qué."""
    waves = len(v) - 1
    w1 = v[1] - v[0]
    if waves == 1:
        guide = g.wave2 if shape is IMPULSE else g.wave_b
        zone = fib.retracement(v[0], v[1], guide.low, guide.high)
        first, second = shape.labels[0], shape.labels[1]
        label = (
            f"Fin de la {second}: retroceso de {fib.pct_range(guide.low, guide.high)} de la {first}"
        )
        return zone, label, (0, RULE_2 if shape is IMPULSE else RULE_B)
    if shape is ABC:
        if waves == 2:
            zone = fib.projection(v[2], w1, g.wave_c.low, g.wave_c.high)
            label = f"Fin de la C: {fib.pct_range(g.wave_c.low, g.wave_c.high)} de la A"
            return zone, label, (0, RULE_B)
        return None, "", None
    if waves == 2:
        zone = fib.projection(v[2], w1, *g.wave3_zone)
        return zone, f"Fin de la 3: {fib.pct_range(*g.wave3_zone)} de la 1", (0, RULE_2)
    if waves == 3:
        zone = fib.retracement(v[2], v[3], g.wave4.low, g.wave4.high)
        label = f"Fin de la 4: retroceso de {fib.pct_range(g.wave4.low, g.wave4.high)} de la 3"
        return zone, label, (1, RULE_4)
    if waves == 4:
        zone = fib.projection(v[4], w1, g.wave5.low, g.wave5.high)
        label = f"Fin de la 5: {fib.pct_range(g.wave5.low, g.wave5.high)} de la 1"
        return zone, label, (1, RULE_4)
    zone = fib.retracement(v[0], v[5], *g.correction_zone)
    label = f"Corrección: retroceso de {fib.pct_range(*g.correction_zone)} del impulso"
    return zone, label, None
