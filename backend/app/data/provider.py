"""Contrato de una fuente de velas. Yahoo es una implementación; si deja de
andar se escribe otra con esta misma forma y el resto no se entera."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.models import Candle, Timeframe


@dataclass(frozen=True)
class Split:
    time: int  # medianoche UTC del día en que empieza a regir
    ratio: float  # 4.0 = cada acción pasó a ser 4


@dataclass
class FetchResult:
    candles: list[Candle]
    splits: list[Split] = field(default_factory=list)


class ProviderError(Exception):
    """La fuente no respondió o respondió algo inservible."""


class CandleProvider(Protocol):
    def fetch(self, symbol: str, tf: Timeframe, start: datetime) -> FetchResult:
        """Velas de `tf` desde `start` hasta ahora, con precios ajustados solo por splits.

        `tf` nunca es 4h: esa se arma con resample a partir de 1h.
        """
        ...
