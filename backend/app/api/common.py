"""Piezas que comparten los endpoints."""

import re

from fastapi import HTTPException, Request

from app.data.markets import yahoo_symbol
from app.data.service import CandleService

# Letras, números y los signos que usa Yahoo: BRK-B, PETR4.SA, ^GSPC, EURUSD=X.
SYMBOL_RE = re.compile(r"^[A-Z0-9.\-^=]{1,15}$")


def get_service(request: Request) -> CandleService:
    return request.app.state.service


def clean_symbol(symbol: str) -> str:
    symbol = yahoo_symbol(symbol.strip().upper())
    if not SYMBOL_RE.match(symbol):
        raise HTTPException(422, f"Símbolo inválido: {symbol!r}")
    return symbol
