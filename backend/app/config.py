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
    # Zonas que no son guías del puntaje: el largo típico de la 3 (veces la 1) y el retroceso
    # esperado después de un impulso completo.
    wave3_zone: tuple[float, float] = (1.618, 2.618)
    correction_zone: tuple[float, float] = (0.382, 0.618)
    # Alternancia entre la 2 y la 4: 1 si sus retrocesos difieren en `alternation_gap` o más.
    alternation_weight: float = 0.5
    alternation_gap: float = 0.25


class TradingRules(BaseModel):
    """Lo del plan de trading que fija el tamaño de cada operación."""

    capital: float = 7000.0
    risk_pct: float = 0.01  # riesgo por operación, sobre el capital
    max_leverage: float = 3.0  # la posición no puede pasar capital × palanca
    min_reward_risk: float = 2.0  # el objetivo tiene que dar al menos esto por cada 1 de riesgo
    max_open_risk_pct: float = 0.05  # riesgo abierto entre todas las posiciones
    max_trades_per_day: int = 3
    max_losses_in_row: int = 2  # pérdidas seguidas en el día que cortan el día
    timezone: str = "America/Argentina/Buenos_Aires"  # dónde empieza y termina "hoy"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STOCKSVIEW_", env_file=".env", extra="ignore")

    db_path: Path = ROOT / "data" / "stocksview.db"
    frontend_dir: Path = ROOT / "frontend"
    # Se cargan solo si la lista está vacía (primer arranque).
    default_symbols: list[str] = ["AAPL", "NU", "EWZ"]
    wave_guides: WaveGuides = WaveGuides()
    trading: TradingRules = TradingRules()
    # Escáner de oportunidades: cada cuánto arranca una vuelta y la pausa entre símbolos.
    scan_minutes: float = 15.0
    scan_pause: float = 1.0
    # Con los dos cargados, la app pide usuario y contraseña (ver app/auth.py).
    auth_user: str = ""
    auth_password: str = ""


settings = Settings()
