from test_waves import TEXTBOOK, path

from app.config import WaveGuides
from app.engine.edits import apply_moves, guides_with, manual_points
from app.engine.mtf import top_down
from app.engine.waves import manual_count
from app.engine.zigzag import zigzag_by_threshold
from app.models import ManualCount, Override, PivotMove, Timeframe, ZoneRange


def pivots_of(candles):
    return zigzag_by_threshold(candles, [2.0] * len(candles))


def test_mover_un_pivote_toma_el_extremo_de_la_vela_nueva():
    candles = path(*TEXTBOOK)
    pivots = pivots_of(candles)
    top = pivots[1]  # el final de la 1, un máximo

    moved, notes = apply_moves(
        candles, pivots, [PivotMove(from_time=top.time, to_time=top.time - 3600)]
    )

    assert notes == []
    assert moved[1].time == top.time - 3600
    assert moved[1].price == candles[top.index - 1].high
    assert moved[1].kind == "high"


def test_un_pivote_no_puede_pasar_a_su_vecino():
    candles = path(*TEXTBOOK)
    pivots = pivots_of(candles)
    beyond = pivots[2].time + 3600

    moved, notes = apply_moves(
        candles, pivots, [PivotMove(from_time=pivots[1].time, to_time=beyond)]
    )

    assert moved == pivots
    assert "del otro lado" in notes[0]


def test_un_movimiento_de_otro_zigzag_vuelve_como_nota():
    candles = path(*TEXTBOOK)
    pivots = pivots_of(candles)
    moved, notes = apply_moves(candles, pivots, [PivotMove(from_time=12345, to_time=0)])
    assert moved == pivots
    assert "no está en este zigzag" in notes[0]


def test_el_conteo_a_mano_se_muestra_aunque_rompa_una_regla():
    # La 4 entra en la 1: el motor lo descarta, a mano se marca como inválido.
    candles = path(100, 110, 104.5, 125, 108, 118)
    count = manual_count(pivots_of(candles), "impulse")

    assert count.manual and not count.rules_ok
    assert "4" in count.broken_rule
    assert [w.label for w in count.waves] == ["1", "2", "3", "4", "5"]


def test_el_conteo_a_mano_de_libro_cumple_las_reglas():
    count = manual_count(pivots_of(path(*TEXTBOOK)), "impulse")
    assert count.rules_ok and count.broken_rule is None
    assert (count.direction, count.current) == ("up", "after_5")


def test_un_punto_movido_se_busca_en_su_vela_nueva():
    candles = path(*TEXTBOOK)
    pivots = pivots_of(candles)
    move = PivotMove(from_time=pivots[1].time, to_time=pivots[1].time - 3600)
    moved, _ = apply_moves(candles, pivots, [move])
    chosen = ManualCount(type="abc", points=[p.time for p in pivots[:4]])

    points = manual_points(moved, chosen, [move])

    assert points is not None and points[1].time == move.to_time


def test_cambiar_una_zona_cambia_la_guia():
    zones = {
        "wave2": ZoneRange(low=0.618, high=0.382),
        "correction_zone": ZoneRange(low=0.5, high=0.786),
    }
    guides = guides_with(WaveGuides(), zones)
    assert (guides.wave2.low, guides.wave2.high) == (0.382, 0.618)
    assert guides.wave2.weight == WaveGuides().wave2.weight
    assert guides.correction_zone == (0.5, 0.786)


def test_el_conteo_a_mano_va_primero_y_encuadra_la_temporalidad_de_abajo():
    candles = path(*TEXTBOOK)
    series = {Timeframe.D1: candles, Timeframe.H4: candles}
    pivots, _ = top_down(series, atr_len=3, atr_mult=0.5)[Timeframe.D1]
    override = Override(count=ManualCount(type="impulse", points=[p.time for p in pivots[:4]]))

    out = top_down(series, atr_len=3, atr_mult=0.5, overrides={Timeframe.D1: override})
    daily, h4 = out[Timeframe.D1][1], out[Timeframe.H4][1]

    assert daily.fit == "manual" and daily.counts[0].manual
    assert daily.counts[0].current == "wave_4"
    assert h4.parent == daily.counts[0]


def test_si_el_pivote_del_conteo_a_mano_ya_no_esta_avisa():
    candles = path(*TEXTBOOK)
    override = Override(count=ManualCount(type="abc", points=[1, 2, 3]))
    _, level = top_down(
        {Timeframe.D1: candles}, atr_len=3, atr_mult=0.5, overrides={Timeframe.D1: override}
    )[Timeframe.D1]
    assert not any(c.manual for c in level.counts)
    assert "no está en este zigzag" in level.edit_notes[0]
