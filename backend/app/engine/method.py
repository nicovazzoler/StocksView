"""El método de 5 pasos del plan de trading, aplicado a los conteos de arriba hacia abajo.

Siempre en orden: el primer paso que no da "ok" corta, y los que siguen quedan sin mirar.
El plan del paso 5 (entrada, stop, objetivo, tamaño) se arma apenas el precio está en la
zona, así se ve qué pasaría si rompe el gatillo.
"""

from collections.abc import Callable, Mapping, Sequence

from app.config import TradingRules, WaveGuides
from app.engine import risk
from app.engine.fib import pct, pct_range, ratio
from app.engine.mtf import WAVE_NAMES
from app.models import (
    Candle,
    Count,
    DayLimits,
    Level,
    Method,
    Step,
    Timeframe,
    TradePlan,
    Trigger,
    Zone,
)

TF = Timeframe
NAMES = (
    "Tendencia (1D)",
    "Dónde estoy (15m)",
    "Zona de Fibonacci",
    "Gatillo (5m)",
    "Riesgo",
)
SIDE_WORD = {"long": "largos", "short": "cortos"}


def money(x: float) -> str:
    return f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def evaluate(
    levels: Mapping[Timeframe, Level],
    trigger: Trigger | None,
    price: float | None,
    guides: WaveGuides | None = None,
    series: Mapping[Timeframe, Sequence[Candle]] | None = None,
    rules: TradingRules | None = None,
    units: str = "acciones",
    limits: DayLimits | None = None,
    symbol: str | None = None,
) -> Method:
    """En qué paso está el gráfico y dónde corta. `price` es el último cierre.

    `series` son las velas de cada temporalidad: el paso 5 busca ahí el extremo de la onda
    en curso, que todavía no es un pivote del conteo.
    """
    guides = guides or WaveGuides()
    rules = rules or TradingRules()
    side: str | None = None
    setup: Count | None = None
    trade: TradePlan | None = None
    results: list[tuple[str, str]] = []

    def step1() -> tuple[str, str]:
        nonlocal side
        status, detail, side = trend(levels.get(TF.D1))
        return status, detail

    def step2() -> tuple[str, str]:
        nonlocal setup
        status, detail, setup = where(levels, side)
        return status, detail

    def step3() -> tuple[str, str]:
        nonlocal trade
        status, detail = zone_check(setup, price, guides)
        if status == "ok" and side and setup and price is not None:
            tf = setup_tf(levels, setup)
            candles = (series or {}).get(tf, []) if tf else []
            trade = risk.plan(side, setup, tf, candles, trigger, price, rules, units)
        return status, detail

    def step4() -> tuple[str, str]:
        return trigger_check(trigger, side)

    def step5() -> tuple[str, str]:
        return risk_check(trade, rules, limits, symbol)

    checks: list[Callable[[], tuple[str, str]]] = [step1, step2, step3, step4, step5]
    cut = False
    for check in checks:
        if cut:
            results.append(("skipped", "No se mira: cortó en un paso anterior."))
            continue
        status, detail = check()
        results.append((status, detail))
        cut = status != "ok"
    steps = [
        Step(number=i + 1, name=name, status=status, detail=detail)
        for i, (name, (status, detail)) in enumerate(zip(NAMES, results, strict=True))
    ]
    return Method(side=side, steps=steps, setup=setup, plan=trade)


def setup_tf(levels: Mapping[Timeframe, Level], setup: Count) -> Timeframe | None:
    return next(
        (tf for tf, lv in levels.items() if lv.counts and lv.counts[0].id == setup.id), None
    )


def risk_check(
    trade: TradePlan | None,
    rules: TradingRules,
    limits: DayLimits | None = None,
    symbol: str | None = None,
) -> tuple[str, str]:
    """Paso 5: el objetivo tiene que pagar el riesgo y la posición entrar en la palanca.

    Con `limits` (del diario) también mira los límites del día y el riesgo abierto total.
    """
    if trade is None:
        return "no", "El plan no tiene stop ni objetivo para este setup."
    if limits:
        if symbol in limits.open_symbols:
            return "no", f"Ya tenés una posición abierta en {symbol}."
        if limits.trades_today >= rules.max_trades_per_day:
            return "no", f"Hoy ya hiciste {limits.trades_today} operaciones: el máximo del día."
        if limits.losses_in_row >= rules.max_losses_in_row:
            return "no", f"{limits.losses_in_row} pérdidas seguidas hoy: no se opera más."
    if trade.shares <= 0:
        return "no", f"El precio ya pasó el stop ({money(trade.stop)}): el setup se invalidó."
    if trade.reward_risk < rules.min_reward_risk:
        return (
            "no",
            f"El objetivo {money(trade.target)} paga {times(trade.reward_risk)} el riesgo: "
            f"menos de {times(rules.min_reward_risk)}, no entro.",
        )
    limit = rules.capital * rules.max_leverage
    if trade.notional > limit:
        return (
            "no",
            f"Stop muy cerca: la posición daría {money(trade.notional)} USD, "
            f"más que {money(limit)} (x{rules.max_leverage:g}).",
        )
    max_open = rules.capital * rules.max_open_risk_pct
    if limits and limits.open_risk_usd + trade.risk_usd > max_open:
        return (
            "no",
            f"Con {money(limits.open_risk_usd)} USD ya en riesgo, esta pasaría el tope de "
            f"{money(max_open)} USD abiertos.",
        )
    return (
        "ok",
        f"Stop {money(trade.stop)}, objetivo {money(trade.target)}: paga "
        f"{times(trade.reward_risk)} el riesgo. {shares(trade.shares)} {trade.units} "
        f"({money(trade.notional)} USD) arriesgando {money(trade.risk_usd)} USD.",
    )


def times(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + " veces"


def shares(x: float) -> str:
    if x < 1:
        return f"{x:.4g}".replace(".", ",")
    return f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".").removesuffix(",00")


def trend(daily: Level | None) -> tuple[str, str, str | None]:
    """Paso 1: la onda de 1D dice si se buscan largos, cortos o nada."""
    count = daily.counts[0] if daily and daily.counts else None
    if count is None:
        return "no", "No se puede contar 1D: no opero.", None
    up = count.direction == "up"
    if count.type == "impulse":
        if count.current == "after_5":
            return (
                "no",
                "1D terminó la 5: viene una corrección y no hay tendencia que seguir.",
                None,
            )
        side = "long" if up else "short"
        mood = "alcista" if up else "bajista"
        detail = f"1D en un impulso {mood}, en {WAVE_NAMES[count.current]}: solo {SIDE_WORD[side]}."
        return "ok", detail, side
    # Un ABC corrige la tendencia de fondo, que va para el otro lado.
    side = "short" if up else "long"
    mood = "alcista" if up else "bajista"
    move = "baja" if up else "suba"
    if count.current in ("wave_B", "wave_C"):
        wave = WAVE_NAMES[count.current]
        detail = f"1D en {wave} de un ABC {mood}: corrige una {move}, se buscan {SIDE_WORD[side]}."
    else:
        detail = f"1D terminó un ABC {mood}: retoma la {move}, solo {SIDE_WORD[side]}."
    return "ok", detail, side


def where(levels: Mapping[Timeframe, Level], side: str | None) -> tuple[str, str, Count | None]:
    """Paso 2: hay que estar al final de una corrección contra la tendencia.

    Baja de 1D a 15m. Cada temporalidad cuenta adentro de la onda en curso de la de arriba,
    así que una 3 en 4h no es "llegué tarde" si en 1h hay una 4: solo cuenta en 15m. Devuelve
    también la corrección de mayor grado que encontró, que es la que mide el paso 3.
    """
    setup: Count | None = None
    for tf in (TF.D1, TF.H4, TF.H1, TF.M15):
        level = levels.get(tf)
        if level is None:
            return "no", f"No hay velas de {tf}.", setup
        if level.fit == "early":
            return "wait", f"{tf}: {_lower(level.note or '')}", setup
        if level.fit == "none" or not level.counts:
            return "no", f"{tf}: {_lower(level.note or 'no se puede contar.')}", setup
        count = level.counts[0]
        deepest = tf is TF.M15
        with_side = (count.direction == "up") == (side == "long")
        current, wave = count.current, WAVE_NAMES[count.current]

        if count.type == "abc" and with_side:
            return "wait", f"{tf} en un rebote dentro de la corrección: falta que termine.", setup
        if count.type == "impulse" and with_side and current in ("wave_3", "wave_5"):
            if deepest:
                return "no", f"15m en plena {current[-1]}: llegué tarde.", setup
            continue  # la onda a favor sigue; la temporalidad de abajo dice dónde
        if count.type == "abc" and current == "after_C" and not deepest:
            continue  # la corrección ya terminó: abajo se ve el tramo nuevo
        setup = setup or count
        if count.type == "impulse" and with_side:  # 2, 4 o lo que sigue a la 5
            if not deepest:
                continue
            if current == "after_5":
                return "wait", "15m terminó la 5: espero la corrección.", setup
            return "ok", f"15m en {wave}: final de una corrección.", setup
        if count.type == "abc":  # en contra: es la corrección
            if current == "wave_B":
                return "wait", f"{tf} en la B de la corrección: falta la C.", setup
            if current == "after_C":
                return "ok", "15m terminó la C: final de la corrección.", setup
            if deepest:
                return "ok", "15m en la C: final de la corrección.", setup
            continue
        # Impulso en contra: la A o la C de la corrección.
        if current == "after_5":
            return "ok", f"{tf} terminó la 5 del tramo en contra.", setup
        if current != "wave_5":
            return "wait", f"{tf} en {wave} de un tramo en contra: la corrección sigue.", setup
        if deepest:
            return "ok", "15m en la 5 del tramo en contra: se está terminando.", setup
    return "no", "No se puede contar 15m.", setup


def zone_check(setup: Count | None, price: float | None, guides: WaveGuides) -> tuple[str, str]:
    """Paso 3: el precio tiene que estar en la zona de Fibonacci de la corrección."""
    if setup is None or price is None:
        return "wait", "Sin corrección o sin precio para medir."
    if setup.type == "abc" and setup.current == "after_C":
        a, c = setup.waves[0], setup.waves[2]
        value = ratio(c.to - c.from_, a.to - a.from_)
        ideal = pct_range(guides.wave_c.low, guides.wave_c.high)
        inside = guides.wave_c.low <= value <= guides.wave_c.high
        text = f"La C midió {pct(value)} de la A (zona {ideal})"
        return ("ok", f"{text}.") if inside else ("no", f"{text}: terminó fuera de la zona.")
    if setup.zone is None:
        return "wait", "Sin zona para medir."
    return _in_zone(setup.zone, price)


def _in_zone(zone: Zone, price: float) -> tuple[str, str]:
    bounds = f"{money(zone.low)} – {money(zone.high)}"
    if zone.low <= price <= zone.high:
        return "ok", f"Precio {money(price)} dentro de la zona {bounds}."
    return "wait", f"Precio {money(price)} fuera de la zona {bounds}: espero."


def trigger_check(trigger: Trigger | None, side: str | None) -> tuple[str, str]:
    """Paso 4: en 5m, romper el último máximo menor (largos) o mínimo menor (cortos)."""
    if trigger is None or trigger.close is None:
        return "wait", "Sin velas de 5m."
    level = trigger.high if side == "long" else trigger.low
    name = "máximo menor" if side == "long" else "mínimo menor"
    if level is None:
        return "wait", f"Sin {name} en 5m todavía."
    broken = trigger.close > level.price if side == "long" else trigger.close < level.price
    if broken:
        return "ok", f"Rompió el {name} de {money(level.price)}."
    return "wait", f"Falta que rompa el {name} de {money(level.price)}."


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]
