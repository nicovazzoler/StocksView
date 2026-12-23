import pytest
from fastapi.testclient import TestClient
from test_api import FakeLists

from app.api.journal import day_limits
from app.config import TradingRules
from app.engine import method
from app.main import create_app
from app.models import DayLimits, Position, Timeframe, TradePlan

RULES = TradingRules()


@pytest.fixture
def client(service):
    return TestClient(create_app(service, FakeLists(), seed=False))


def long_at(client, entry=106, stop=100, **kw):
    body = {"symbol": "aapl", "side": "long", "entry": entry, "stop": stop, "shares": 10, **kw}
    return client.post("/api/positions", json=body)


def test_abrir_mover_el_stop_y_cerrar(client):
    opened = long_at(client, target=120, breakeven=110).json()
    assert opened["symbol"] == "AAPL" and opened["risk_usd"] == 60

    # El stop no se aleja nunca.
    assert client.patch(f"/api/positions/{opened['id']}", json={"stop": 99}).status_code == 422
    moved = client.patch(f"/api/positions/{opened['id']}", json={"stop": 106}).json()
    assert moved["stop"] == 106 and moved["risk_usd"] == 0

    closed = client.post(f"/api/positions/{opened['id']}/close", json={"exit_price": 118}).json()
    # El resultado en R se mide con el stop de la entrada (6 de riesgo), no con el movido.
    assert (closed["r"], closed["pnl_usd"]) == (2.0, 120.0)
    again = client.post(f"/api/positions/{opened['id']}/close", json={"exit_price": 119})
    assert again.status_code == 409


def test_una_sola_posicion_abierta_por_simbolo(client):
    assert long_at(client).status_code == 201
    assert long_at(client).status_code == 409


def test_el_stop_va_del_lado_correcto(client):
    assert long_at(client, entry=100, stop=101).status_code == 422
    short = {"symbol": "X", "side": "short", "entry": 100, "stop": 99, "shares": 1}
    assert client.post("/api/positions", json=short).status_code == 422


def test_los_limites_del_dia_salen_del_diario(client):
    long_at(client)
    data = client.get("/api/positions").json()
    assert data["limits"] == {
        "trades_today": 1,
        "losses_in_row": 0,
        "open_risk_usd": 60.0,
        "open_symbols": ["AAPL"],
    }


def position(id_, opened, closed=None, r=None):
    return Position(
        id=id_, symbol="X", side="long", entry=10, stop=9, initial_stop=9, shares=1,
        opened_at=opened, closed_at=closed, r=r, risk_usd=0 if closed else 1,
    )  # fmt: skip


def test_las_perdidas_seguidas_se_cuentan_desde_la_ultima():
    # 23/12/2026 15:00 en Buenos Aires = 18:00 UTC.
    now = 1798045200
    positions = [
        position(1, now - 3600 * 30, now - 3600 * 29, r=-1),  # ayer: no cuenta
        position(2, now - 3000, now - 2900, r=2),
        position(3, now - 2000, now - 1900, r=-1),
        position(4, now - 1000, now - 900, r=-1),
    ]
    limits = day_limits(positions, RULES, now)
    assert (limits.trades_today, limits.losses_in_row) == (3, 2)


def plan(**kw):
    base = dict(
        side="long", kind="wave_3", setup_tf=Timeframe.H1, entry=106, triggered=True, stop=100,
        stop_rule="", target=122, target_rule="", reward_risk=2.67, risk_usd=70, shares=11.67,
        notional=1237,
    )  # fmt: skip
    return TradePlan(**base | kw)


@pytest.mark.parametrize(
    ("limits", "text"),
    [
        (DayLimits(trades_today=3, losses_in_row=0, open_risk_usd=0, open_symbols=[]), "3 oper"),
        (DayLimits(trades_today=2, losses_in_row=2, open_risk_usd=0, open_symbols=[]), "2 pérd"),
        (DayLimits(trades_today=1, losses_in_row=0, open_risk_usd=300, open_symbols=[]), "tope"),
        (DayLimits(trades_today=1, losses_in_row=0, open_risk_usd=0, open_symbols=["X"]), "Ya ten"),
    ],
)
def test_el_paso_5_respeta_los_limites_del_plan(limits, text):
    status, detail = method.risk_check(plan(), RULES, limits, "X")
    assert status == "no" and text in detail


def test_sin_limites_tocados_el_paso_5_da_ok():
    limits = DayLimits(trades_today=1, losses_in_row=1, open_risk_usd=140, open_symbols=["Y"])
    assert method.risk_check(plan(), RULES, limits, "X")[0] == "ok"
