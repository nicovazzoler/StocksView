"""Configuración leída de variables de entorno con prefijo STOCKSVIEW_."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STOCKSVIEW_", env_file=".env", extra="ignore")

    db_path: Path = ROOT / "data" / "stocksview.db"
    frontend_dir: Path = ROOT / "frontend"
    # Se cargan solo si la lista está vacía (primer arranque).
    default_symbols: list[str] = ["AAPL", "NU", "EWZ"]


settings = Settings()
