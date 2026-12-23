from conftest import candle, ts

from app.data.provider import Split
from app.models import Candle, ListItem, Timeframe

M5 = Timeframe.M5


def test_la_vela_en_curso_se_pisa(cache):
    t = ts("2026-12-14 15:00")
    cache.upsert("AAPL", M5, [candle(t, price=100)], now=t + 60)
    cache.upsert("AAPL", M5, [candle(t, price=101)], now=t + 120)

    stored = cache.get("AAPL", M5)
    assert len(stored) == 1
    assert stored[0].close == 101


def test_limit_devuelve_las_ultimas_en_orden(cache):
    t = ts("2026-12-14 15:00")
    cache.upsert("AAPL", M5, [candle(t + i * 300, price=i) for i in range(10)], now=t)

    stored = cache.get("AAPL", M5, limit=3)
    assert [c.close for c in stored] == [7, 8, 9]


def test_split_ajusta_solo_las_velas_bajadas_antes(cache):
    split = Split(time=ts("2026-12-10 00:00"), ratio=4.0)
    vieja = ts("2026-12-09 15:00")
    # Bajada antes del split: viene sin ajustar.
    cache.upsert("AAPL", M5, [candle(vieja, price=400, volume=10)], now=vieja)
    # Bajada después del split: Yahoo ya la mandó ajustada.
    cache.upsert(
        "AAPL", Timeframe.D1, [candle(ts("2026-12-09 00:00"), price=100)], now=split.time + 1
    )

    assert cache.apply_split("AAPL", split) is True

    m5 = cache.get("AAPL", M5)[0]
    assert (m5.close, m5.volume) == (100, 40)
    assert cache.get("AAPL", Timeframe.D1)[0].close == 100
    # El mismo split no se aplica dos veces.
    assert cache.apply_split("AAPL", split) is False
    assert cache.get("AAPL", M5)[0].close == 100


def test_ultimo_intento_y_ultimo_exito(cache):
    cache.log_fetch("AAPL", M5, now=100, start=0, rows=5, error=None)
    cache.log_fetch("AAPL", M5, now=200, start=0, rows=0, error="bloqueado")

    assert cache.last_attempt("AAPL", M5).ok is False
    assert cache.last_success("AAPL", M5) == 100


def test_simbolos(cache):
    cache.add_symbol("NU", now=1)
    cache.add_symbol("AAPL", now=1)
    cache.add_symbol("AAPL", now=2)
    assert cache.symbols() == ["AAPL", "NU"]
    cache.remove_symbol("NU")
    assert cache.symbols() == ["AAPL"]


def test_volver_a_armar_una_lista_la_reemplaza(cache):
    cache.add_symbol("NU", 0)
    cache.save_list("br", [ListItem(symbol="^BVSP", kind="index"), ListItem(symbol="VALE3.SA")], 1)
    cache.save_list("br", [ListItem(symbol="^BVSP", kind="index"), ListItem(symbol="PETR4.SA")], 2)

    updated, items = cache.lists()["br"]
    assert updated == 2
    assert [(i.symbol, i.kind) for i in items] == [("^BVSP", "index"), ("PETR4.SA", "stock")]
    # El job diario baja los propios y los de las listas.
    assert cache.all_symbols() == ["NU", "PETR4.SA", "^BVSP"]

    cache.delete_list("br")
    assert cache.lists() == {}
    assert cache.all_symbols() == ["NU"]


def test_las_velas_con_precios_en_cero_se_arreglan_al_leer(cache):
    bad = [
        Candle(time=1, open=180.5, high=187.2, low=0.0, close=180.8, volume=1),  # 005930.KS
        Candle(time=2, open=0.0, high=0.0, low=0.0, close=2848.9, volume=0),  # ^MERV
        Candle(time=3, open=0.0, high=0.0, low=0.0, close=0.0, volume=0),
    ]
    cache.upsert("X", Timeframe.W1, bad, 0)

    first, second = cache.get("X", Timeframe.W1)

    assert (first.open, first.high, first.low, first.close) == (180.5, 187.2, 180.5, 180.8)
    assert (second.open, second.high, second.low, second.close) == (2848.9,) * 4
