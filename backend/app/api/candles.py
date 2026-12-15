import re
import time

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.data.markets import market_for
from app.data.provider import ProviderError
from app.data.service import CandleService
from app.models import Candle, Timeframe

router = APIRouter()

# Letras, números y los signos que usa Yahoo: BRK-B, PETR4.SA, ^GSPC, EURUSD=X.
SYMBOL_RE = re.compile(r"^[A-Z0-9.\-^=]{1,15}$")


class CandlesResponse(BaseModel):
    symbol: str
    tf: Timeframe
    source: str
    market_open: bool
    last_fetch: int | None
    warning: str | None
    candles: list[Candle]


class SymbolIn(BaseModel):
    symbol: str


def _service(request: Request) -> CandleService:
    return request.app.state.service


def _clean(symbol: str) -> str:
    symbol = symbol.strip().upper()
    if not SYMBOL_RE.match(symbol):
        raise HTTPException(422, f"Símbolo inválido: {symbol!r}")
    return symbol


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
    symbol = _clean(symbol)
    service = _service(request)
    try:
        result = service.get(symbol, tf, start, end, limit, force=refresh)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return CandlesResponse(
        symbol=symbol,
        tf=tf,
        source=result.source,
        market_open=market_for(symbol).is_open_ts(service.clock()),
        last_fetch=result.last_fetch,
        warning=result.warning,
        candles=result.candles,
    )


@router.get("/symbols")
def list_symbols(request: Request) -> list[str]:
    return _service(request).cache.symbols()


@router.post("/symbols", status_code=201)
def add_symbol(request: Request, body: SymbolIn) -> list[str]:
    cache = _service(request).cache
    cache.add_symbol(_clean(body.symbol), int(time.time()))
    return cache.symbols()


@router.delete("/symbols/{symbol}")
def remove_symbol(request: Request, symbol: str) -> list[str]:
    cache = _service(request).cache
    cache.remove_symbol(_clean(symbol))
    return cache.symbols()
