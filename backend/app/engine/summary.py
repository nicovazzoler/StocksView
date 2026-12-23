"""Resumen de dónde estoy parado: junta la cadena, el semáforo y las distancias en un texto."""

from collections.abc import Mapping

from app.engine.method import SIDE_WORD, money, shares
from app.engine.mtf import CHAIN, WAVE_NAMES
from app.models import Count, Level, Method, Summary, Timeframe, Trigger

TF = Timeframe
TITLES = {
    ("impulse", "up"): "impulso alcista",
    ("impulse", "down"): "impulso bajista",
    ("abc", "up"): "ABC alcista",
    ("abc", "down"): "ABC bajista",
}
STATUS_WORD = {"wait": "todavía no", "no": "no"}
SHORT_NAMES = {1: "tendencia", 2: "dónde estoy", 3: "zona", 4: "gatillo", 5: "riesgo"}
# Dos conteos de una temporalidad son "casi igual de buenos" si sus puntajes difieren en menos.
CLOSE_SCORE = 0.05


def build(
    levels: Mapping[Timeframe, Level],
    method: Method,
    trigger: Trigger | None,
    price: float | None,
) -> Summary:
    return Summary(
        headline=headline(method),
        chain=chain(levels),
        distances=distances(levels, method.setup, price),
        next=next_step(method, trigger, price),
        doubts=doubts(levels),
    )


def title(count: Count) -> str:
    return f"{TITLES[(count.type, count.direction)]}, en {WAVE_NAMES[count.current]}"


def pct_away(price: float, level: float) -> str:
    return f"{abs(level - price) / price * 100:.1f}%".replace(".", ",")


def headline(method: Method) -> str:
    side = f"Solo {SIDE_WORD[method.side]}" if method.side else "No opero"
    stop = next((s for s in method.steps if s.status in STATUS_WORD), None)
    if stop is None and method.plan:
        what = "compra (largo)" if method.side == "long" else "venta (corto)"
        return f"Oportunidad de {what} · los 5 pasos en verde"
    if stop is None:
        return f"{side} · los 5 pasos en verde"
    return f"{side} · paso {stop.number}, {SHORT_NAMES[stop.number]}: {STATUS_WORD[stop.status]}"


def chain(levels: Mapping[Timeframe, Level]) -> list[str]:
    """Una línea por temporalidad, de 1W a 15m: qué conteo manda y si encaja en la de arriba."""
    lines = []
    for tf in CHAIN:
        level = levels.get(tf)
        if level is None:
            continue
        if not level.counts:
            if level.fit == "early":
                lines.append(f"{tf}: la onda mayor recién empieza.")
            elif level.parent_tf:
                lines.append(f"{tf}: no encaja en {level.parent_tf}.")
            else:
                lines.append(f"{tf}: sin conteo.")
            continue
        count = level.counts[0]
        text = f"{tf}: {title(count)}"
        if count.manual:
            text += " (a mano" + ("" if count.rules_ok else ", rompe una regla") + ")"
        if level.parent and level.parent_tf:
            text += f", dentro de {WAVE_NAMES[level.parent.current]} de {level.parent_tf}"
        lines.append(text + ".")
    return lines


def distances(
    levels: Mapping[Timeframe, Level], setup: Count | None, price: float | None
) -> list[str]:
    """Dónde está el precio respecto de la zona del setup y de las invalidaciones."""
    if price is None:
        return []
    out = [f"Precio: {money(price)}."]
    if setup and setup.zone:
        z = setup.zone
        tf = next(
            (t for t, lv in levels.items() if lv.counts and lv.counts[0].id == setup.id), None
        )
        zone = f"la zona de {tf}" if tf else "la zona"
        span = f"{money(z.low)}–{money(z.high)}"
        if z.low <= price <= z.high:
            out.append(f"Adentro de {zone} ({span}).")
        elif price > z.high:
            out.append(f"Le falta bajar {pct_away(price, z.high)} hasta {zone} ({span}).")
        else:
            out.append(f"Le falta subir {pct_away(price, z.low)} hasta {zone} ({span}).")
    # La invalidación más cercana es la de la temporalidad más chica que tenga conteo.
    seen = set()
    for tf in reversed(CHAIN):
        level = levels.get(tf)
        if not level or not level.counts or not level.counts[0].invalidation:
            continue
        inv = level.counts[0].invalidation
        if inv.price in seen:
            continue
        seen.add(inv.price)
        out.append(
            f"El conteo de {tf} se invalida en {money(inv.price)}, "
            f"a {pct_away(price, inv.price)}: {inv.rule}."
        )
        if len(seen) == 2:
            break
    return out


def next_step(method: Method, trigger: Trigger | None, price: float | None) -> str:
    """Qué tendría que pasar para que el semáforo avance."""
    stop = next((s for s in method.steps if s.status in STATUS_WORD), None)
    plan = method.plan
    if stop is None and plan:
        text = (
            f"Entrar con {shares(plan.shares)} {plan.units} cerca de {money(plan.entry)}, "
            f"stop {money(plan.stop)} y objetivo {money(plan.target)}."
        )
        if plan.partial is not None:
            text += f" La mitad sale en {money(plan.partial)}."
        if plan.breakeven is not None:
            text += f" Si pasa {money(plan.breakeven)}, el stop va a la entrada."
        return text
    if stop is None:
        return "Se cumplen los 5 pasos."
    if stop.number == 5:
        return f"Este setup no da: {lower(stop.detail)}"
    if stop.number == 1:
        return "Nada por ahora: esperar a que 1D arranque una tendencia nueva."
    if stop.number == 2:
        if stop.status == "no":
            return f"Este setup no sirve: {lower(stop.detail)}"
        return f"Esperar: {lower(stop.detail)}"
    if stop.number == 3:
        zone = method.setup.zone if method.setup else None
        if stop.status == "wait" and zone:
            return f"Que el precio llegue a la zona {money(zone.low)}–{money(zone.high)}."
        return f"La corrección no midió lo esperado: {lower(stop.detail)}"
    # Paso 4: falta la ruptura del máximo o mínimo menor de 5m.
    pivot = None
    if trigger:
        pivot = trigger.high if method.side == "long" else trigger.low
    if pivot and price:
        verb = "supere" if method.side == "long" else "pierda"
        text = f"Que 5m {verb} {money(pivot.price)} (a {pct_away(price, pivot.price)})."
        if plan:
            rr = f"{plan.reward_risk:.1f}".replace(".", ",")
            text += (
                f" Si rompe: stop {money(plan.stop)}, objetivo {money(plan.target)}, "
                f"paga {rr} veces el riesgo."
            )
        return text
    return f"Esperar el gatillo: {lower(stop.detail)}"


def doubts(levels: Mapping[Timeframe, Level]) -> list[str]:
    """Temporalidades donde el segundo conteo puntúa casi igual que el primero."""
    out = []
    for tf in CHAIN:
        level = levels.get(tf)
        if not level or len(level.counts) < 2 or level.counts[0].manual:
            continue
        first, second = level.counts[:2]
        same = (first.type, first.direction, first.current) == (
            second.type,
            second.direction,
            second.current,
        )
        if same or first.score - second.score >= CLOSE_SCORE:
            continue
        score = f"{second.score:.2f} contra {first.score:.2f}".replace(".", ",")
        out.append(f"En {tf} también puede ser {title(second)} ({score}).")
    return out


def lower(text: str) -> str:
    return text[:1].lower() + text[1:]
