"""Diario de operaciones: abrir, mover el stop, cerrar, y los límites del día del plan."""

import time
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.common import clean_symbol, get_service
from app.config import TradingRules, settings
from app.data.cache import CandleCache
from app.data.journal import Journal
from app.models import DayLimits, Position, PositionIn, PositionRow, Timeframe

router = APIRouter()


class PositionsResponse(BaseModel):
    positions: list[Position]
    limits: DayLimits
    # Para calcular el tamaño en el formulario y mostrar los topes.
    rules: TradingRules


class PositionPatch(BaseModel):
    stop: float | None = Field(default=None, gt=0)
    target: float | None = Field(default=None, gt=0)
    note: str | None = None


class CloseIn(BaseModel):
    exit_price: float = Field(gt=0)


def get_journal(request: Request) -> Journal:
    return request.app.state.journal


def enrich(row: PositionRow, cache: CandleCache) -> Position:
    sign = 1 if row.side == "long" else -1
    price = row.exit_price
    if price is None:
        last = cache.get(row.symbol, Timeframe.M5, limit=1)
        price = last[-1].close if last else None
    risk = abs(row.entry - row.initial_stop)
    r = pnl = None
    if price is not None:
        pnl = round(sign * (price - row.entry) * row.shares, 2)
        r = round(sign * (price - row.entry) / risk, 2) if risk else None
    move_stop = bool(
        row.closed_at is None
        and row.breakeven
        and price is not None
        and sign * (price - row.breakeven) > 0
        and sign * (row.entry - row.stop) > 0
    )
    return Position(
        **row.model_dump(),
        risk_usd=round(max(0.0, sign * (row.entry - row.stop) * row.shares), 2),
        last_price=price,
        r=r,
        pnl_usd=pnl,
        move_stop=move_stop,
    )


def day_limits(positions: list[Position], rules: TradingRules, now: float) -> DayLimits:
    """Operaciones de hoy, pérdidas seguidas de hoy y riesgo abierto, en la hora del plan."""
    tz = ZoneInfo(rules.timezone)
    local = datetime.fromtimestamp(now, tz)
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    closed_today = sorted(
        (p for p in positions if p.closed_at and p.closed_at >= day_start),
        key=lambda p: p.closed_at,
    )
    in_row = 0
    for p in reversed(closed_today):
        if p.r is None or p.r >= 0:
            break
        in_row += 1
    open_ = [p for p in positions if p.closed_at is None]
    return DayLimits(
        trades_today=sum(p.opened_at >= day_start for p in positions),
        losses_in_row=in_row,
        open_risk_usd=round(sum(p.risk_usd for p in open_), 2),
        open_symbols=sorted({p.symbol for p in open_}),
    )


def current_limits(journal: Journal, cache: CandleCache, now: float) -> DayLimits:
    return day_limits([enrich(r, cache) for r in journal.positions()], settings.trading, now)


def _found(row: PositionRow | None) -> PositionRow:
    if row is None:
        raise HTTPException(404, "No existe esa posición")
    return row


@router.get("/positions")
def list_positions(request: Request) -> PositionsResponse:
    cache = get_service(request).cache
    positions = [enrich(r, cache) for r in get_journal(request).positions()]
    return PositionsResponse(
        positions=positions,
        limits=day_limits(positions, settings.trading, time.time()),
        rules=settings.trading,
    )


@router.post("/positions", status_code=201)
def open_position(request: Request, body: PositionIn) -> Position:
    body = body.model_copy(update={"symbol": clean_symbol(body.symbol)})
    sign = 1 if body.side == "long" else -1
    if sign * (body.entry - body.stop) <= 0:
        where = "debajo" if body.side == "long" else "arriba"
        raise HTTPException(422, f"El stop va {where} de la entrada")
    journal = get_journal(request)
    if any(p.symbol == body.symbol and p.closed_at is None for p in journal.positions()):
        raise HTTPException(409, f"Ya hay una posición abierta en {body.symbol}")
    row = journal.open_position(body, int(time.time()))
    return enrich(row, get_service(request).cache)


@router.patch("/positions/{position_id}")
def update_position(request: Request, position_id: int, body: PositionPatch) -> Position:
    journal = get_journal(request)
    row = _found(journal.position(position_id))
    if body.stop is not None:
        sign = 1 if row.side == "long" else -1
        if sign * (body.stop - row.stop) < 0:
            raise HTTPException(422, "El stop no se aleja nunca: solo se acerca o va a la entrada")
    row = journal.update_position(position_id, **body.model_dump(exclude_none=True))
    return enrich(row, get_service(request).cache)


@router.post("/positions/{position_id}/close")
def close_position(request: Request, position_id: int, body: CloseIn) -> Position:
    journal = get_journal(request)
    if _found(journal.position(position_id)).closed_at is not None:
        raise HTTPException(409, "La posición ya está cerrada")
    row = journal.close_position(position_id, body.exit_price, int(time.time()))
    return enrich(row, get_service(request).cache)


@router.delete("/positions/{position_id}", status_code=204)
def delete_position(request: Request, position_id: int) -> None:
    get_journal(request).delete_position(position_id)
