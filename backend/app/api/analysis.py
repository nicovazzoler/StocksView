from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.common import clean_symbol, get_service
from app.data.provider import ProviderError
from app.engine.zigzag import zigzag
from app.models import Pivot, Timeframe

router = APIRouter()


class AnalysisResponse(BaseModel):
    symbol: str
    tf: Timeframe
    atr_len: int
    atr_mult: float
    pivots: list[Pivot]


@router.get("/analysis")
def get_analysis(
    request: Request,
    symbol: str,
    tf: Timeframe,
    atr_len: int = Query(14, ge=2, le=100, description="Velas del ATR"),
    atr_mult: float = Query(2.0, gt=0, le=20, description="Cuántos ATR tiene que darse vuelta"),
    limit: int = Query(5000, ge=1, le=20000, description="Sobre las últimas N velas"),
) -> AnalysisResponse:
    """Pivotes del zigzag sobre las mismas velas que devuelve /candles."""
    symbol = clean_symbol(symbol)
    try:
        result = get_service(request).get(symbol, tf, limit=limit)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return AnalysisResponse(
        symbol=symbol,
        tf=tf,
        atr_len=atr_len,
        atr_mult=atr_mult,
        pivots=zigzag(result.candles, atr_len, atr_mult),
    )
