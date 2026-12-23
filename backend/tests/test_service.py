import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from conftest import candle, ts

from app.data.provider import ProviderError, Split
from app.models import Timeframe

M5 = Timeframe.M5


def test_primera_carga_pide_todo_lo_que_da_yahoo(service, provider, clock):
    provider.candles = [candle(ts("2026-12-14 14:30"))]

    result = service.get("AAPL", M5)

    assert result.source == "yahoo"
    assert len(result.candles) == 1
    _, tf, start = provider.calls[0]
    assert tf is M5
    assert datetime.fromtimestamp(clock.now, UTC) - start == timedelta(days=59)


def test_con_mercado_abierto_no_repide_antes_de_tiempo(service, provider, clock):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    service.get("AAPL", M5)

    clock.now += 30
    assert service.get("AAPL", M5).source == "cache"
    clock.now += 60
    assert service.get("AAPL", M5).source == "yahoo"
    assert len(provider.calls) == 2


def test_al_refrescar_pide_desde_la_ultima_vela_con_margen(service, provider, clock):
    last = ts("2026-12-14 14:30")
    provider.candles = [candle(last)]
    service.get("AAPL", M5)
    clock.now += 120
    service.get("AAPL", M5)

    _, _, start = provider.calls[1]
    assert start == datetime.fromtimestamp(last, UTC) - timedelta(days=5)


def test_con_mercado_cerrado_pide_una_vez_despues_del_cierre(service, provider, clock):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    service.get("AAPL", M5)  # pedido de las 10:00 en Nueva York

    clock.set("2026-12-14 22:00")  # 17:00 en Nueva York: cerrado
    assert service.get("AAPL", M5).source == "yahoo"
    clock.now += 600
    assert service.get("AAPL", M5).source == "cache"
    clock.set("2026-12-15 03:00")
    assert service.get("AAPL", M5).source == "cache"


def test_refresh_fuerza_el_pedido(service, provider, clock):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    service.get("AAPL", M5)
    assert service.get("AAPL", M5, force=True).source == "yahoo"


def test_si_yahoo_falla_devuelve_la_base_con_aviso(service, provider, clock):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    service.get("AAPL", M5)
    provider.error = "bloqueado"
    clock.now += 120

    result = service.get("AAPL", M5)

    assert result.source == "cache"
    assert result.warning == "bloqueado"
    assert len(result.candles) == 1


def test_si_yahoo_falla_y_no_hay_base_es_error(service, provider):
    provider.error = "bloqueado"
    with pytest.raises(ProviderError):
        service.get("AAPL", M5)


def test_la_4h_se_arma_con_la_1h(service, provider):
    start = ts("2026-12-14 14:30")
    provider.candles = [candle(start + i * 3600) for i in range(7)]

    result = service.get("AAPL", Timeframe.H4)

    assert provider.calls[0][1] is Timeframe.H1
    assert [c.time for c in result.candles] == [start, ts("2026-12-14 18:30")]


def test_un_split_nuevo_corrige_las_velas_guardadas(service, provider, clock, cache):
    vieja = ts("2026-12-11 15:00")
    cache.upsert("AAPL", M5, [candle(vieja, price=400)], now=vieja)
    provider.splits = [Split(time=ts("2026-12-14 00:00"), ratio=4.0)]

    service.refresh("AAPL", Timeframe.D1)

    assert cache.get("AAPL", M5)[0].close == 100


def test_sin_esperar_devuelve_lo_guardado_y_pide_por_detras(service, provider, clock, later):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    service.get("AAPL", M5)
    clock.now += 120
    provider.candles.append(candle(ts("2026-12-14 15:00"), price=101))

    first = service.get("AAPL", M5, wait=False)
    again = service.get("AAPL", M5, wait=False)

    assert first.source == "cache" and first.refreshing
    assert len(first.candles) == 1
    # El segundo no encola otro pedido: ya hay uno en camino.
    assert again.refreshing and len(later.jobs) == 1
    assert len(provider.calls) == 1
    later.run()
    done = service.get("AAPL", M5, wait=False)
    assert len(provider.calls) == 2
    assert not done.refreshing and len(done.candles) == 2


def test_sin_esperar_avisa_si_el_pedido_de_atras_fallo(service, provider, clock, later):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    service.get("AAPL", M5)
    clock.now += 120
    provider.error = "429 Too Many Requests"
    service.get("AAPL", M5, wait=False)
    later.run()

    result = service.get("AAPL", M5, wait=False)

    assert not result.refreshing
    assert "429" in result.warning


def test_sin_velas_guardadas_espera_a_yahoo(service, provider, later):
    provider.candles = [candle(ts("2026-12-14 14:30"))]

    result = service.get("AAPL", M5, wait=False)

    assert result.source == "yahoo" and len(result.candles) == 1
    assert not later.jobs


def test_dos_pedidos_a_la_vez_de_la_misma_serie_van_una_vez_a_yahoo(service, provider):
    provider.candles = [candle(ts("2026-12-14 14:30"))]
    slow = provider.fetch

    def fetch(*args):
        time.sleep(0.2)
        return slow(*args)

    provider.fetch = fetch
    threads = [threading.Thread(target=service.get, args=("AAPL", M5)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(provider.calls) == 1
