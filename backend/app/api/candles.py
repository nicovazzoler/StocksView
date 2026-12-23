from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.common import clean_symbol, get_service
from app.data.markets import market_for
from app.data.provider import ProviderError
from app.models import Candle, Timeframe

router = APIRouter()


class CandlesResponse(BaseModel):
    symbol: str
    tf: Timeframe
    source: str
    market_open: bool
    last_fetch: int | None
    warning: str | None
    refreshing: bool = False
    candles: list[Candle]


@router.get("/candles/refreshing")
def get_refreshing(request: Request, symbol: str) -> dict[str, bool]:
    """Si Yahoo sigue trayendo velas de este símbolo. Es chico: la página lo consulta seguido."""
    return {"refreshing": get_service(request).refreshing(clean_symbol(symbol))}


@router.get("/candles")
def get_candles(
    request: Request,
    symbol: str,
    tf: Timeframe,
    start: int | None = Query(None, description="Segundos UTC, inclusive"),
    end: int | None = Query(None, description="Segundos UTC, exclusive"),
    limit: int = Query(5000, ge=1, le=20000, description="Las últimas N velas"),
    refresh: bool = Query(False, description="Pedir a Yahoo aunque la base esté al día"),
) -> CandlesResponse:
    symbol = clean_symbol(symbol)
    service = get_service(request)
    try:
        result = service.get(symbol, tf, start, end, limit, force=refresh, wait=False)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return CandlesResponse(
        symbol=symbol,
        tf=tf,
        source=result.source,
        market_open=market_for(symbol).is_open_ts(service.clock()),
        last_fetch=result.last_fetch,
        warning=result.warning,
        refreshing=result.refreshing,
        candles=result.candles,
    )
