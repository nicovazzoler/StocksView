from test_waves import TEXTBOOK, counts_for, path

from app.engine import method
from app.models import Count, Level, Pivot, Timeframe, Trigger, Wave, Zone

TF = Timeframe


def fake(type_, direction, current, zone=None):
    wave = Wave(label="1", start=0, end=1, from_=100, to=110)
    return Count(
        id=f"{type_}-{direction}-{current}",
        type=type_,
        direction=direction,
        score=0.5,
        waves=[wave],
        current=current,
        zone=zone,
        invalidation=None,
        guides=[],
    )


def levels(d1, h4=None, h1=None, m15=None):
    out = {TF.D1: Level(tf=TF.D1, counts=[d1] if d1 else [])}
    for tf, count in ((TF.H4, h4), (TF.H1, h1), (TF.M15, m15)):
        out[tf] = Level(tf=tf, counts=[count] if count else [], fit="fits" if count else "none")
    return out


def pivot(price, kind):
    return Pivot(time=0, price=price, kind=kind, index=0, confirmed=True)


def test_un_1d_bajista_solo_habilita_cortos():
    mirrored = [200 - p for p in TEXTBOOK[:5]]  # impulso bajista que va por la 5
    daily = counts_for(path(*mirrored))[0]
    assert (daily.type, daily.direction) == ("impulse", "down")

    result = method.evaluate(levels(daily), None, None)

    assert result.side == "short"
    assert result.steps[0].status == "ok"
    assert "solo cortos" in result.steps[0].detail


def test_un_abc_alcista_en_1d_corrige_una_baja():
    result = method.evaluate(levels(fake("abc", "up", "wave_C")), None, None)
    assert result.side == "short"


def test_terminada_la_5_en_1d_no_hay_tendencia():
    result = method.evaluate(levels(fake("impulse", "up", "after_5")), None, None)
    assert result.side is None
    assert [s.status for s in result.steps] == ["no", "skipped", "skipped", "skipped", "skipped"]


def test_en_plena_3_de_15m_llegue_tarde():
    chain = levels(
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_3"),
    )
    step = method.evaluate(chain, None, None).steps[1]
    assert step.status == "no" and "llegué tarde" in step.detail


def test_la_b_de_1h_espera_la_c_aunque_15m_suba():
    chain = levels(
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_4"),
        fake("abc", "down", "wave_B"),
        fake("abc", "up", "wave_C"),
    )
    step = method.evaluate(chain, None, None).steps[1]
    assert step.status == "wait" and "1h en la B" in step.detail


def test_los_cuatro_pasos_en_verde_y_el_riesgo_decide():
    zone = Zone(low=114.5, high=116.9, label="Fin de la 4", start=0)
    setup = fake("impulse", "up", "wave_4", zone=zone).model_copy(
        update={
            "waves": [
                Wave(label="1", start=0, end=1, from_=100, to=110),
                Wave(label="2", start=1, end=2, from_=110, to=104),
                Wave(label="3", start=2, end=3, from_=104, to=120),
            ]
        }
    )
    chain = levels(
        fake("impulse", "up", "wave_3"),
        setup,  # la corrección que mide el paso 3
        fake("abc", "down", "wave_C"),
        fake("impulse", "down", "wave_5"),
    )
    trigger = Trigger(high=pivot(115.8, "high"), low=pivot(115.0, "low"), close=116.0)

    result = method.evaluate(chain, trigger, 116.0)

    assert result.side == "long"
    assert [s.status for s in result.steps] == ["ok", "ok", "ok", "ok", "no"]
    # Setup de onda 5: stop en el final de la 2 y la 5 igual a la 1 desde el final de la 4.
    assert (result.plan.kind, result.plan.stop, result.plan.target) == ("wave_5", 104, 126)
    assert "paga 0,8 veces el riesgo" in result.steps[4].detail


def test_fuera_de_la_zona_espera_y_sin_ruptura_no_hay_gatillo():
    zone = Zone(low=114.5, high=116.9, label="Fin de la 4", start=0)
    chain = levels(
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_4", zone=zone),
        fake("abc", "down", "wave_C"),
        fake("impulse", "down", "wave_5"),
    )
    out = method.evaluate(chain, None, 118.0).steps
    assert out[2].status == "wait" and "fuera de la zona" in out[2].detail

    trigger = Trigger(high=pivot(116.5, "high"), low=pivot(115.0, "low"), close=116.0)
    out = method.evaluate(chain, trigger, 116.0).steps
    assert out[3].status == "wait" and "116,50" in out[3].detail


def test_si_abajo_no_encaja_corta_en_el_paso_2():
    chain = levels(fake("impulse", "up", "wave_3"))
    chain[TF.H4] = Level(
        tf=TF.H4, counts=[], fit="none", note="No encaja: nada entra en la 3 de 1D."
    )
    step = method.evaluate(chain, None, None).steps[1]
    assert step.status == "no" and "no encaja" in step.detail
