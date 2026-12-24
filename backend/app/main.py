"""Arma la app FastAPI: la API bajo /api y el frontend en /."""

import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import analysis, candles, health, journal, lists, scan
from app.auth import basic_auth
from app.config import settings
from app.data.cache import CandleCache
from app.data.journal import Journal
from app.data.lists import ListSource
from app.data.service import CandleService
from app.data.yahoo import YahooLists, YahooProvider
from app.mcp_server import build_mcp, mount
from app.timing import timing_middleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class _SkipHealth(logging.Filter):
    """Saca del log de uvicorn el chequeo de salud de Docker, que llega cada 5 s."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/api/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_SkipHealth())


def build_service() -> CandleService:
    cache = CandleCache(settings.db_path)
    if not cache.symbols():
        for symbol in settings.default_symbols:
            cache.add_symbol(symbol, int(time.time()))
    return CandleService(cache, YahooProvider())


def create_app(
    service: CandleService | None = None,
    lists_source: ListSource | None = None,
    seed: bool = True,
    auth: tuple[str, str] | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Al arrancar el servidor (no al importar): armar las listas tarda y va en segundo plano.
        if seed:
            threading.Thread(
                target=lists.seed_lists,
                args=(app.state.service.cache, app.state.lists_source),
                daemon=True,
            ).start()
            app.state.scanner.start()
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="StocksView", lifespan=lifespan)
    app.middleware("http")(timing_middleware)
    user, password = auth or (settings.auth_user, settings.auth_password)
    if user and password:
        app.middleware("http")(basic_auth(user, password))
    # Las velas de 1D son ~700 KB de JSON; comprimidas, ~135 KB.
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.state.service = service or build_service()
    app.state.lists_source = lists_source or YahooLists()
    app.state.journal = Journal(app.state.service.cache.path)
    app.state.scanner = scan.Scanner(
        app.state.service,
        app.state.journal,
        interval=settings.scan_minutes * 60,
        pause=settings.scan_pause,
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(candles.router, prefix="/api")
    app.include_router(analysis.router, prefix="/api")
    app.include_router(lists.router, prefix="/api")
    app.include_router(scan.router, prefix="/api")
    app.include_router(journal.router, prefix="/api")
    mcp = app.state.mcp = build_mcp(app)
    mount(app, mcp)
    # Va último: StaticFiles en "/" atrapa todo lo que no matcheó antes.
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
    return app


app = create_app()
