"""Horarios de rueda por mercado. No contempla feriados: un feriado cuenta como
día hábil y, como mucho, se pide a Yahoo una vez de más."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Market:
    name: str
    tz: ZoneInfo
    open: time
    close: time

    def is_open(self, now: datetime) -> bool:
        local = now.astimezone(self.tz)
        return local.weekday() < 5 and self.open <= local.time() < self.close

    def is_open_ts(self, ts: float) -> bool:
        return self.is_open(datetime.fromtimestamp(ts, UTC))

    def last_close(self, now: datetime) -> datetime:
        """Último cierre de rueda en o antes de `now`."""
        local = now.astimezone(self.tz)
        day = local.date()
        while True:
            close = datetime.combine(day, self.close, self.tz)
            if day.weekday() < 5 and close <= local:
                return close
            day -= timedelta(days=1)


US = Market("US", ZoneInfo("America/New_York"), time(9, 30), time(16, 0))
# B3 cierra 17:00 o 18:00 según el horario de verano de EE. UU.: se toma el más tarde.
B3 = Market("B3", ZoneInfo("America/Sao_Paulo"), time(10, 0), time(18, 0))


def market_for(symbol: str) -> Market:
    return B3 if symbol.upper().endswith(".SA") else US
