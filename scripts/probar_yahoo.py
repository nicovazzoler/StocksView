# /// script
# requires-python = ">=3.13"
# dependencies = ["yfinance>=1.8"]
# ///
"""Prueba suelta: ¿Yahoo le responde a esta máquina?

Es lo primero que se corre en el VPS recién instalado, antes del deploy.
No necesita el repo instalado: uv run scripts/probar_yahoo.py
"""

from datetime import UTC, datetime

import yfinance as yf

yf.config.debug.hide_exceptions = False

for symbol in ["AAPL", "NU", "EWZ"]:
    for interval, period in [("1d", "1mo"), ("1h", "5d"), ("5m", "1d")]:
        try:
            frame = yf.Ticker(symbol).history(interval=interval, period=period, auto_adjust=False)
        except Exception as exc:
            print(f"FALLA {symbol} {interval}: {exc}")
            continue
        if frame.empty:
            print(f"VACÍO {symbol} {interval}")
            continue
        last = frame.index[-1].to_pydatetime().astimezone(UTC)
        delay = datetime.now(UTC) - last
        print(
            f"OK    {symbol} {interval}: {len(frame)} velas, última {last:%Y-%m-%d %H:%M} UTC "
            f"(hace {delay.total_seconds() / 60:.0f} min)"
        )
