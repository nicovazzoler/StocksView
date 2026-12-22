"""Baja las velas del día de todos los símbolos para ir juntando historia.

Yahoo solo da 60 días de 5m y 15m: corriendo esto todos los días después del
cierre, la base guarda más que eso. Correr con: uv run python -m app.jobs.daily
"""

import sys
import time

from app.data.provider import ProviderError
from app.main import build_service
from app.models import Timeframe

# 1D va primero: es la que trae los splits y ajusta lo que ya estaba guardado.
TIMEFRAMES = [Timeframe.D1, Timeframe.W1, Timeframe.H1, Timeframe.M15, Timeframe.M5]
# Con las listas son unos 100 símbolos: sin pausa Yahoo empieza a responder 429.
PAUSE_SECONDS = 1.0


def main() -> int:
    service = build_service()
    failures = 0
    for symbol in service.cache.all_symbols():
        time.sleep(PAUSE_SECONDS)
        for tf in TIMEFRAMES:
            try:
                service.refresh(symbol, tf, force=True)
            except ProviderError:
                failures += 1
    print(f"Listo: {failures} pedidos fallaron.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
