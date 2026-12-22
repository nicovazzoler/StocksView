"""Las 3 reglas del impulso y las del ABC: filtro duro, sin puntaje.

Los precios llegan "con signo": multiplicados por +1 si el conteo es alcista y por -1 si es
bajista. Así toda onda a favor sube y las reglas se escriben una sola vez.
"""

from collections.abc import Sequence

RULE_2 = "la 2 no puede pasar el inicio de la 1"
RULE_3 = "la 3 no puede ser la más corta de 1, 3 y 5"
RULE_4 = "la 4 no puede entrar en el rango de la 1"
RULE_B = "la B no puede pasar el inicio de la A"
RULE_C = "la C tiene que pasar el final de la A"


def broken_impulse_rule(v: Sequence[float]) -> str | None:
    """La primera regla que rompe el impulso v = [inicio, fin de 1, fin de 2, ...], o None.

    Con la 5 sin terminar, la 3 solo se compara con la 1.
    """
    if len(v) >= 3 and v[2] <= v[0]:
        return RULE_2
    if len(v) >= 4:
        w1, w3 = v[1] - v[0], v[3] - v[2]
        w5 = v[5] - v[4] if len(v) == 6 else None
        if w3 < w1 and (w5 is None or w3 < w5):
            return RULE_3
    if len(v) >= 5 and v[4] <= v[1]:
        return RULE_4
    return None


def broken_abc_rule(v: Sequence[float]) -> str | None:
    """La primera regla que rompe el ABC v = [inicio, fin de A, fin de B, fin de C], o None.

    Es el zigzag simple (5-3-5). Las planas y los triángulos son otros candidatos.
    """
    if len(v) >= 3 and v[2] <= v[0]:
        return RULE_B
    if len(v) == 4 and v[3] <= v[1]:
        return RULE_C
    return None
