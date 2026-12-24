"""Servidor MCP en /mcp: el escáner, el método y el diario como herramientas para Claude.

Usa los mismos datos y reglas que la API. Las herramientas que escriben solo anotan en el
diario: no operan en ningún broker.
"""

import time
from typing import Literal

from fastapi import FastAPI, HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from app.api.analysis import mtf
from app.api.common import clean_symbol
from app.api.journal import (
    PositionPatch,
    all_positions,
    close_in,
    current_limits,
    open_in,
    update_in,
)
from app.config import settings
from app.data.markets import is_crypto
from app.models import PositionIn, Step, TradePlan

Side = Literal["compra", "venta"]
SIDES = {"compra": "long", "venta": "short"}

INSTRUCTIONS = """\
StocksView cuenta ondas de Elliott y aplica un método de 5 pasos para operar intradía:
1. tendencia (1D), 2. dónde estoy (final de una corrección, de 1D a 15m), 3. zona de Fibonacci,
4. gatillo (ruptura de un máximo o mínimo menor en 5m), 5. riesgo (stop, objetivo de al menos
2 veces el riesgo, tamaño con el 1% del capital y los límites del día).
Precios en la moneda de cada mercado; riesgo y resultados en USD. Las horas son UTC (epoch).
Abrir o cerrar una posición acá solo la anota en el diario del usuario: no opera en un broker.
Antes de abrir, cerrar o mover un stop, confirmá los números con el usuario."""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)


class Analysis(BaseModel):
    symbol: str
    price: float | None
    side: Literal["long", "short"] | None
    headline: str
    chain: list[str]
    distances: list[str]
    next: str
    steps: list[Step]
    plan: TradePlan | None


def _tool_error(err: HTTPException) -> ToolError:
    return ToolError(str(err.detail))


def build_mcp(app: FastAPI) -> MCPServer:
    """Las herramientas leen el estado de `app` al llamarse, no al armarse."""
    server = MCPServer("StocksView", instructions=INSTRUCTIONS)

    def service():
        return app.state.service

    def journal():
        return app.state.journal

    def analyze(symbol: str) -> Analysis:
        try:
            symbol = clean_symbol(symbol)
        except HTTPException as err:
            raise _tool_error(err) from err
        limits = current_limits(journal(), service().cache, time.time())
        result = mtf(service(), symbol, wait=True, limits=limits)
        if result is None:
            raise ToolError(f"No hay velas de {symbol}: ¿existe en Yahoo?")
        return Analysis(
            symbol=symbol,
            price=result.trigger.close if result.trigger else None,
            side=result.method.side,
            headline=result.summary.headline,
            chain=result.summary.chain,
            distances=result.summary.distances,
            next=result.summary.next,
            steps=result.method.steps,
            plan=result.method.plan,
        )

    @server.tool(annotations=READ)
    def oportunidades(lado: Side | None = None, incluir_sin_setup: bool = False) -> dict:
        """Lo último del escáner: en qué etapa del método está cada símbolo de las listas.

        Etapas, de más a menos avanzada: opportunity (los 5 pasos ok, con plan), trigger
        (en la zona, falta el gatillo de 5m), no_reward (todo ok pero el riesgo no da),
        zone (al final de una corrección, a zone_away_pct % de la zona), none (sin setup).
        El escáner da una vuelta cada 15 minutos; finished_at dice cuándo terminó la última.
        """
        state = app.state.scanner.state()
        items = [i for i in state.items if not lado or i.side == SIDES[lado]]
        shown = [i for i in items if incluir_sin_setup or i.stage != "none"]
        return {
            "items": [i.model_dump(exclude_none=True) for i in shown],
            "sin_setup": sum(i.stage == "none" for i in items),
            "running": state.running,
            "done": state.done,
            "total": state.total,
            "finished_at": state.finished_at,
        }

    @server.tool(annotations=READ)
    def cambios(limite: int = 30, simbolo: str | None = None) -> dict:
        """Los cambios de etapa del escáner, del más nuevo al más viejo (time en epoch UTC)."""
        events = journal().events(500 if simbolo else min(max(limite, 1), 500))
        if simbolo:
            wanted = simbolo.strip().upper()
            events = [e for e in events if e.symbol == wanted][:limite]
        return {"cambios": [e.model_dump(exclude_none=True) for e in events]}

    @server.tool(annotations=READ)
    def analizar(simbolo: str) -> Analysis:
        """El método de 5 pasos para un símbolo: dónde está parado en cada temporalidad,
        qué paso falta y, si llega, el plan con entrada, stop, objetivo y tamaño.

        Acepta tickers de Yahoo (AAPL, GGAL.BA, ^MERV, BTC-USD) y pares como BTCUSDT.
        Puede tardar unos segundos si hay que traer velas de Yahoo.
        """
        return analyze(simbolo)

    @server.tool(annotations=READ)
    def posiciones() -> dict:
        """El diario: posiciones abiertas (con el resultado ahora en R y USD) y cerradas,
        los límites del día del plan (operaciones de hoy, pérdidas seguidas, riesgo abierto)
        y las reglas de riesgo (capital, % por operación, topes)."""
        return all_positions(journal(), service().cache).model_dump(exclude_none=True)

    @server.tool(annotations=WRITE)
    def abrir_posicion(
        simbolo: str,
        lado: Side | None = None,
        entrada: float | None = None,
        stop: float | None = None,
        objetivo: float | None = None,
        cantidad: float | None = None,
        nota: str = "",
    ) -> dict:
        """Anota en el diario una posición que el usuario abrió.

        Lo que no se pasa sale del plan actual del método para ese símbolo (lado, entrada,
        stop, objetivo, parcial, cuándo mover el stop). Sin cantidad, se calcula con el 1%
        del capital. Falla si ya hay una abierta en el símbolo o el stop está del lado
        equivocado.
        """
        plan = None
        if None in (lado, entrada, stop):
            plan = analyze(simbolo).plan
            if plan is None:
                raise ToolError(f"{simbolo} no tiene plan ahora: pasá lado, entrada y stop a mano.")
        side = SIDES[lado] if lado else plan.side
        entry = entrada if entrada is not None else plan.entry
        stop_ = stop if stop is not None else plan.stop
        from_plan = plan is not None and plan.side == side
        risk = abs(entry - stop_)
        if not cantidad and not risk:
            raise ToolError("La entrada y el stop no pueden ser iguales.")
        rules = settings.trading
        shares = cantidad or rules.capital * rules.risk_pct / risk
        if not is_crypto(simbolo.upper()) and not cantidad:
            shares = round(shares, 2)
        body = PositionIn(
            symbol=simbolo,
            side=side,
            entry=entry,
            stop=stop_,
            target=objetivo if objetivo is not None else (plan.target if from_plan else None),
            partial=plan.partial if from_plan else None,
            breakeven=plan.breakeven if from_plan else None,
            shares=shares,
            kind=plan.kind if from_plan else None,
            setup_tf=plan.setup_tf if from_plan else None,
            note=nota,
        )
        try:
            return open_in(journal(), service().cache, body).model_dump(exclude_none=True)
        except HTTPException as err:
            raise _tool_error(err) from err

    @server.tool(annotations=WRITE)
    def mover_stop(id_posicion: int, stop: float | None = None, a_la_entrada: bool = False) -> dict:
        """Mueve el stop de una posición abierta: a un precio, o a la entrada con
        a_la_entrada. El stop solo se acerca, nunca se aleja."""
        if a_la_entrada:
            row = journal().position(id_posicion)
            if row is None:
                raise ToolError("No existe esa posición")
            stop = row.entry
        if stop is None:
            raise ToolError("Pasá el stop nuevo o a_la_entrada=true.")
        try:
            moved = update_in(journal(), service().cache, id_posicion, PositionPatch(stop=stop))
        except HTTPException as err:
            raise _tool_error(err) from err
        return moved.model_dump(exclude_none=True)

    @server.tool(annotations=WRITE)
    def cerrar_posicion(id_posicion: int, precio_salida: float) -> dict:
        """Cierra una posición del diario con el precio de salida. Devuelve el resultado
        en R (medido con el stop de la entrada) y en USD."""
        try:
            closed = close_in(journal(), service().cache, id_posicion, precio_salida)
        except HTTPException as err:
            raise _tool_error(err) from err
        return closed.model_dump(exclude_none=True)

    return server


def mount(app: FastAPI, server: MCPServer) -> None:
    """Suma la ruta /mcp a la app. Va antes del frontend, que atrapa todo lo demás."""
    http_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        # Sin chequeo de Host: lo protege el usuario y contraseña de la app. Un pedido con
        # Origin (un navegador desde otra página) se rechaza: los clientes MCP no lo mandan.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, validate_host=False
        ),
    )
    app.router.routes.extend(http_app.routes)
