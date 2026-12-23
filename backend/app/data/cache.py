"""Velas, pedidos a Yahoo, símbolos y splits guardados en SQLite."""

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from app.data.provider import Split
from app.models import Candle, ListItem, Override, Timeframe

SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,
    time INTEGER NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    fetched_at INTEGER NOT NULL,
    PRIMARY KEY (symbol, tf, time)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,
    requested_at INTEGER NOT NULL,
    start INTEGER NOT NULL,
    rows INTEGER NOT NULL,
    ok INTEGER NOT NULL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS fetch_log_symbol_tf ON fetch_log (symbol, tf, requested_at);

CREATE TABLE IF NOT EXISTS symbols (
    symbol TEXT PRIMARY KEY,
    added_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS lists (
    id TEXT PRIMARY KEY,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS list_items (
    list_id TEXT NOT NULL REFERENCES lists (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT,
    kind TEXT NOT NULL,
    PRIMARY KEY (list_id, symbol)
);

CREATE TABLE IF NOT EXISTS overrides (
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,
    data TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (symbol, tf)
);

CREATE TABLE IF NOT EXISTS splits (
    symbol TEXT NOT NULL,
    time INTEGER NOT NULL,
    ratio REAL NOT NULL,
    PRIMARY KEY (symbol, time)
);
"""


@dataclass(frozen=True)
class FetchAttempt:
    requested_at: int
    ok: bool
    error: str | None


class CandleCache:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # Una conexión por operación: FastAPI atiende cada pedido en otro hilo.
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def upsert(self, symbol: str, tf: Timeframe, candles: Iterable[Candle], now: int) -> int:
        """Guarda velas. La vela en curso se pisa en cada pedido hasta que cierra."""
        rows = [
            (symbol, tf.value, c.time, c.open, c.high, c.low, c.close, c.volume, now)
            for c in candles
        ]
        with self._connect() as db:
            db.executemany(
                """
                INSERT INTO candles (symbol, tf, time, open, high, low, close, volume, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (symbol, tf, time) DO UPDATE SET
                    open = excluded.open, high = excluded.high, low = excluded.low,
                    close = excluded.close, volume = excluded.volume,
                    fetched_at = excluded.fetched_at
                """,
                rows,
            )
        return len(rows)

    def get(
        self,
        symbol: str,
        tf: Timeframe,
        start: int | None = None,
        end: int | None = None,
        limit: int | None = None,
    ) -> list[Candle]:
        """Velas en [start, end), las últimas `limit` si se pasa, en orden de tiempo."""
        query = (
            "SELECT time, open, high, low, close, volume FROM candles WHERE symbol = ? AND tf = ?"
        )
        params: list = [symbol, tf.value]
        if start is not None:
            query += " AND time >= ?"
            params.append(start)
        if end is not None:
            query += " AND time < ?"
            params.append(end)
        query += " ORDER BY time DESC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with self._connect() as db:
            rows = db.execute(query, params).fetchall()
        return [c for c in (_repaired(*r) for r in reversed(rows)) if c is not None]

    def last_time(self, symbol: str, tf: Timeframe) -> int | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT MAX(time) FROM candles WHERE symbol = ? AND tf = ?", (symbol, tf.value)
            ).fetchone()
        return row[0]

    def log_fetch(
        self, symbol: str, tf: Timeframe, now: int, start: int, rows: int, error: str | None
    ) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO fetch_log (symbol, tf, requested_at, start, rows, ok, error)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (symbol, tf.value, now, start, rows, error is None, error),
            )

    def last_attempt(self, symbol: str, tf: Timeframe) -> FetchAttempt | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT requested_at, ok, error FROM fetch_log WHERE symbol = ? AND tf = ?"
                " ORDER BY requested_at DESC, id DESC LIMIT 1",
                (symbol, tf.value),
            ).fetchone()
        return FetchAttempt(row[0], bool(row[1]), row[2]) if row else None

    def last_success(self, symbol: str, tf: Timeframe) -> int | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT MAX(requested_at) FROM fetch_log WHERE symbol = ? AND tf = ? AND ok = 1",
                (symbol, tf.value),
            ).fetchone()
        return row[0]

    def apply_split(self, symbol: str, split: Split) -> bool:
        """Ajusta las velas guardadas antes del split. Devuelve False si ya se conocía.

        Solo toca las velas bajadas antes de que rigiera el split: las bajadas
        después ya vienen ajustadas de Yahoo. Es lo que permite corregir velas de
        5m y 15m que Yahoo ya no da de nuevo.
        """
        with self._connect() as db:
            known = db.execute(
                "SELECT 1 FROM splits WHERE symbol = ? AND time = ?", (symbol, split.time)
            ).fetchone()
            if known:
                return False
            db.execute(
                """
                UPDATE candles SET
                    open = open / :r, high = high / :r, low = low / :r, close = close / :r,
                    volume = volume * :r, fetched_at = :t
                WHERE symbol = :s AND time < :t AND fetched_at < :t
                """,
                {"r": split.ratio, "t": split.time, "s": symbol},
            )
            db.execute(
                "INSERT INTO splits (symbol, time, ratio) VALUES (?, ?, ?)",
                (symbol, split.time, split.ratio),
            )
        return True

    def symbols(self) -> list[str]:
        with self._connect() as db:
            rows = db.execute("SELECT symbol FROM symbols ORDER BY symbol").fetchall()
        return [r[0] for r in rows]

    def add_symbol(self, symbol: str, now: int) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO symbols (symbol, added_at) VALUES (?, ?)", (symbol, now)
            )

    def remove_symbol(self, symbol: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM symbols WHERE symbol = ?", (symbol,))

    def override(self, symbol: str, tf: Timeframe) -> Override | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT data FROM overrides WHERE symbol = ? AND tf = ?", (symbol, tf.value)
            ).fetchone()
        return Override.model_validate_json(row[0]) if row else None

    def save_override(self, symbol: str, tf: Timeframe, override: Override, now: int) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO overrides (symbol, tf, data, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (symbol, tf) DO UPDATE SET data = excluded.data, "
                "updated_at = excluded.updated_at",
                (symbol, tf.value, override.model_dump_json(), now),
            )

    def delete_override(self, symbol: str, tf: Timeframe) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM overrides WHERE symbol = ? AND tf = ?", (symbol, tf.value))

    def lists(self) -> dict[str, tuple[int, list[ListItem]]]:
        """Listas guardadas: id → (cuándo se armó, ítems en orden)."""
        with self._connect() as db:
            heads = db.execute("SELECT id, updated_at FROM lists").fetchall()
            rows = db.execute(
                "SELECT list_id, symbol, name, kind FROM list_items ORDER BY list_id, position"
            ).fetchall()
        out = {list_id: (updated, []) for list_id, updated in heads}
        for list_id, symbol, name, kind in rows:
            out[list_id][1].append(ListItem(symbol=symbol, name=name, kind=kind))
        return out

    def save_list(self, list_id: str, items: list[ListItem], now: int) -> None:
        """Reemplaza la lista entera: una lista vuelta a armar puede cambiar de acciones."""
        with self._connect() as db:
            db.execute("DELETE FROM list_items WHERE list_id = ?", (list_id,))
            db.execute(
                "INSERT INTO lists (id, updated_at) VALUES (?, ?) "
                "ON CONFLICT (id) DO UPDATE SET updated_at = excluded.updated_at",
                (list_id, now),
            )
            db.executemany(
                "INSERT OR IGNORE INTO list_items (list_id, position, symbol, name, kind) "
                "VALUES (?, ?, ?, ?, ?)",
                [(list_id, i, it.symbol, it.name, it.kind) for i, it in enumerate(items)],
            )

    def delete_list(self, list_id: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM list_items WHERE list_id = ?", (list_id,))
            db.execute("DELETE FROM lists WHERE id = ?", (list_id,))

    def all_symbols(self) -> list[str]:
        """Los símbolos propios y los de todas las listas, sin repetir."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT symbol FROM symbols UNION SELECT symbol FROM list_items ORDER BY symbol"
            ).fetchall()
        return [r[0] for r in rows]


def _repaired(
    time: int, open_: float, high: float, low: float, close: float, volume: float
) -> Candle | None:
    """La vela con los precios en 0 (o negativos) arreglados, o None si no queda ninguno.

    Yahoo a veces manda una vela con el mínimo en 0 (005930.KS) o con todo en 0 menos el
    cierre (^MERV). Sin arreglar, el zigzag marca un pivote en 0 y 1W, que cuenta en
    logaritmos, se rompe.
    """
    prices = [x for x in (open_, high, low, close) if x and x > 0]
    if not prices:
        return None
    close = close if close and close > 0 else (open_ if open_ and open_ > 0 else prices[0])
    open_ = open_ if open_ and open_ > 0 else close
    return Candle(
        time=time,
        open=open_,
        high=high if high and high > 0 else max(prices),
        low=low if low and low > 0 else min(prices),
        close=close,
        volume=volume,
    )
