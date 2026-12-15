import math

import pandas as pd
from conftest import ts

from app.data.yahoo import frame_to_candles, frame_to_splits


def frame(index, closes, splits=None):
    n = len(closes)
    return pd.DataFrame(
        {
            "Open": closes,
            "High": [c + 1 for c in closes],
            "Low": [c - 1 for c in closes],
            "Close": closes,
            "Adj Close": [c * 0.9 for c in closes],
            "Volume": [1000] * n,
            "Dividends": [0.0] * n,
            "Stock Splits": splits or [0.0] * n,
        },
        index=index,
    )


def test_diaria_queda_a_medianoche_utc():
    # Yahoo indexa la diaria a medianoche de Nueva York (05:00 UTC en invierno).
    index = pd.DatetimeIndex(["2026-12-14", "2026-12-15"]).tz_localize("America/New_York")
    candles = frame_to_candles(frame(index, [100.0, 101.0]), intraday=False)
    assert [c.time for c in candles] == [ts("2026-12-14 00:00"), ts("2026-12-15 00:00")]


def test_intradia_conserva_la_hora_real():
    index = pd.DatetimeIndex(["2026-12-14 09:30"]).tz_localize("America/New_York")
    candles = frame_to_candles(frame(index, [100.0]), intraday=True)
    assert candles[0].time == ts("2026-12-14 14:30")


def test_usa_close_y_no_adj_close():
    index = pd.DatetimeIndex(["2026-12-14"]).tz_localize("America/New_York")
    assert frame_to_candles(frame(index, [100.0]), intraday=False)[0].close == 100.0


def test_descarta_filas_sin_precio():
    index = pd.DatetimeIndex(["2026-12-14", "2026-12-15"]).tz_localize("America/New_York")
    candles = frame_to_candles(frame(index, [100.0, math.nan]), intraday=False)
    assert len(candles) == 1


def test_lee_los_splits():
    index = pd.DatetimeIndex(["2026-12-14", "2026-12-15"]).tz_localize("America/New_York")
    splits = frame_to_splits(frame(index, [100.0, 25.0], splits=[0.0, 4.0]))
    assert [(s.time, s.ratio) for s in splits] == [(ts("2026-12-15 00:00"), 4.0)]
