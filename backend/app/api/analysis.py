from collections.abc import Iterable
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.common import clean_symbol, get_service
from app.config import settings
from app.data.provider import ProviderError
from app.data.service import CandleService
from app.engine import method
from app.engine.mtf import CHAIN, minor_levels, top_down
from app.engine.zigzag import zigzag
from app.models import Candle, Count, Level, Method, Pivot, Timeframe, Trigger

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
    fit: Literal["free", "fits", "early", "none"] = "free"
    note: str | None = None
    trigger: Trigger | None = None


class MtfResponse(BaseModel):
    symbol: str
    atr_len: int
    atr_mult: float
    levels: list[Level]
    trigger: Trigger | None
    method: Method


def load(
    service: CandleService, symbol: str, tfs: Iterable[Timeframe], limit: int = 5000
) -> dict[Timeframe, list[Candle]]:
    """Velas de varias temporalidades. Una que falla queda afuera y el motor lo avisa."""
    series: dict[Timeframe, list[Candle]] = {}
    for tf in tfs:
        try:
            series[tf] = service.get(symbol, tf, limit=limit).candles
        except ProviderError:
            continue
    return series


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
        candles = service.get(symbol, tf, limit=limit).candles
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    params = {"symbol": symbol, "tf": tf, "atr_len": atr_len, "atr_mult": atr_mult}

    if tf is TF.M5:
        return AnalysisResponse(
            **params,
            pivots=zigzag(candles, atr_len, atr_mult),
            counts=[],
            trigger=minor_levels(candles, atr_len, atr_mult),
            note=NO_WAVES_5M,
        )

    # 1W y 1D se cuentan solos; de 4h para abajo hace falta la cadena desde 1D.
    above = CHAIN[CHAIN.index(TF.D1) : CHAIN.index(tf)] if tf not in (TF.W1, TF.D1) else ()
    series = load(service, symbol, above, limit) | {tf: candles}
    pivots, level = top_down(series, atr_len, atr_mult, settings.wave_guides)[tf]
    return AnalysisResponse(
        **params,
        pivots=pivots,
        counts=level.counts,
        parent_tf=level.parent_tf,
        parent=level.parent,
        fit=level.fit,
        note=level.note,
    )


@router.get("/analysis/mtf")
def get_mtf(
    request: Request,
    symbol: str,
    atr_len: int = ATR_LEN,
    atr_mult: float = ATR_MULT,
) -> MtfResponse:
    """Conteos de 1W a 15m encadenados, el gatillo de 5m y en qué paso del método está."""
    symbol = clean_symbol(symbol)
    service = get_service(request)
    series = load(service, symbol, [*CHAIN, TF.M5])
    if not series:
        raise HTTPException(502, f"No hay velas de {symbol}")
    chain = top_down(series, atr_len, atr_mult, settings.wave_guides)
    levels = {tf: level for tf, (_, level) in chain.items()}
    trigger = minor_levels(series[TF.M5], atr_len, atr_mult) if TF.M5 in series else None
    price = trigger.close if trigger else (series[TF.M15][-1].close if series.get(TF.M15) else None)
    return MtfResponse(
        symbol=symbol,
        atr_len=atr_len,
        atr_mult=atr_mult,
        levels=list(levels.values()),
        trigger=trigger,
        method=method.evaluate(levels, trigger, price, settings.wave_guides),
    )
