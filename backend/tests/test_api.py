import pytest
from conftest import candle, ts
from fastapi.testclient import TestClient

from app.main import create_app


class FakeLists:
    """Screener de mentira: dos clases de Petrobras, Vale, un BDR y un ADR."""

    def screen(self, region, size, offset=0):
        if offset:
            return []
        return [
            {"symbol": "AAPL34.SA", "longName": "Apple Inc.", "exchange": "SAO",
             "financialCurrency": "USD"},
            {"symbol": "PETR3.SA", "longName": "Petrobras", "exchange": "SAO",
             "averageDailyVolume3Month": 10},
            {"symbol": "PETR4.SA", "longName": "Petrobras", "exchange": "SAO",
             "averageDailyVolume3Month": 50},
            {"symbol": "VALE3.SA", "longName": "Vale S.A.", "exchange": "SAO"},
            {"symbol": "PBR", "longName": "Petrobras", "exchange": "NYQ"},
        ]  # fmt: skip

    def details(self, symbols):
        return {}

    def usd_rates(self, currencies):
        return {}

    def search(self, query):
        return [
            {"symbol": "BTC-USD", "quoteType": "CRYPTOCURRENCY", "shortname": "Bitcoin USD",
             "exchange": "CCC", "exchDisp": "CCC"},
            {"symbol": "IBIT", "quoteType": "ETF", "shortname": "iShares Bitcoin Trust ETF"},
            {"symbol": "BTC=F", "quoteType": "FUTURE", "shortname": "Bitcoin Futures"},
        ]  # fmt: skip


@pytest.fixture
def lists_source():
    return FakeLists()


@pytest.fixture
def client(service, lists_source):
    return TestClient(create_app(service, lists_source, seed=False))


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
    def mine(groups):
        return [i["symbol"] for g in groups if g["id"] == "mine" for i in g["items"]]

    assert client.post("/api/symbols", json={"symbol": "petr4.sa"}).status_code == 201
    assert "PETR4.SA" in mine(client.get("/api/symbols").json())
    assert "PETR4.SA" not in mine(client.delete("/api/symbols/PETR4.SA").json())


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


def test_cambios_a_mano_se_guardan_y_se_borran(client):
    params = {"symbol": "aapl", "tf": "1h"}
    body = {
        "moves": [{"from_time": 10, "to_time": 20}],
        "zones": {"wave2": {"low": 0.5, "high": 0.7}},
    }

    assert client.get("/api/overrides", params=params).json()["moves"] == []
    assert client.put("/api/overrides", params=params, json=body).status_code == 200
    saved = client.get("/api/overrides", params={"symbol": "AAPL", "tf": "1h"}).json()
    assert saved["moves"] == body["moves"]
    assert saved["zones"]["wave2"] == {"low": 0.5, "high": 0.7}

    assert client.delete("/api/overrides", params=params).status_code == 204
    assert client.get("/api/overrides", params=params).json()["zones"] == {}


def test_zona_invalida_da_422(client):
    body = {"zones": {"wave9": {"low": 0.5, "high": 0.7}}}
    assert (
        client.put("/api/overrides", params={"symbol": "AAPL", "tf": "1h"}, json=body).status_code
        == 422
    )


def test_el_analisis_avisa_un_cambio_que_no_se_puede_aplicar(client, provider):
    prices = [100 + i for i in range(20)] + [119 - i for i in range(20)]
    provider.candles = [
        candle(ts("2026-10-01 00:00") + i * 86_400, p) for i, p in enumerate(prices)
    ]
    params = {"symbol": "AAPL", "tf": "1D"}
    client.put("/api/overrides", params=params, json={"moves": [{"from_time": 1, "to_time": 2}]})

    body = client.get("/api/analysis", params=params | {"atr_len": 5}).json()

    assert body["override"]["moves"]
    assert "no está en este zigzag" in body["edit_notes"][0]


def test_zonas_por_defecto(client):
    zones = client.get("/api/zones").json()
    assert zones["wave2"] == {"low": 0.5, "high": 0.618}
    assert zones["correction_zone"] == {"low": 0.382, "high": 0.618}
    assert len(zones) == 7


def test_el_conteo_a_mano_sale_primero_en_el_analisis(client, provider):
    prices = (
        [100 + i for i in range(20)] + [119 - i for i in range(10)] + [110 + i for i in range(15)]
    )
    provider.candles = [
        candle(ts("2026-10-01 00:00") + i * 86_400, p) for i, p in enumerate(prices)
    ]
    params = {"symbol": "AAPL", "tf": "1D", "atr_len": 5}
    pivots = client.get("/api/analysis", params=params).json()["pivots"]
    count = {"type": "impulse", "points": [p["time"] for p in pivots[:3]]}
    client.put("/api/overrides", params=params, json={"count": count})

    body = client.get("/api/analysis", params=params).json()

    assert body["fit"] == "manual"
    assert body["counts"][0]["manual"] is True
    assert body["counts"][0]["current"] == "wave_3"


def test_armar_una_lista_de_pais(client):
    groups = client.post("/api/lists/br").json()

    brasil = next(g for g in groups if g["id"] == "br")
    assert [(i["symbol"], i["kind"]) for i in brasil["items"]] == [
        ("^BVSP", "index"),
        ("EWZ", "etf"),
        ("PETR4.SA", "stock"),  # de las dos clases, la de más volumen
        ("VALE3.SA", "stock"),
    ]
    catalog = {c["id"]: c for c in client.get("/api/lists").json()}
    assert catalog["br"]["added"] and not catalog["jp"]["added"]

    remaining = client.delete("/api/lists/br").json()
    assert all(g["id"] != "br" for g in remaining)


def test_lista_inexistente_da_404(client):
    assert client.post("/api/lists/xx").status_code == 404


def test_si_yahoo_no_trae_acciones_da_502(client, lists_source):
    lists_source.screen = lambda region, size, offset=0: []
    assert client.post("/api/lists/jp").status_code == 502
    assert all(g["id"] != "jp" for g in client.get("/api/symbols").json())


def test_las_respuestas_grandes_van_comprimidas(client, provider):
    provider.candles = [
        candle(ts("2026-12-14 15:00") + i * 300, price=100 + i % 7) for i in range(50)
    ]
    r = client.get("/api/candles?symbol=AAPL&tf=5m", headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip"


def test_cada_pedido_dice_cuanto_tardo_y_cuanto_fue_yahoo(client, provider):
    provider.candles = [candle(ts("2026-12-14 15:00"), price=100)]
    first = client.get("/api/candles?symbol=AAPL&tf=5m")
    again = client.get("/api/candles?symbol=AAPL&tf=5m")
    assert "1 pedidos a Yahoo" in first.headers["server-timing"]
    # La segunda sale de la base.
    assert "0 pedidos a Yahoo" in again.headers["server-timing"]


def test_las_velas_no_esperan_a_yahoo_si_hay_guardadas(client, provider, clock, later):
    provider.candles = [candle(ts("2026-12-14 15:00"), price=100)]
    client.get("/api/candles?symbol=AAPL&tf=5m")
    clock.now += 120

    body = client.get("/api/candles?symbol=AAPL&tf=5m").json()

    assert body["source"] == "cache" and body["refreshing"]
    assert len(later.jobs) == 1


def test_el_chequeo_de_salud_no_se_loguea(client, caplog):
    with caplog.at_level("INFO", logger="stocksview.timing"):
        client.get("/api/health")
    assert not caplog.records


def test_dice_si_yahoo_sigue_trayendo_velas_del_simbolo(client, provider, clock, later):
    provider.candles = [candle(ts("2026-12-14 15:00"), price=100)]
    client.get("/api/candles?symbol=AAPL&tf=5m")
    clock.now += 120
    client.get("/api/candles?symbol=AAPL&tf=5m")

    assert client.get("/api/candles/refreshing?symbol=AAPL").json() == {"refreshing": True}
    assert client.get("/api/candles/refreshing?symbol=MSFT").json() == {"refreshing": False}
    later.run()
    assert client.get("/api/candles/refreshing?symbol=AAPL").json() == {"refreshing": False}


def test_con_usuario_configurado_pide_login_menos_al_chequeo_de_salud(service, lists_source):
    app = TestClient(create_app(service, lists_source, seed=False, auth=("nico", "secreta")))

    assert app.get("/").status_code == 401
    assert app.get("/api/symbols").headers["www-authenticate"].startswith("Basic")
    assert app.get("/api/symbols", auth=("nico", "otra")).status_code == 401
    assert app.get("/api/symbols", auth=("nico", "secreta")).status_code == 200
    assert app.get("/", auth=("nico", "secreta")).status_code == 200
    assert app.get("/api/health").status_code == 200


def test_el_buscador_trae_cripto_y_etf_pero_no_futuros(client):
    res = client.get("/api/search", params={"q": "bitcoin"})

    assert res.status_code == 200
    assert [(r["symbol"], r["kind"]) for r in res.json()] == [
        ("BTC-USD", "crypto"),
        ("IBIT", "etf"),
    ]


def test_la_lista_de_cripto_no_le_pregunta_a_yahoo(client):
    groups = client.post("/api/lists/crypto").json()

    crypto = next(g for g in groups if g["id"] == "crypto")
    assert crypto["items"][0] == {"symbol": "BTC-USD", "name": "Bitcoin", "kind": "crypto"}


@pytest.mark.parametrize("typed", ["BTCUSDT", "btc-usdt", "BTC/USDT", "BTC/USD", "BTCUSDC"])
def test_los_pares_de_exchange_van_al_ticker_de_yahoo(client, typed):
    groups = client.post("/api/symbols", json={"symbol": typed}).json()

    mine = next(g for g in groups if g["id"] == "mine")
    assert "BTC-USD" in [i["symbol"] for i in mine["items"]]
    assert typed.upper() not in [i["symbol"] for i in mine["items"]]


def test_brk_b_y_los_tickers_comunes_no_cambian():
    from app.data.markets import yahoo_symbol

    assert [yahoo_symbol(s) for s in ("BRK-B", "AAPL", "USDT-USD", "BTC-USD")] == [
        "BRK-B",
        "AAPL",
        "USDT-USD",
        "BTC-USD",
    ]


def test_el_escaner_arranca_vacio(client):
    state = client.get("/api/scan").json()
    assert state == {"items": [], "running": False, "done": 0, "total": 0, "finished_at": None}
    assert client.post("/api/scan").status_code == 200
