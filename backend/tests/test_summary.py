from test_method import fake, levels, pivot

from app.engine import method, summary
from app.models import Invalidation, Level, Timeframe, Trigger, Zone

TF = Timeframe


def build(chain, trigger=None, price=None):
    result = method.evaluate(chain, trigger, price)
    return summary.build(chain, result, trigger, price)


def test_la_cadena_se_lee_de_arriba_hacia_abajo():
    chain = levels(fake("impulse", "up", "wave_4"), h4=fake("abc", "down", "wave_C"))
    chain[TF.H4] = chain[TF.H4].model_copy(
        update={"parent": chain[TF.D1].counts[0], "parent_tf": TF.D1}
    )

    text = build(chain).chain

    assert text[0] == "1D: impulso alcista, en la 4."
    assert text[1] == "4h: ABC bajista, en la C, dentro de la 4 de 1D."
    assert text[2] == "1h: sin conteo."


def chain_in_the_4(invalidation=None):
    """1D en la 3, 4h en la 4 (la corrección que mide el paso 3), abajo terminando."""
    zone = Zone(low=100, high=104, label="Fin de la 4", start=0)
    m15 = fake("impulse", "down", "wave_5")
    if invalidation:
        m15 = m15.model_copy(update={"invalidation": invalidation})
    return levels(
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_4", zone=zone),
        fake("abc", "down", "wave_C"),
        m15,
    )


def test_dice_cuanto_falta_para_la_zona_y_para_invalidar():
    chain = chain_in_the_4(Invalidation(price=95, rule="la 5 no puede quedar corta"))

    result = build(chain, price=110)

    assert "Le falta bajar 5,5% hasta la zona de 4h (100,00–104,00)." in result.distances
    assert any("15m se invalida en 95,00, a 13,6%" in d for d in result.distances)
    assert result.next == "Que el precio llegue a la zona 100,00–104,00."
    assert result.headline == "Solo largos · paso 3, zona: todavía no"


def test_en_el_paso_4_dice_que_nivel_romper():
    trigger = Trigger(high=pivot(103, "high"), low=pivot(100.5, "low"), close=102)
    result = build(chain_in_the_4(), trigger, price=102)
    assert "Adentro de la zona de 4h (100,00–104,00)." in result.distances
    assert result.next == "Que 5m supere 103,00 (a 1,0%)."


def test_sin_tendencia_no_hay_nada_que_esperar_abajo():
    result = build(levels(fake("impulse", "up", "after_5")))
    assert result.headline.startswith("No opero · paso 1")
    assert "1D arranque una tendencia nueva" in result.next


def test_avisa_si_hay_otra_lectura_casi_igual():
    first = fake("impulse", "up", "wave_4").model_copy(update={"score": 0.50})
    second = fake("abc", "down", "wave_C").model_copy(update={"id": "otro", "score": 0.47})
    chain = levels(first)
    chain[TF.D1] = Level(tf=TF.D1, counts=[first, second])

    assert build(chain).doubts == [
        "En 1D también puede ser ABC bajista, en la C (0,47 contra 0,50)."
    ]


def test_una_lectura_lejos_no_es_duda():
    first = fake("impulse", "up", "wave_4").model_copy(update={"score": 0.70})
    second = fake("abc", "down", "wave_C").model_copy(update={"id": "otro", "score": 0.40})
    chain = levels(first)
    chain[TF.D1] = Level(tf=TF.D1, counts=[first, second])
    assert build(chain).doubts == []


def chain_in_the_2():
    """1D en la 3; 4h en la 2 de un impulso alcista (setup de onda 3); abajo terminando."""
    zone = Zone(low=104, high=106, label="Fin de la 2", start=0)
    return levels(
        fake("impulse", "up", "wave_3"),
        fake("impulse", "up", "wave_2", zone=zone),  # la 1: 100 → 110
        fake("abc", "down", "wave_C"),
        fake("impulse", "down", "wave_5"),
    )


def test_con_los_5_pasos_en_verde_es_una_oportunidad_con_stop_y_objetivo():
    trigger = Trigger(high=pivot(105.8, "high"), low=pivot(105.0, "low"), close=106.0)

    text = build(chain_in_the_2(), trigger, 106.0)

    assert text.headline == "Oportunidad de compra (largo) · los 5 pasos en verde"
    assert "stop 100,00 y objetivo 122,18" in text.next
    assert "La mitad sale en 116,00" in text.next
    assert "Si pasa 110,00, el stop va a la entrada" in text.next


def test_antes_del_gatillo_ya_dice_stop_y_objetivo():
    trigger = Trigger(high=pivot(106.5, "high"), low=pivot(105.0, "low"), close=106.0)

    text = build(chain_in_the_2(), trigger, 106.0)

    assert "Que 5m supere 106,50" in text.next
    assert "Si rompe: stop 100,00" in text.next
