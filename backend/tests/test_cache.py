from conftest import candle, ts

from app.data.provider import Split
from app.models import Timeframe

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
