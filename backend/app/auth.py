"""Usuario y contraseña para toda la app (HTTP Basic), si están configurados.

El navegador muestra su propio cuadro de login y después manda las credenciales solo en
cada pedido, también en los fetch de la página. Sin HTTPS viajan sin cifrar: conviene una
contraseña que no se use en otro lado.
"""

import base64
import binascii
import secrets

from fastapi import Request
from fastapi.responses import Response

# Docker chequea la salud sin credenciales.
OPEN_PATHS = {"/api/health"}


def basic_auth(user: str, password: str):
    expected = (user.encode(), password.encode())

    async def middleware(request: Request, call_next):
        if request.url.path in OPEN_PATHS or _valid(request.headers.get("authorization"), expected):
            return await call_next(request)
        return Response(
            "Hace falta usuario y contraseña",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="StocksView", charset="UTF-8"'},
        )

    return middleware


def _valid(header: str | None, expected: tuple[bytes, bytes]) -> bool:
    scheme, _, encoded = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        user, sep, password = base64.b64decode(encoded, validate=True).partition(b":")
    except (binascii.Error, ValueError):
        return False
    # Las dos comparaciones siempre, para no dar pistas por el tiempo de respuesta.
    ok_user = secrets.compare_digest(user, expected[0])
    ok_password = secrets.compare_digest(password, expected[1])
    return bool(sep) and ok_user and ok_password
