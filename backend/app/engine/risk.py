"""Paso 5 del método: stop, objetivo y tamaño de la posición, con las reglas del plan.

- Setup de onda 3 (final de la 2): stop en el inicio de la 1; objetivo, 161,8% de la 1
  desde el final de la 2; la mitad sale en 100%. Al pasar el final de la 1, stop a la entrada.
- Setup de onda 5 (final de la 4): stop en el final de la 2; objetivo, la 5 igual a la 1
  desde el final de la 4 (el plan no fija este objetivo).
- Setup de fin de corrección (C o tramo en contra): stop más allá del extremo de la
  corrección; objetivo, volver al extremo anterior de la tendencia.
En cortos, todo espejado.
"""

from collections.abc import Sequence

from app.config import TradingRules
from app.models import Candle, Count, TradePlan, Trigger

WAVE3_TARGET = 1.618
WAVE3_PARTIAL = 1.0
WAVE5_TARGET = 1.0


def plan(
    side: str,
    setup: Count,
    setup_tf,
    candles: Sequence[Candle],
    trigger: Trigger | None,
    price: float,
    rules: TradingRules,
    units: str = "acciones",
) -> TradePlan | None:
    """El plan para el setup del paso 2, o None si el setup no es uno de los del plan."""
    sign = 1 if side == "long" else -1
    with_side = (setup.direction == "up") == (side == "long")
    waves = setup.waves

    def extreme(after: int, pivot: float) -> float:
        """El precio más en contra (el mínimo, en largos) desde el pivote `after`.

        Incluye el pivote y el precio actual: sin velas, la onda en curso llega hasta ahí.
        """
        prices = [c.low if sign == 1 else c.high for c in candles if c.time > after]
        prices += [pivot, price]
        return min(prices) if sign == 1 else max(prices)

    partial = breakeven = None
    if setup.type == "impulse" and with_side and setup.current == "wave_2":
        kind = "wave_3"
        w1 = waves[0]
        end2 = extreme(w1.end, w1.to)
        length = abs(w1.to - w1.from_)
        stop, stop_rule = w1.from_, "inicio de la 1"
        target = end2 + sign * WAVE3_TARGET * length
        target_rule = "161,8% de la 1 desde el final de la 2"
        partial = end2 + sign * WAVE3_PARTIAL * length
        breakeven = w1.to
    elif setup.type == "impulse" and with_side and setup.current == "wave_4" and len(waves) >= 3:
        kind = "wave_5"
        w1, w2, w3 = waves[:3]
        end4 = extreme(w3.end, w3.to)
        stop, stop_rule = w2.to, "final de la 2"
        target = end4 + sign * WAVE5_TARGET * abs(w1.to - w1.from_)
        target_rule = "la 5 igual a la 1 desde el final de la 4"
    elif not with_side:
        kind = "abc_end"
        start = waves[0]
        stop = extreme(start.start, start.to)
        stop_rule = "extremo de la corrección"
        target, target_rule = start.from_, "volver al extremo anterior de la tendencia"
    else:
        return None

    level = None
    if trigger:
        level = trigger.high if side == "long" else trigger.low
    triggered = level is None or (price - level.price) * sign > 0
    entry = price if triggered else level.price

    per_share = (entry - stop) * sign
    reward = (target - entry) * sign
    risk_usd = rules.capital * rules.risk_pct
    shares = risk_usd / per_share if per_share > 0 else 0.0
    return TradePlan(
        side=side,
        kind=kind,
        setup_tf=setup_tf,
        entry=round(entry, 4),
        triggered=triggered,
        stop=round(stop, 4),
        stop_rule=stop_rule,
        target=round(target, 4),
        target_rule=target_rule,
        partial=round(partial, 4) if partial is not None else None,
        breakeven=round(breakeven, 4) if breakeven is not None else None,
        reward_risk=round(reward / per_share, 2) if per_share > 0 else 0.0,
        risk_usd=round(risk_usd, 2),
        shares=quantity(shares),
        units=units,
        notional=round(shares * entry, 2),
    )


def quantity(x: float) -> float:
    """Dos decimales; debajo de 1, cuatro cifras (0,002345 BTC no puede quedar en 0)."""
    return round(x, 2) if x >= 1 else float(f"{x:.4g}")
