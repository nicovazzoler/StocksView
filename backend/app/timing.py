"""Cuánto tarda cada pedido a la API y cuánto de eso fue esperar a Yahoo.

Queda en el log (como aviso si pasa de SLOW_SECONDS) y en el header Server-Timing, que
DevTools muestra en la pestaña Timing de cada pedido.
"""

import logging
import time
from contextvars import ContextVar

from fastapi import Request

log = logging.getLogger("stocksview.timing")
SLOW_SECONDS = 1.0

# Los segundos de cada pedido a Yahoo del request en curso. Es una lista y no un número
# porque el endpoint corre en otro hilo: la puede modificar pero no reasignar.
_yahoo: ContextVar[list[float] | None] = ContextVar("yahoo", default=None)


def record_yahoo(seconds: float) -> None:
    calls = _yahoo.get()
    if calls is not None:
        calls.append(seconds)


async def timing_middleware(request: Request, call_next):
    # El chequeo de salud de Docker llega cada 5 s: en el log solo taparía lo demás.
    if not request.url.path.startswith("/api/") or request.url.path == "/api/health":
        return await call_next(request)
    calls: list[float] = []
    token = _yahoo.set(calls)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        _yahoo.reset(token)
    total = time.perf_counter() - start
    yahoo = sum(calls)
    response.headers["Server-Timing"] = (
        f"total;dur={total * 1000:.0f}, "
        f'yahoo;dur={yahoo * 1000:.0f};desc="{len(calls)} pedidos a Yahoo"'
    )
    query = f"?{request.url.query}" if request.url.query else ""
    log.log(
        logging.WARNING if total > SLOW_SECONDS else logging.INFO,
        "%s %s%s: %.2f s (Yahoo: %d pedidos, %.2f s)",
        request.method,
        request.url.path,
        query,
        total,
        len(calls),
        yahoo,
    )
    return response
