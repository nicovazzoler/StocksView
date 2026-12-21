"""Configuración leída de variables de entorno con prefijo STOCKSVIEW_."""

from pathlib import Path

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Guide(BaseModel):
    """Una guía de Elliott: la proporción ideal cae entre low y high.

    Fuera del rango el puntaje baja en línea recta y llega a 0 a `tolerance` de distancia.
    """

    low: float
    high: float
    tolerance: float
    weight: float


class WaveGuides(BaseModel):
    """Guías del puntaje de los conteos. Cada proporción es largo de onda / largo de onda."""

    wave2: Guide = Guide(low=0.5, high=0.618, tolerance=0.25, weight=1.0)  # 2 / 1
    wave3: Guide = Guide(low=1.618, high=1.618, tolerance=1.0, weight=1.0)  # 3 / 1
    wave4: Guide = Guide(low=0.236, high=0.382, tolerance=0.2, weight=1.0)  # 4 / 3
    wave5: Guide = Guide(low=0.618, high=1.0, tolerance=0.4, weight=0.5)  # 5 / 1
    wave_b: Guide = Guide(low=0.382, high=0.786, tolerance=0.25, weight=1.0)  # B / A
    wave_c: Guide = Guide(low=1.0, high=1.618, tolerance=0.4, weight=1.0)  # C / A
    # Alternancia entre la 2 y la 4: 1 si sus retrocesos difieren en `alternation_gap` o más.
    alternation_weight: float = 0.5
    alternation_gap: float = 0.25


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STOCKSVIEW_", env_file=".env", extra="ignore")

    db_path: Path = ROOT / "data" / "stocksview.db"
    frontend_dir: Path = ROOT / "frontend"
    # Se cargan solo si la lista está vacía (primer arranque).
    default_symbols: list[str] = ["AAPL", "NU", "EWZ"]
    wave_guides: WaveGuides = WaveGuides()


settings = Settings()
