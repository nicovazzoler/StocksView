import pytest
from conftest import candle

from app.config import TradingRules
from app.engine import method, risk
from app.models import Count, Pivot, Timeframe, Trigger, Wave

RULES = TradingRules()


def count(type_, direction, current, *points):
    labels = "12345" if type_ == "impulse" else "ABC"
    waves = [
        Wave(label=labels[i], start=i, end=i + 1, from_=a, to=b)
        for i, (a, b) in enumerate(zip(points, points[1:], strict=False))
    ]
    return Count(
        id="setup",
        type=type_,
        direction=direction,
        score=0.5,
        waves=waves,
        current=current,
        zone=None,
        invalidation=None,
        guides=[],
    )


def trigger(high=None, low=None, close=None):
    pivot = lambda p, k: Pivot(time=9, price=p, kind=k, index=0, confirmed=True)  # noqa: E731
    return Trigger(
        high=pivot(high, "high") if high else None,
        low=pivot(low, "low") if low else None,
        close=close,
    )


def test_setup_de_onda_3_en_largos():
    setup = count("impulse", "up", "wave_2", 100, 110)
    candles = [candle(5, price=105.5)]  # el mínimo de la 2 hasta ahora: 104,5

    plan = risk.plan("long", setup, Timeframe.M15, candles, trigger(high=105.8), 106, RULES)

    assert plan.kind == "wave_3" and plan.triggered and plan.entry == 106
    assert plan.stop == 100  # inicio de la 1
    assert plan.target == pytest.approx(104.5 + 1.618 * 10)
    assert plan.partial == pytest.approx(114.5)  # la mitad, en 100% de la 1
    assert plan.breakeven == 110  # al pasar el final de la 1, stop a la entrada
    assert plan.reward_risk == pytest.approx((120.68 - 106) / 6, abs=0.01)
    assert plan.risk_usd == 70 and plan.shares == pytest.approx(70 / 6, abs=0.01)


def test_setup_de_onda_3_en_cortos_es_el_espejo():
    setup = count("impulse", "down", "wave_2", 200, 190)

    plan = risk.plan("short", setup, Timeframe.M15, [], trigger(low=194.5), 194, RULES)

    assert (plan.stop, plan.breakeven) == (200, 190)
    assert plan.target == pytest.approx(194 - 16.18)


def test_fin_de_una_corrección_vuelve_al_extremo_anterior():
    setup = count("abc", "down", "wave_C", 120, 110, 115)
    candles = [candle(3, price=109)]  # la C llegó a 108

    plan = risk.plan("long", setup, Timeframe.H1, candles, trigger(high=108.9), 109.5, RULES)

    assert plan.kind == "abc_end"
    assert (plan.stop, plan.target) == (108, 120)
    assert plan.partial is None and plan.breakeven is None


def test_sin_romper_el_gatillo_la_entrada_es_el_nivel():
    setup = count("impulse", "up", "wave_2", 100, 110)

    plan = risk.plan("long", setup, Timeframe.M15, [], trigger(high=107), 106, RULES)

    assert not plan.triggered and plan.entry == 107


def test_un_impulso_a_favor_terminado_no_es_un_setup():
    setup = count("impulse", "up", "after_5", 100, 110, 105, 120, 115, 125)
    assert risk.plan("long", setup, Timeframe.M15, [], None, 124, RULES) is None


def test_el_riesgo_corta_si_el_stop_esta_muy_cerca():
    setup = count("impulse", "up", "wave_2", 105.9, 110)
    plan = risk.plan("long", setup, Timeframe.M15, [], trigger(high=105.95), 106, RULES)

    status, detail = method.risk_check(plan, RULES)

    # 70 USD con el stop a 0,10 son 700 acciones: 74.200 USD, más que 21.000.
    assert status == "no" and "Stop muy cerca" in detail


def test_el_riesgo_da_el_ok_con_el_tamano():
    setup = count("impulse", "up", "wave_2", 100, 110)
    plan = risk.plan("long", setup, Timeframe.M15, [], trigger(high=105.8), 106, RULES)

    status, detail = method.risk_check(plan, RULES)

    assert status == "ok"
    assert "Stop 100,00, objetivo 122,18" in detail and "arriesgando 70,00 USD" in detail


def test_en_cripto_el_tamano_no_se_redondea_a_cero():
    setup = count("impulse", "up", "wave_2", 60000, 70000)
    plan = risk.plan("long", setup, Timeframe.H1, [], trigger(high=64000), 64500, RULES, "unidades")

    # 70 USD con el stop a 4.500 USD: 0,01556 BTC, no 0,02.
    assert plan.shares == pytest.approx(0.01556) and plan.units == "unidades"
    assert plan.notional == pytest.approx(70 / 4500 * 64500, abs=0.01)
    assert "0,01556 unidades" in method.risk_check(plan, RULES)[1]
