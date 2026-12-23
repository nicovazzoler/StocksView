"""Horarios de rueda por mercado. No contempla feriados: un feriado cuenta como
día hábil y, como mucho, se pide a Yahoo una vez de más."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

MON_FRI = frozenset(range(5))
# Arabia Saudita opera de domingo a jueves.
SUN_THU = frozenset({6, 0, 1, 2, 3})
EVERY_DAY = frozenset(range(7))


@dataclass(frozen=True)
class Market:
    name: str
    tz: ZoneInfo
    open: time
    close: time
    days: frozenset[int] = MON_FRI

    def is_open(self, now: datetime) -> bool:
        local = now.astimezone(self.tz)
        return local.weekday() in self.days and self.open <= local.time() < self.close

    def is_open_ts(self, ts: float) -> bool:
        return self.is_open(datetime.fromtimestamp(ts, UTC))

    def last_close(self, now: datetime) -> datetime:
        """Último cierre de rueda en o antes de `now`."""
        local = now.astimezone(self.tz)
        day = local.date()
        while True:
            close = datetime.combine(day, self.close, self.tz)
            if day.weekday() in self.days and close <= local:
                return close
            day -= timedelta(days=1)


def _market(name: str, tz: str, open_: str, close: str, days=MON_FRI) -> Market:
    return Market(name, ZoneInfo(tz), time.fromisoformat(open_), time.fromisoformat(close), days)


# Horario continuo de cada rueda, sin la subasta de cierre ni el almuerzo de las asiáticas.
US = _market("US", "America/New_York", "09:30", "16:00")
# B3 cierra 17:00 o 18:00 según el horario de verano de EE. UU.: se toma el más tarde.
B3 = _market("B3", "America/Sao_Paulo", "10:00", "18:00")
BYMA = _market("BYMA", "America/Argentina/Buenos_Aires", "11:00", "17:00")
TSE = _market("Tokio", "Asia/Tokyo", "09:00", "15:30")
# Las cripto operan siempre. La "rueda" va de 0 a 24 UTC: las velas de 4h cortan en 0, 4, 8…
CRYPTO = Market("Cripto", ZoneInfo("UTC"), time.min, time.max, EVERY_DAY)
# En Yahoo, una cripto es "BTC-USD". BRK-B también lleva guion, pero no termina en una moneda.
CRYPTO_RE = re.compile(r"-(USD|USDT|USDC|EUR|BTC|ETH)$")

# Sufijo de Yahoo → mercado. Sin sufijo (o uno que no está) se toma EE. UU.
SUFFIXES = {
    ".SA": B3,
    ".BA": BYMA,
    ".T": TSE,
    ".L": _market("Londres", "Europe/London", "08:00", "16:30"),
    ".DE": _market("Xetra", "Europe/Berlin", "09:00", "17:30"),
    ".PA": _market("París", "Europe/Paris", "09:00", "17:30"),
    ".AS": _market("Ámsterdam", "Europe/Amsterdam", "09:00", "17:30"),
    ".MI": _market("Milán", "Europe/Rome", "09:00", "17:30"),
    ".MC": _market("Madrid", "Europe/Madrid", "09:00", "17:30"),
    ".SW": _market("Suiza", "Europe/Zurich", "09:00", "17:30"),
    ".CO": _market("Copenhague", "Europe/Copenhagen", "09:00", "17:00"),
    ".ST": _market("Estocolmo", "Europe/Stockholm", "09:00", "17:30"),
    ".HK": _market("Hong Kong", "Asia/Hong_Kong", "09:30", "16:00"),
    ".SS": _market("Shanghái", "Asia/Shanghai", "09:30", "15:00"),
    ".SZ": _market("Shenzhen", "Asia/Shanghai", "09:30", "15:00"),
    ".TW": _market("Taiwán", "Asia/Taipei", "09:00", "13:30"),
    ".KS": _market("Corea", "Asia/Seoul", "09:00", "15:30"),
    ".NS": _market("India", "Asia/Kolkata", "09:15", "15:30"),
    ".BO": _market("India", "Asia/Kolkata", "09:15", "15:30"),
    ".SR": _market("Arabia Saudita", "Asia/Riyadh", "10:00", "15:00", SUN_THU),
    ".TO": _market("Toronto", "America/Toronto", "09:30", "16:00"),
    ".MX": _market("México", "America/Mexico_City", "08:30", "15:00"),
    ".SN": _market("Santiago", "America/Santiago", "09:30", "16:00"),
    ".AX": _market("Australia", "Australia/Sydney", "10:00", "16:00"),
}
# Los índices no llevan sufijo: van con el mercado de su país.
INDICES = {"^BVSP": B3, "^MERV": BYMA, "^N225": TSE} | {
    index: SUFFIXES[suffix]
    for index, suffix in [
        ("^MXX", ".MX"), ("^IPSA", ".SN"), ("^GSPTSE", ".TO"), ("^FTSE", ".L"),
        ("^GDAXI", ".DE"), ("^FCHI", ".PA"), ("^IBEX", ".MC"), ("^AEX", ".AS"),
        ("^SSMI", ".SW"), ("^KS11", ".KS"), ("^HSI", ".HK"), ("^TWII", ".TW"),
        ("^NSEI", ".NS"), ("^AXJO", ".AX"),
    ]
}  # fmt: skip


# Pares de exchange que Yahoo no tiene: BTCUSDT, BTC-USDT, BTC/USDT, BTC/USD.
EXCHANGE_PAIR_RE = re.compile(r"^([A-Z0-9]{2,10})(?:[-/]?(?:USDT|USDC)|/USD)$")


def yahoo_symbol(symbol: str) -> str:
    """El ticker de Yahoo para un par de exchange: BTCUSDT → BTC-USD.

    Yahoo cotiza las cripto contra el dólar; el USDT y el USDC valen un dólar (±0,1%), así
    que el gráfico es el mismo. Cualquier otro símbolo vuelve igual.
    """
    match = EXCHANGE_PAIR_RE.match(symbol)
    return f"{match[1]}-USD" if match else symbol


def is_crypto(symbol: str) -> bool:
    return bool(CRYPTO_RE.search(symbol.upper()))


def market_for(symbol: str) -> Market:
    symbol = symbol.upper()
    if is_crypto(symbol):
        return CRYPTO
    if symbol in INDICES:
        return INDICES[symbol]
    dot = symbol.rfind(".")
    return SUFFIXES.get(symbol[dot:], US) if dot > 0 else US
