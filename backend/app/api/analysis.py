import time
from collections.abc import Iterable

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.common import clean_symbol, get_service
from app.api.journal import current_limits
from app.config import settings
from app.data.markets import is_crypto
from app.data.provider import ProviderError
from app.data.service import CandleService
from app.engine import method, summary
from app.engine.edits import GUIDE_ZONES, TUPLE_ZONES, apply_moves
from app.engine.mtf import CHAIN, minor_levels, top_down
from app.engine.zigzag import zigzag
from app.models import (
    Candle,
    Count,
    DayLimits,
    Fit,
    Level,
    Method,
    Override,
    Pivot,
    Summary,
    Timeframe,
    Trigger,
    ZoneRange,
)

router = APIRouter()
TF = Timeframe

ATR_LEN = Query(14, ge=2, le=100, description="Velas del ATR")
ATR_MULT = Query(2.0, gt=0, le=20, description="Cuántos ATR tiene que darse vuelta")
NO_WAVES_5M = (
    "En 5m no se cuentan ondas: solo el último máximo y mínimo menor (gatillo del paso 4)."
)


class AnalysisResponse(BaseModel):
    symbol: str
    tf: Timeframe
    atr_len: int
    atr_mult: float
    pivots: list[Pivot]
    counts: list[Count]
    # De 4h para abajo: el conteo mayor que encuadra a estos y si alguno encaja.
    parent_tf: Timeframe | None = None
    parent: Count | None = None
    fit: Fit = "free"
    note: str | None = None
    trigger: Trigger | None = None
    # Cambios a mano guardados para esta acción y temporalidad, y los que no se pudieron aplicar.
    override: Override | None = None
    edit_notes: list[str] = []
    # Con el que se armaron los pivotes: en 1W y 1D puede ser mayor que `atr_mult`.
    zigzag_mult: float | None = None


class MtfResponse(BaseModel):
    symbol: str
    atr_len: int
    atr_mult: float
    levels: list[Level]
    trigger: Trigger | None
    method: Method
    summary: Summary


def load(
    service: CandleService,
    symbol: str,
    tfs: Iterable[Timeframe],
    limit: int = 5000,
    wait: bool = False,
) -> dict[Timeframe, list[Candle]]:
    """Velas de varias temporalidades. Una que falla queda afuera y el motor lo avisa."""
    series: dict[Timeframe, list[Candle]] = {}
    for tf in tfs:
        try:
            series[tf] = service.get(symbol, tf, limit=limit, wait=wait).candles
        except ProviderError:
            continue
    return series


def overrides(service: CandleService, symbol: str, tfs: Iterable[Timeframe]) -> dict:
    found = {tf: service.cache.override(symbol, tf) for tf in tfs}
    return {tf: o for tf, o in found.items() if o is not None}


@router.get("/analysis")
def get_analysis(
    request: Request,
    symbol: str,
    tf: Timeframe,
    atr_len: int = ATR_LEN,
    atr_mult: float = ATR_MULT,
    limit: int = Query(5000, ge=1, le=20000, description="Sobre las últimas N velas"),
) -> AnalysisResponse:
    """Pivotes y conteos de una temporalidad. De 4h para abajo, encuadrados en la mayor."""
    symbol = clean_symbol(symbol)
    service = get_service(request)
    try:
        candles = service.get(symbol, tf, limit=limit, wait=False).candles
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    params = {"symbol": symbol, "tf": tf, "atr_len": atr_len, "atr_mult": atr_mult}

    if tf is TF.M5:
        override = service.cache.override(symbol, tf)
        pivots, notes = apply_moves(
            candles, zigzag(candles, atr_len, atr_mult), override.moves if override else []
        )
        return AnalysisResponse(
            **params,
            pivots=pivots,
            counts=[],
            trigger=minor_levels(candles, atr_len, atr_mult),
            note=NO_WAVES_5M,
            override=override,
            edit_notes=notes,
        )

    # 1W y 1D se cuentan solos; de 4h para abajo hace falta la cadena desde 1D.
    above = CHAIN[CHAIN.index(TF.D1) : CHAIN.index(tf)] if tf not in (TF.W1, TF.D1) else ()
    series = load(service, symbol, above, limit) | {tf: candles}
    edits = overrides(service, symbol, series)
    pivots, level = top_down(series, atr_len, atr_mult, settings.wave_guides, edits)[tf]
    return AnalysisResponse(
        **params,
        pivots=pivots,
        counts=level.counts,
        parent_tf=level.parent_tf,
        parent=level.parent,
        fit=level.fit,
        note=level.note,
        override=edits.get(tf),
        edit_notes=level.edit_notes,
        zigzag_mult=level.atr_mult,
    )


@router.get("/analysis/mtf")
def get_mtf(
    request: Request,
    symbol: str,
    atr_len: int = ATR_LEN,
    atr_mult: float = ATR_MULT,
) -> MtfResponse:
    """Conteos de 1W a 15m encadenados, el gatillo de 5m y en qué paso del método está."""
    service = get_service(request)
    limits = current_limits(request.app.state.journal, service.cache, time.time())
    result = mtf(service, clean_symbol(symbol), atr_len, atr_mult, limits=limits)
    if result is None:
        raise HTTPException(502, f"No hay velas de {symbol}")
    return result


def mtf(
    service: CandleService,
    symbol: str,
    atr_len: int = 14,
    atr_mult: float = 2.0,
    wait: bool = False,
    limits: DayLimits | None = None,
) -> MtfResponse | None:
    """El análisis de todas las temporalidades, o None si no hay ninguna vela.

    Con `wait`, lo que está viejo se pide a Yahoo antes de contar (lo usa el escáner).
    """
    series = load(service, symbol, [*CHAIN, TF.M5], wait=wait)
    if not series:
        return None
    edits = overrides(service, symbol, series)
    chain = top_down(series, atr_len, atr_mult, settings.wave_guides, edits)
    levels = {tf: level for tf, (_, level) in chain.items()}
    trigger = minor_levels(series[TF.M5], atr_len, atr_mult) if TF.M5 in series else None
    price = trigger.close if trigger else (series[TF.M15][-1].close if series.get(TF.M15) else None)
    result = method.evaluate(
        levels,
        trigger,
        price,
        settings.wave_guides,
        series=series,
        rules=settings.trading,
        units="unidades" if is_crypto(symbol) else "acciones",
        limits=limits,
        symbol=symbol,
    )
    return MtfResponse(
        symbol=symbol,
        atr_len=atr_len,
        atr_mult=atr_mult,
        levels=list(levels.values()),
        trigger=trigger,
        method=result,
        summary=summary.build(levels, result, trigger, price),
    )


@router.get("/zones")
def get_zones() -> dict[str, ZoneRange]:
    """Porcentajes de zona que usa el motor si no se cambian a mano."""
    g = settings.wave_guides
    out = {k: ZoneRange(low=getattr(g, k).low, high=getattr(g, k).high) for k in GUIDE_ZONES}
    for k in TUPLE_ZONES:
        low, high = getattr(g, k)
        out[k] = ZoneRange(low=low, high=high)
    return out


@router.get("/overrides")
def get_override(request: Request, symbol: str, tf: Timeframe) -> Override:
    """Cambios a mano de una acción en una temporalidad (vacío si no hay)."""
    return get_service(request).cache.override(clean_symbol(symbol), tf) or Override()


@router.put("/overrides")
def put_override(request: Request, symbol: str, tf: Timeframe, override: Override) -> Override:
    """Guarda los cambios a mano. Pisa los anteriores de esa acción y temporalidad."""
    service = get_service(request)
    service.cache.save_override(clean_symbol(symbol), tf, override, int(service.clock()))
    return override


@router.delete("/overrides", status_code=204)
def delete_override(request: Request, symbol: str, tf: Timeframe) -> None:
    """Vuelve al conteo automático."""
    get_service(request).cache.delete_override(clean_symbol(symbol), tf)
