"""Arma la app FastAPI: la API bajo /api y el frontend en /."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import health
from app.config import settings


def create_app() -> FastAPI:
    app = FastAPI(title="StocksView")
    app.include_router(health.router, prefix="/api")
    # Va último: StaticFiles en "/" atrapa todo lo que no matcheó antes.
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
    return app


app = create_app()
