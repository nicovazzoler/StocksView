"""Tipos que viajan entre datos, motor y API."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Timeframe(StrEnum):
    W1 = "1W"
    D1 = "1D"
    H4 = "4h"
    H1 = "1h"
    M15 = "15m"
    M5 = "5m"

    @property
    def spec(self) -> "TimeframeSpec":
        return TIMEFRAME_SPECS[self]

    @property
    def is_intraday(self) -> bool:
        return self.spec.seconds < 86_400


@dataclass(frozen=True)
class TimeframeSpec:
    seconds: int
    # Intervalo de Yahoo; None = no existe y se arma con resample.
    yahoo_interval: str | None
    # Hasta cuántos días atrás da Yahoo; None = todo el historial.
    max_lookback_days: int | None
    # Cada cuánto se vuelve a pedir a Yahoo con el mercado abierto.
    refresh_seconds: int


TIMEFRAME_SPECS = {
    Timeframe.W1: TimeframeSpec(7 * 86_400, "1wk", None, 300),
    Timeframe.D1: TimeframeSpec(86_400, "1d", None, 300),
    Timeframe.H4: TimeframeSpec(4 * 3_600, None, 729, 300),
    Timeframe.H1: TimeframeSpec(3_600, "1h", 729, 300),
    Timeframe.M15: TimeframeSpec(15 * 60, "15m", 59, 60),
    Timeframe.M5: TimeframeSpec(5 * 60, "5m", 59, 60),
}


class Candle(BaseModel):
    """Una vela. time = inicio de la vela en segundos UTC.

    En 1D y 1W el tiempo es la medianoche UTC del día de rueda, sin hora.
    """

    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class Pivot(BaseModel):
    """Un punto del zigzag: el máximo o el mínimo de la vela `index`."""

    time: int
    price: float
    kind: Literal["high", "low"]
    index: int
    # False en el último: puede moverse con la vela siguiente.
    confirmed: bool


class Wave(BaseModel):
    """Una onda del conteo, de pivote a pivote."""

    label: str
    start: int
    end: int
    from_: float = Field(serialization_alias="from")
    to: float


class Zone(BaseModel):
    """Dónde se espera que termine la onda en curso, por Fibonacci."""

    low: float
    high: float
    label: str
    # Desde cuándo se dibuja: el final de la última onda contada.
    start: int


class Invalidation(BaseModel):
    """Precio que, si se cruza, rompe una regla y descarta el conteo."""

    price: float
    rule: str


class GuideScore(BaseModel):
    """Cómo le fue al conteo en una guía: la proporción medida y su puntaje de 0 a 1."""

    name: str
    ratio: float
    ideal: str
    score: float


Current = Literal["wave_2", "wave_3", "wave_4", "wave_5", "after_5", "wave_B", "wave_C", "after_C"]


class Count(BaseModel):
    """Un conteo posible: sus ondas, en cuál estamos, su zona y su invalidación."""

    id: str
    type: Literal["impulse", "abc"]
    direction: Literal["up", "down"]
    score: float
    waves: list[Wave]
    current: Current
    zone: Zone | None
    invalidation: Invalidation | None
    guides: list[GuideScore]
    # Un conteo armado a mano se muestra aunque rompa una regla, marcado como inválido.
    manual: bool = False
    rules_ok: bool = True
    broken_rule: str | None = None


# Si los conteos de una temporalidad entran en la onda mayor: free (no tiene mayor), fits,
# early (la onda mayor recién empieza), none, o manual (el conteo lo eligió uno).
Fit = Literal["free", "fits", "early", "none", "manual"]


class Level(BaseModel):
    """Los conteos de una temporalidad y la onda mayor que los encuadra."""

    tf: Timeframe
    counts: list[Count]
    parent_tf: Timeframe | None = None
    # El mejor conteo de la temporalidad de arriba; su última onda es la que se cuenta acá.
    parent: Count | None = None
    # free: 1W y 1D, que no dependen de otra. early: la onda mayor recién empieza y
    # todavía no hay pivotes para contar adentro.
    fit: Fit = "free"
    note: str | None = None
    # Cambios a mano que no se pudieron aplicar con este zigzag.
    edit_notes: list[str] = []
    # El multiplicador del zigzag con el que se contó: en 1W y 1D puede ser mayor que el
    # pedido, para que el conteo sea del grado de la temporalidad.
    atr_mult: float | None = None


class Trigger(BaseModel):
    """Gatillo del paso 4 en 5m: el último máximo y mínimo menor confirmados."""

    high: Pivot | None
    low: Pivot | None
    close: float | None


class Step(BaseModel):
    """Un paso del método. ok, wait (todavía no), no, skipped (cortó antes) o pending."""

    number: int
    name: str
    status: Literal["ok", "wait", "no", "skipped", "pending"]
    detail: str


class TradePlan(BaseModel):
    """Paso 5: entrada, stop, objetivo y tamaño de la posición, según el plan de trading."""

    side: Literal["long", "short"]
    # wave_3: final de la 2. wave_5: final de la 4. abc_end: final de una corrección.
    kind: Literal["wave_3", "wave_5", "abc_end"]
    setup_tf: Timeframe
    entry: float
    # Ya rompió el gatillo de 5m: la entrada es el precio. Si no, es el nivel a romper.
    triggered: bool
    stop: float
    stop_rule: str
    target: float
    target_rule: str
    # Salida parcial (mitad de la posición), solo en el setup de onda 3.
    partial: float | None = None
    # Al pasar este precio, el stop va a la entrada.
    breakeven: float | None = None
    reward_risk: float
    risk_usd: float
    shares: float
    # "acciones" o "unidades" (cripto, donde se compran fracciones).
    units: str = "acciones"
    notional: float


class Method(BaseModel):
    side: Literal["long", "short"] | None
    steps: list[Step]
    # La corrección de mayor grado que encontró el paso 2: la que mide el paso 3.
    setup: Count | None = None
    plan: TradePlan | None = None


class Summary(BaseModel):
    """Dónde estoy parado, en castellano y armado con reglas."""

    headline: str
    chain: list[str]
    distances: list[str]
    next: str
    doubts: list[str]


ZoneKey = Literal["wave2", "wave3_zone", "wave4", "wave5", "correction_zone", "wave_b", "wave_c"]


class PivotMove(BaseModel):
    """Un pivote del zigzag que se corre a otra vela: from_time es su vela original."""

    from_time: int
    to_time: int


class ManualCount(BaseModel):
    """Un conteo elegido a mano: los tiempos de sus pivotes, del inicio al último final."""

    type: Literal["impulse", "abc"]
    points: list[int] = Field(min_length=2, max_length=6)


class ZoneRange(BaseModel):
    """Porcentajes de una zona de Fibonacci, como proporción (0.382 = 38,2%)."""

    low: float = Field(gt=0, le=5)
    high: float = Field(gt=0, le=5)


class Override(BaseModel):
    """Cambios a mano de una acción en una temporalidad."""

    moves: list[PivotMove] = []
    count: ManualCount | None = None
    zones: dict[ZoneKey, ZoneRange] = {}


class ListItem(BaseModel):
    symbol: str
    name: str | None = None
    kind: Literal["index", "etf", "stock", "crypto"] = "stock"


class SearchResult(BaseModel):
    """Un resultado del buscador de Yahoo."""

    symbol: str
    name: str | None = None
    kind: Literal["index", "etf", "stock", "crypto"]
    exchange: str | None = None


class SymbolGroup(BaseModel):
    """Un grupo del selector: "Mis símbolos" o una lista armada sola (un país, el top mundial)."""

    id: str
    name: str
    items: list[ListItem]
    updated_at: int | None = None


class ListInfo(BaseModel):
    id: str
    name: str
    added: bool
    updated_at: int | None = None


Stage = Literal["opportunity", "trigger", "zone", "no_reward", "none"]


class ScanEvent(BaseModel):
    """Un símbolo que cambió de etapa en el escáner."""

    id: int | None = None
    time: int
    symbol: str
    side: Literal["long", "short"] | None
    from_stage: Stage
    to_stage: Stage
    detail: str
    price: float | None = None


class PositionIn(BaseModel):
    """Una posición que se abrió, con el plan con que se entró."""

    symbol: str
    side: Literal["long", "short"]
    entry: float = Field(gt=0)
    stop: float = Field(gt=0)
    target: float | None = Field(default=None, gt=0)
    partial: float | None = Field(default=None, gt=0)
    breakeven: float | None = Field(default=None, gt=0)
    shares: float = Field(gt=0)
    kind: Literal["wave_3", "wave_5", "abc_end"] | None = None
    setup_tf: Timeframe | None = None
    note: str = ""


class PositionRow(PositionIn):
    id: int
    # El stop de la entrada: el riesgo con que se mide el resultado en R aunque el stop se mueva.
    initial_stop: float
    opened_at: int
    closed_at: int | None = None
    exit_price: float | None = None


class Position(PositionRow):
    """La posición con lo que se calcula: riesgo abierto, resultado en R y en dólares."""

    # Lo que se pierde si toca el stop actual (0 con el stop en la entrada o a favor).
    risk_usd: float
    # Cerrada: precio de salida. Abierta: el último precio de 5m guardado.
    last_price: float | None = None
    r: float | None = None
    pnl_usd: float | None = None
    # Abierta y el precio ya pasó el final de la 1: toca mover el stop a la entrada.
    move_stop: bool = False


class DayLimits(BaseModel):
    """Lo que el plan limita por día y en conjunto, según el diario."""

    trades_today: int
    losses_in_row: int
    open_risk_usd: float
    open_symbols: list[str]
