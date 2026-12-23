"""De arriba hacia abajo: cada temporalidad se cuenta dentro de la onda en curso de la mayor.

1W y 1D se cuentan solos. 4h se encuadra en el mejor conteo de 1D, 1h en el de 4h y 15m en
el de 1h. En 5m no se cuentan ondas: solo se marcan el último máximo y mínimo menor.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.config import WaveGuides
from app.engine.edits import apply_moves, guides_with, manual_points
from app.engine.logscale import from_log, log_candles, log_pivots
from app.engine.waves import WINDOW, Frame, find_counts, manual_count
from app.engine.zigzag import zigzag
from app.models import Candle, Count, Level, Override, Pivot, Timeframe, Trigger

TF = Timeframe
CHAIN = (TF.W1, TF.D1, TF.H4, TF.H1, TF.M15)
PARENT = {TF.H4: TF.D1, TF.H1: TF.H4, TF.M15: TF.H1}
# Cuántas velas chicas puede correrse el inicio respecto del pivote de la onda mayor.
TOLERANCE_BARS = 3
# Margen de precio en el punto de arranque: el máximo de 1D y el de 4h pueden diferir en centavos.
PRICE_SLACK = 0.002


@dataclass(frozen=True)
class Degree:
    """Cuánto tiempo tienen que cubrir los pivotes que mira un conteo libre."""

    years: float | None  # None: toda la historia
    window: int  # cuántos pivotes mira el conteo


# 1W es el ciclo: toda la historia, porque un ciclo puede durar 10 o 20 años y conviene ver
# el anterior si lo hubo. 1D es el primario: un año y medio como mínimo. Con el zigzag de
# 2×ATR, 1D veía unos 5 meses y 1W menos de 2 años: contaban una subonda.
DEGREES = {TF.W1: Degree(None, 20), TF.D1: Degree(1.5, WINDOW)}
# Pasos con los que se agranda el multiplicador pedido hasta cubrir ese tiempo.
DEGREE_STEPS = (1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0)
# Sin grado mayor a la vista, sirve cualquier zigzag con hasta un 10% más de pivotes que
# el más grueso.
PLATEAU = 1.1
# Se cuentan sobre ln(precio): las proporciones de Fibonacci van en porcentaje.
LOG_TFS = frozenset({TF.W1})
YEAR = 365 * 86_400

WAVE_NAMES = {
    "wave_2": "la 2",
    "wave_3": "la 3",
    "wave_4": "la 4",
    "wave_5": "la 5",
    "wave_B": "la B",
    "wave_C": "la C",
    "after_5": "la corrección después de la 5",
    "after_C": "el tramo después de la C",
}


def opposite(direction: str) -> str:
    return "down" if direction == "up" else "up"


def wave_in_progress(parent: Count) -> tuple[str, frozenset[tuple[str, str]]]:
    """Hacia dónde va la onda en curso del conteo mayor y qué formas se esperan adentro.

    Una 3, una 5 o una C son impulsos a favor; una 2, una 4, una B o lo que sigue a una 5 es
    una corrección (por ahora, ABC); después de una C se espera un impulso que retoma la
    tendencia de fondo.
    """
    d, o = parent.direction, opposite(parent.direction)
    match parent.current:
        case "wave_3" | "wave_5" | "wave_C":
            return d, frozenset({("impulse", d)})
        case "wave_2" | "wave_4" | "wave_B" | "after_5":
            return o, frozenset({("abc", o)})
        case _:  # after_C
            return o, frozenset({("impulse", o)})


def frame_for(parent: Count, parent_tf: Timeframe, tf: Timeframe) -> Frame:
    """El encuadre de la onda en curso de `parent` para contar en `tf`."""
    last = parent.waves[-1]
    moving, shapes = wave_in_progress(parent)
    slack = abs(last.to) * PRICE_SLACK
    # Del otro lado: la 2 y la B no pasan el inicio, la 4 no llega al final de la 1 y la
    # corrección no borra el impulso.
    first = parent.waves[0]
    far = {
        "wave_2": first.from_,
        "wave_B": first.from_,
        "wave_4": first.to,
        "after_5": first.from_,
    }.get(parent.current)
    if moving == "up":
        low, high = last.to - slack, far
    else:
        low, high = far, last.to + slack
    tolerance = TOLERANCE_BARS * tf.spec.seconds
    return Frame(
        start_from=last.end - tolerance,
        start_to=last.end + parent_tf.spec.seconds + tolerance,
        shapes=shapes,
        low=low,
        high=high,
    )


def top_down(
    series: Mapping[Timeframe, Sequence[Candle]],
    atr_len: int = 14,
    atr_mult: float = 2.0,
    guides: WaveGuides | None = None,
    overrides: Mapping[Timeframe, Override] | None = None,
) -> dict[Timeframe, tuple[list[Pivot], Level]]:
    """Pivotes y nivel de cada temporalidad de CHAIN que venga en `series`, de mayor a menor.

    Los cambios a mano de una temporalidad se aplican antes de encuadrar la de abajo: un
    conteo elegido a mano pasa a ser la onda mayor de la siguiente.
    """
    guides = guides or WaveGuides()
    overrides = overrides or {}
    out: dict[Timeframe, tuple[list[Pivot], Level]] = {}
    for tf in CHAIN:
        if tf not in series:
            continue
        candles = series[tf]
        override = overrides.get(tf) or Override()
        if tf in DEGREES:
            raw, mult = degree_pivots(candles, DEGREES[tf], atr_len, atr_mult)
        else:
            raw, mult = zigzag(candles, atr_len, atr_mult), atr_mult
        pivots, notes = apply_moves(candles, raw, override.moves)
        tf_guides = guides_with(guides, override.zones)
        parent_tf = PARENT.get(tf)
        if tf in LOG_TFS:
            counted, counted_pivots = log_candles(candles), log_pivots(pivots)
        else:
            counted, counted_pivots = candles, pivots
        if parent_tf is None:
            window = DEGREES[tf].window if tf in DEGREES else WINDOW
            level = Level(
                tf=tf, counts=find_counts(counted, counted_pivots, tf_guides, window=window)
            )
        else:
            parent_level = out[parent_tf][1] if parent_tf in out else None
            level = _framed_level(tf, counted, counted_pivots, parent_tf, parent_level, tf_guides)
        level = _with_manual(level, counted_pivots, override, tf_guides, notes)
        if tf in LOG_TFS:
            level = from_log(level)
        out[tf] = pivots, level.model_copy(update={"atr_mult": mult})
    return out


def degree_pivots(
    candles: Sequence[Candle], degree: Degree, atr_len: int, atr_mult: float
) -> tuple[list[Pivot], float]:
    """El zigzag más fino (desde `atr_mult`) cuya ventana de pivotes cubre el grado.

    Si la historia entera ya entra en la ventana, no hace falta agrandarlo. Si ningún paso la
    cubre, no hay un grado mayor que buscar: se queda con el más fino de los que tienen casi
    tan pocos pivotes como el más grueso.
    """
    tried: list[tuple[list[Pivot], float]] = []
    for step in DEGREE_STEPS:
        mult = atr_mult * step
        pivots = zigzag(candles, atr_len, mult)
        if len(pivots) <= degree.window or (
            degree.years and candles[-1].time - pivots[-degree.window].time >= degree.years * YEAR
        ):
            return pivots, mult
        tried.append((pivots, mult))
    fewest = min(len(p) for p, _ in tried)
    return next((p, m) for p, m in tried if len(p) <= PLATEAU * fewest)


def _with_manual(
    level: Level, pivots: list[Pivot], override: Override, guides: WaveGuides, notes: list[str]
) -> Level:
    """Pone primero el conteo elegido a mano, si sus pivotes siguen en el zigzag."""
    notes = list(notes)
    if override.count is None:
        return level.model_copy(update={"edit_notes": notes})
    points = manual_points(pivots, override.count, override.moves)
    if points is None:
        notes.append("El conteo a mano usa un pivote que no está en este zigzag.")
        return level.model_copy(update={"edit_notes": notes})
    manual = manual_count(points, override.count.type, guides)
    rest = [c for c in level.counts if c.waves != manual.waves][:2]
    return level.model_copy(
        update={"counts": [manual, *rest], "fit": "manual", "note": None, "edit_notes": notes}
    )


def _framed_level(
    tf: Timeframe,
    candles: Sequence[Candle],
    pivots: list[Pivot],
    parent_tf: Timeframe,
    parent_level: Level | None,
    guides: WaveGuides | None,
) -> Level:
    def no_fit(note: str, parent: Count | None = None, fit: str = "none") -> Level:
        return Level(tf=tf, counts=[], parent_tf=parent_tf, parent=parent, fit=fit, note=note)

    if parent_level is None:
        return no_fit(f"No hay velas de {parent_tf}.")
    if parent_level.fit == "none":
        return no_fit(f"No hay onda mayor: {parent_tf} no encaja en {parent_level.parent_tf}.")
    if parent_level.fit == "early":
        note = parent_level.note or ""
        if not note.startswith("Arriba, "):
            note = f"Arriba, {note[:1].lower()}{note[1:]}"
        return no_fit(note, fit="early")
    if not parent_level.counts:
        return no_fit(f"No hay onda mayor: {parent_tf} no tiene conteo.")
    parent = parent_level.counts[0]
    frame = frame_for(parent, parent_tf, tf)
    wave = f"{WAVE_NAMES[parent.current]} de {parent_tf}"
    if not candles or candles[0].time > frame.start_from:
        return no_fit(f"Las velas de {tf} no llegan al inicio de {wave}.", parent)
    counts = find_counts(candles, pivots, guides, frame=frame)
    if counts:
        return Level(tf=tf, counts=counts, parent_tf=parent_tf, parent=parent, fit="fits")
    # Para una onda hacen falta el pivote de arranque y uno más.
    if sum(p.time >= frame.start_from for p in pivots) < 2:
        note = f"{wave[0].upper()}{wave[1:]} recién empieza: en {tf} todavía no hay ondas."
        return no_fit(note, parent, "early")
    return no_fit(f"No encaja: ningún conteo de {tf} entra en {wave}.", parent)


def minor_levels(candles: Sequence[Candle], atr_len: int = 14, atr_mult: float = 2.0) -> Trigger:
    """Último máximo y mínimo menor confirmados del zigzag, y el último cierre."""
    pivots = [p for p in zigzag(candles, atr_len, atr_mult) if p.confirmed]
    high = next((p for p in reversed(pivots) if p.kind == "high"), None)
    low = next((p for p in reversed(pivots) if p.kind == "low"), None)
    return Trigger(high=high, low=low, close=candles[-1].close if candles else None)
