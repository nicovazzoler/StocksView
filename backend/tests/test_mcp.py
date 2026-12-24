import json

import pytest
from mcp import Client
from test_api import FakeLists

from app.api.scan import ScanItem
from app.main import create_app
from app.models import ScanEvent

# Corre los tests async con el plugin de anyio, que viene con el SDK de MCP.
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(service):
    return create_app(service, FakeLists(), seed=False)


async def call(app, name, args=None):
    async with Client(app.state.mcp) as client:
        result = await client.call_tool(name, args or {})
    text = result.content[0].text
    return result.is_error, (text if result.is_error else json.loads(text))


async def test_expone_las_herramientas(app):
    async with Client(app.state.mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {
        "oportunidades", "cambios", "analizar", "posiciones",
        "abrir_posicion", "mover_stop", "cerrar_posicion",
    }  # fmt: skip
    assert tools["posiciones"].annotations.read_only_hint
    assert not tools["abrir_posicion"].annotations.read_only_hint


async def test_abrir_mover_y_cerrar_por_mcp(app):
    args = {"simbolo": "msft", "lado": "compra", "entrada": 480, "stop": 474, "objetivo": 495}
    error, opened = await call(app, "abrir_posicion", args)
    # Sin cantidad: el 1% de 7.000 sobre 6 de distancia.
    assert not error and (opened["symbol"], opened["shares"]) == ("MSFT", 11.67)

    error, text = await call(app, "abrir_posicion", args)
    assert error and "Ya hay una posición abierta en MSFT" in text
    error, text = await call(app, "mover_stop", {"id_posicion": opened["id"], "stop": 470})
    assert error and "no se aleja" in text

    error, moved = await call(
        app, "mover_stop", {"id_posicion": opened["id"], "a_la_entrada": True}
    )
    assert moved["stop"] == 480 and moved["risk_usd"] == 0
    error, closed = await call(
        app, "cerrar_posicion", {"id_posicion": opened["id"], "precio_salida": 492}
    )
    assert (closed["r"], closed["pnl_usd"]) == (2.0, 140.04)

    error, journal = await call(app, "posiciones")
    assert journal["limits"]["trades_today"] == 1 and journal["limits"]["open_symbols"] == []


async def test_oportunidades_filtra_por_lado_y_oculta_las_sin_setup(app):
    scanner = app.state.scanner
    scanner.items = {
        "AAA": ScanItem(symbol="AAA", side="long", stage="trigger"),
        "BBB": ScanItem(symbol="BBB", side="short", stage="zone", zone_away_pct=1.5),
        "CCC": ScanItem(symbol="CCC", side="long", stage="none"),
    }
    error, data = await call(app, "oportunidades", {"lado": "compra"})
    assert [i["symbol"] for i in data["items"]] == ["AAA"] and data["sin_setup"] == 1


async def test_cambios_de_un_simbolo(app):
    for i, symbol in enumerate(["AAA", "BBB", "AAA"]):
        app.state.journal.add_event(
            ScanEvent(
                time=i, symbol=symbol, side="long", from_stage="none", to_stage="zone", detail=""
            )
        )
    error, data = await call(app, "cambios", {"simbolo": "aaa"})
    assert [e["time"] for e in data["cambios"]] == [2, 0]
