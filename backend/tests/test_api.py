import pytest
from conftest import candle, ts
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(service):
    return TestClient(create_app(service))


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_sirve_el_frontend(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "StocksView" in response.text


def test_velas(client, provider):
    provider.candles = [candle(ts("2026-12-14 14:30"))]

    body = client.get("/api/candles", params={"symbol": "aapl", "tf": "5m"}).json()

    assert body["symbol"] == "AAPL"
    assert body["source"] == "yahoo"
    assert body["market_open"] is True
    assert body["candles"][0]["close"] == 100


def test_temporalidad_invalida(client):
    assert client.get("/api/candles", params={"symbol": "AAPL", "tf": "2h"}).status_code == 422


def test_simbolo_invalido(client):
    assert client.get("/api/candles", params={"symbol": "AA PL", "tf": "1D"}).status_code == 422


def test_yahoo_caido_sin_base_da_502(client, provider):
    provider.error = "bloqueado"
    response = client.get("/api/candles", params={"symbol": "AAPL", "tf": "1D"})
    assert response.status_code == 502


def test_alta_y_baja_de_simbolos(client):
    assert client.post("/api/symbols", json={"symbol": "petr4.sa"}).status_code == 201
    assert "PETR4.SA" in client.get("/api/symbols").json()
    assert "PETR4.SA" not in client.delete("/api/symbols/PETR4.SA").json()


def test_analisis_devuelve_los_pivotes(client, provider):
    # Sube 20 días y baja 20: el zigzag tiene que marcar el máximo del medio.
    prices = [100 + i for i in range(20)] + [119 - i for i in range(20)]
    day = 86_400
    provider.candles = [candle(ts("2026-10-01 00:00") + i * day, p) for i, p in enumerate(prices)]

    body = client.get(
        "/api/analysis", params={"symbol": "AAPL", "tf": "1D", "atr_len": 5, "atr_mult": 2}
    ).json()

    assert body["atr_mult"] == 2
    top = max(body["pivots"], key=lambda p: p["price"])
    assert top["kind"] == "high"
    assert top["price"] == 120  # máximo de la vela de 119
    assert top["confirmed"] is True
    assert body["pivots"][-1]["confirmed"] is False


def test_analisis_devuelve_conteos(client, provider):
    # Impulso alcista armado con velas de 1 de rango: 1 a 110, 2 a 104,5 y 3 a 120,68.
    points = [100, 110, 104.5, 120.68, 117.5]
    prices = [points[0]]
    for a, b in zip(points, points[1:], strict=False):
        prices += [a + (b - a) * k / 8 for k in range(1, 9)]
    day = 86_400
    provider.candles = [candle(ts("2026-10-01 00:00") + i * day, p) for i, p in enumerate(prices)]

    body = client.get(
        "/api/analysis", params={"symbol": "AAPL", "tf": "1D", "atr_len": 3, "atr_mult": 2}
    ).json()

    assert 1 <= len(body["counts"]) <= 3
    count = body["counts"][0]
    assert {"id", "type", "direction", "score", "waves", "current", "zone", "invalidation"} <= set(
        count
    )
    # "from" es palabra reservada en Python: el modelo usa from_ y la API manda "from".
    assert set(count["waves"][0]) == {"label", "start", "end", "from", "to"}


def test_analisis_valida_el_multiplicador(client):
    params = {"symbol": "AAPL", "tf": "1D", "atr_mult": 0}
    assert client.get("/api/analysis", params=params).status_code == 422


def test_analisis_mtf_devuelve_niveles_y_metodo(client, provider):
    prices = [100 + i for i in range(20)] + [119 - i for i in range(20)]
    day = 86_400
    provider.candles = [candle(ts("2026-10-01 00:00") + i * day, p) for i, p in enumerate(prices)]

    body = client.get("/api/analysis/mtf", params={"symbol": "AAPL", "atr_len": 5}).json()

    assert [s["number"] for s in body["method"]["steps"]] == [1, 2, 3, 4, 5]
    assert {level["tf"] for level in body["levels"]} <= {"1W", "1D", "4h", "1h", "15m"}


def test_en_5m_no_se_cuentan_ondas(client, provider):
    provider.candles = [candle(ts("2026-12-14 14:30") + i * 300, 100 + i % 7) for i in range(60)]
    body = client.get("/api/analysis", params={"symbol": "AAPL", "tf": "5m", "atr_len": 5}).json()
    assert body["counts"] == []
    assert "5m no se cuentan" in body["note"]
    assert "high" in body["trigger"]
