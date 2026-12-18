"""Arma la app FastAPI: la API bajo /api y el frontend en /."""

import logging
import time

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import analysis, candles, health
from app.config import settings
from app.data.cache import CandleCache
from app.data.service import CandleService
from app.data.yahoo import YahooProvider

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def build_service() -> CandleService:
    cache = CandleCache(settings.db_path)
    if not cache.symbols():
        for symbol in settings.default_symbols:
            cache.add_symbol(symbol, int(time.time()))
    return CandleService(cache, YahooProvider())


def create_app(service: CandleService | None = None) -> FastAPI:
    app = FastAPI(title="StocksView")
    app.state.service = service or build_service()
    app.include_router(health.router, prefix="/api")
    app.include_router(candles.router, prefix="/api")
    app.include_router(analysis.router, prefix="/api")
    # Va último: StaticFiles en "/" atrapa todo lo que no matcheó antes.
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
    return app


app = create_app()
