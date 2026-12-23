"""Símbolos del selector: los agregados a mano y las listas que se arman solas."""

import logging
import time

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.common import clean_symbol, get_service
from app.data import lists
from app.data.cache import CandleCache
from app.data.markets import yahoo_symbol
from app.data.provider import ProviderError
from app.models import ListInfo, ListItem, SearchResult, SymbolGroup

router = APIRouter()
log = logging.getLogger("stocksview.lists")
MINE = "mine"


class SymbolIn(BaseModel):
    symbol: str


def groups(cache: CandleCache) -> list[SymbolGroup]:
    """ "Mis símbolos" primero y después las listas, en el orden del catálogo."""
    mine = [ListItem(symbol=s, kind="stock") for s in cache.symbols()]
    out = [SymbolGroup(id=MINE, name="Mis símbolos", items=mine)] if mine else []
    saved = cache.lists()
    for spec in lists.SPECS.values():
        if spec.id in saved:
            updated, items = saved[spec.id]
            out.append(SymbolGroup(id=spec.id, name=spec.name, items=items, updated_at=updated))
    return out


def build_list(cache: CandleCache, source: lists.ListSource, list_id: str) -> None:
    items = lists.build(lists.SPECS[list_id], source)
    if not any(i.kind in ("stock", "crypto") for i in items):
        raise ProviderError(f"Yahoo no devolvió acciones para {lists.SPECS[list_id].name}")
    cache.save_list(list_id, items, int(time.time()))


def seed_lists(cache: CandleCache, source: lists.ListSource) -> None:
    """Arma las listas por defecto la primera vez. Si Yahoo falla, quedan para el panel."""
    if cache.lists():
        return
    for list_id in lists.DEFAULT_LISTS:
        try:
            build_list(cache, source, list_id)
        except Exception:
            log.exception("No se pudo armar la lista %s", list_id)


@router.get("/symbols")
def list_symbols(request: Request) -> list[SymbolGroup]:
    return groups(get_service(request).cache)


@router.post("/symbols", status_code=201)
def add_symbol(request: Request, body: SymbolIn) -> list[SymbolGroup]:
    cache = get_service(request).cache
    cache.add_symbol(clean_symbol(body.symbol), int(time.time()))
    return groups(cache)


@router.delete("/symbols/{symbol}")
def remove_symbol(request: Request, symbol: str) -> list[SymbolGroup]:
    cache = get_service(request).cache
    cache.remove_symbol(clean_symbol(symbol))
    return groups(cache)


# quoteType de Yahoo → tipo de la lista. Futuros, fondos y monedas quedan afuera.
SEARCH_KINDS = {"EQUITY": "stock", "ETF": "etf", "INDEX": "index", "CRYPTOCURRENCY": "crypto"}


@router.get("/search")
def search(request: Request, q: str = Query(min_length=1, max_length=40)) -> list[SearchResult]:
    """Busca en Yahoo por ticker o por nombre ("bitcoin", "petrobras")."""
    try:
        quotes = request.app.state.lists_source.search(yahoo_symbol(q.strip().upper()))
    except Exception as exc:
        log.warning("El buscador de Yahoo falló con %r: %s", q, exc)
        raise HTTPException(502, "El buscador de Yahoo no respondió") from exc
    return [
        SearchResult(
            symbol=item["symbol"],
            name=item.get("shortname") or item.get("longname"),
            kind=SEARCH_KINDS[item["quoteType"]],
            exchange=item.get("exchDisp") or item.get("exchange"),
        )
        for item in quotes
        if item.get("quoteType") in SEARCH_KINDS and item.get("symbol")
    ]


@router.get("/lists")
def list_catalog(request: Request) -> list[ListInfo]:
    """Todas las listas que se pueden armar y cuáles ya están."""
    saved = get_service(request).cache.lists()
    return [
        ListInfo(
            id=s.id,
            name=s.name,
            added=s.id in saved,
            updated_at=saved[s.id][0] if s.id in saved else None,
        )
        for s in lists.SPECS.values()
    ]


@router.post("/lists/{list_id}", status_code=201)
def add_list(request: Request, list_id: str) -> list[SymbolGroup]:
    """Arma (o vuelve a armar) una lista con lo que dice Yahoo hoy. Tarda unos segundos."""
    if list_id not in lists.SPECS:
        raise HTTPException(404, f"No existe la lista {list_id!r}")
    cache = get_service(request).cache
    try:
        build_list(cache, request.app.state.lists_source, list_id)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return groups(cache)


@router.delete("/lists/{list_id}")
def remove_list(request: Request, list_id: str) -> list[SymbolGroup]:
    cache = get_service(request).cache
    cache.delete_list(list_id)
    return groups(cache)
