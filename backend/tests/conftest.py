import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

# Antes de importar app: que ningún test toque la base real.
os.environ["STOCKSVIEW_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")

from app.data.cache import CandleCache  # noqa: E402
from app.data.provider import FetchResult, ProviderError, Split  # noqa: E402
from app.data.service import CandleService  # noqa: E402
from app.models import Candle, Timeframe  # noqa: E402


def ts(text: str) -> int:
    """'2026-12-14 14:30' en UTC → segundos."""
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp())


def candle(time: int, price: float = 100.0, volume: float = 10.0) -> Candle:
    return Candle(time=time, open=price, high=price + 1, low=price - 1, close=price, volume=volume)


class FakeProvider:
    """Devuelve lo que se le carga y anota cada pedido."""

    def __init__(self):
        self.calls: list[tuple[str, Timeframe, datetime]] = []
        self.candles: list[Candle] = []
        self.splits: list[Split] = []
        self.error: str | None = None

    def fetch(self, symbol: str, tf: Timeframe, start: datetime) -> FetchResult:
        self.calls.append((symbol, tf, start))
        if self.error:
            raise ProviderError(self.error)
        return FetchResult([c for c in self.candles if c.time >= start.timestamp()], self.splits)


class Clock:
    def __init__(self, text: str):
        self.now = ts(text)

    def set(self, text: str) -> None:
        self.now = ts(text)

    def __call__(self) -> float:
        return float(self.now)


@pytest.fixture
def cache(tmp_path) -> CandleCache:
    return CandleCache(tmp_path / "candles.db")


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def clock() -> Clock:
    # Lunes 14/12/2026, 10:00 en Nueva York: mercado abierto.
    return Clock("2026-12-14 15:00")


class Later:
    """Junta los pedidos a Yahoo que van por detrás, para correrlos cuando el test quiera."""

    def __init__(self):
        self.jobs: list = []

    def __call__(self, job) -> None:
        self.jobs.append(job)

    def run(self) -> None:
        jobs, self.jobs = self.jobs, []
        for job in jobs:
            job()


@pytest.fixture
def later() -> Later:
    return Later()


@pytest.fixture
def service(cache, provider, clock, later) -> CandleService:
    return CandleService(cache, provider, clock, run_later=later)
