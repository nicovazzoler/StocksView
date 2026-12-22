"""De arriba hacia abajo: cada temporalidad se cuenta dentro de la onda en curso de la mayor.

1W y 1D se cuentan solos. 4h se encuadra en el mejor conteo de 1D, 1h en el de 4h y 15m en
el de 1h. En 5m no se cuentan ondas: solo se marcan el último máximo y mínimo menor.
"""

from collections.abc import Mapping, Sequence

from app.config import WaveGuides
from app.engine.waves import Frame, find_counts
from app.engine.zigzag import zigzag
from app.models import Candle, Count, Level, Pivot, Timeframe, Trigger

TF = Timeframe
CHAIN = (TF.W1, TF.D1, TF.H4, TF.H1, TF.M15)
PARENT = {TF.H4: TF.D1, TF.H1: TF.H4, TF.M15: TF.H1}
# Cuántas velas chicas puede correrse el inicio respecto del pivote de la onda mayor.
TOLERANCE_BARS = 3
# Margen de precio en el punto de arranque: el máximo de 1D y el de 4h pueden diferir en centavos.
PRICE_SLACK = 0.002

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
) -> dict[Timeframe, tuple[list[Pivot], Level]]:
    """Pivotes y nivel de cada temporalidad de CHAIN que venga en `series`, de mayor a menor."""
    out: dict[Timeframe, tuple[list[Pivot], Level]] = {}
    for tf in CHAIN:
        if tf not in series:
            continue
        candles = series[tf]
        pivots = zigzag(candles, atr_len, atr_mult)
        parent_tf = PARENT.get(tf)
        if parent_tf is None:
            out[tf] = pivots, Level(tf=tf, counts=find_counts(candles, pivots, guides))
            continue
        parent_level = out[parent_tf][1] if parent_tf in out else None
        out[tf] = pivots, _framed_level(tf, candles, pivots, parent_tf, parent_level, guides)
    return out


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
