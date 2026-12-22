"""Proporciones de Fibonacci entre ondas y las zonas que salen de ellas."""


def ratio(part: float, whole: float) -> float:
    """Largo de una onda sobre el de otra. Los largos van sin signo."""
    return abs(part) / abs(whole) if whole else 0.0


def retracement(start: float, end: float, low: float, high: float) -> tuple[float, float]:
    """Precios donde un retroceso de `end` hacia `start` llega al low y al high (0,382 = 38,2%)."""
    move = end - start
    return _sorted(end - move * low, end - move * high)


def projection(origin: float, length: float, low: float, high: float) -> tuple[float, float]:
    """Precios a low y high veces `length` desde `origin`. length lleva el signo del avance."""
    return _sorted(origin + length * low, origin + length * high)


def pct(value: float) -> str:
    """0.382 → '38,2%' (como lo escribe un trader acá)."""
    text = f"{value * 100:.1f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") + "%"


def pct_range(low: float, high: float) -> str:
    if low == high:
        return pct(low)
    return f"{pct(low)[:-1]}–{pct(high)}"


def _sorted(a: float, b: float) -> tuple[float, float]:
    return (a, b) if a <= b else (b, a)
