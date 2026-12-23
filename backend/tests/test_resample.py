from conftest import candle, ts

from app.data.markets import CRYPTO, US
from app.data.resample import resample_4h


def hourly(day: str, first_utc: str, count: int):
    """`count` velas de 1h seguidas desde `first_utc` (hora UTC de las 9:30 de Nueva York)."""
    start = ts(f"{day} {first_utc}")
    return [candle(start + i * 3600, price=100 + i, volume=1) for i in range(count)]


def test_dia_normal_da_dos_velas_ancladas_a_la_apertura():
    # Invierno: 9:30 en Nueva York = 14:30 UTC. Yahoo da 7 velas: 9:30 ... 15:30.
    result = resample_4h(hourly("2026-12-14", "14:30", 7), US)

    assert [c.time for c in result] == [ts("2026-12-14 14:30"), ts("2026-12-14 18:30")]
    first, second = result
    assert (first.open, first.close, first.high, first.low) == (100, 103, 104, 99)
    assert first.volume == 4
    assert (second.open, second.close, second.volume) == (104, 106, 3)


def test_cambio_de_horario_mantiene_el_corte_en_hora_de_nueva_york():
    # El 8/3/2026 EE. UU. pasa a horario de verano: 9:30 = 13:30 UTC.
    viernes = resample_4h(hourly("2026-03-06", "14:30", 7), US)
    lunes = resample_4h(hourly("2026-03-09", "13:30", 7), US)

    assert [c.time for c in viernes] == [ts("2026-03-06 14:30"), ts("2026-03-06 18:30")]
    assert [c.time for c in lunes] == [ts("2026-03-09 13:30"), ts("2026-03-09 17:30")]


def test_media_rueda_da_una_sola_vela():
    # Viernes después de Acción de Gracias: cierra a las 13:00.
    result = resample_4h(hourly("2026-11-27", "14:30", 4), US)

    assert len(result) == 1
    assert result[0].volume == 4


def test_dias_distintos_no_se_mezclan():
    candles = hourly("2026-12-14", "14:30", 7) + hourly("2026-12-15", "14:30", 7)
    assert len(resample_4h(candles, US)) == 4


def test_cripto_corta_cada_4_horas_desde_las_0_utc_todos_los_dias():
    # Un sábado entero: 24 velas de 1h desde las 0 UTC.
    result = resample_4h(hourly("2026-12-19", "00:00", 24), CRYPTO)

    assert [c.time for c in result] == [ts(f"2026-12-19 {h:02d}:00") for h in range(0, 24, 4)]
