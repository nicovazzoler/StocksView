"""Diario de operaciones y cambios del escáner, en la misma base que las velas."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.models import PositionIn, PositionRow, ScanEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    entry REAL NOT NULL,
    stop REAL NOT NULL,
    initial_stop REAL NOT NULL,
    target REAL,
    partial REAL,
    breakeven REAL,
    shares REAL NOT NULL,
    kind TEXT,
    setup_tf TEXT,
    note TEXT NOT NULL DEFAULT '',
    opened_at INTEGER NOT NULL,
    closed_at INTEGER,
    exit_price REAL
);

CREATE TABLE IF NOT EXISTS scan_events (
    id INTEGER PRIMARY KEY,
    time INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT,
    from_stage TEXT NOT NULL,
    to_stage TEXT NOT NULL,
    detail TEXT NOT NULL,
    price REAL
);
CREATE INDEX IF NOT EXISTS scan_events_symbol ON scan_events (symbol, id);
"""

COLUMNS = (
    "id, symbol, side, entry, stop, initial_stop, target, partial, breakeven, shares, kind, "
    "setup_tf, note, opened_at, closed_at, exit_price"
)


class Journal:
    def __init__(self, path: Path):
        self.path = path
        with self._connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    # Posiciones

    def open_position(self, p: PositionIn, now: int) -> PositionRow:
        with self._connect() as db:
            cur = db.execute(
                "INSERT INTO positions (symbol, side, entry, stop, initial_stop, target, partial, "
                "breakeven, shares, kind, setup_tf, note, opened_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    p.symbol, p.side, p.entry, p.stop, p.stop, p.target, p.partial, p.breakeven,
                    p.shares, p.kind, p.setup_tf, p.note, now,
                ),
            )  # fmt: skip
        return self.position(cur.lastrowid)

    def position(self, position_id: int) -> PositionRow | None:
        with self._connect() as db:
            row = db.execute(
                f"SELECT {COLUMNS} FROM positions WHERE id = ?", (position_id,)
            ).fetchone()
        return PositionRow(**dict(row)) if row else None

    def positions(self, limit: int = 200) -> list[PositionRow]:
        """Las abiertas primero y después las cerradas, de la más nueva a la más vieja."""
        with self._connect() as db:
            rows = db.execute(
                f"SELECT {COLUMNS} FROM positions "
                "ORDER BY closed_at IS NOT NULL, COALESCE(closed_at, opened_at) DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [PositionRow(**dict(r)) for r in rows]

    def update_position(self, position_id: int, **fields) -> PositionRow | None:
        allowed = {k: v for k, v in fields.items() if k in ("stop", "target", "note")}
        if allowed:
            sets = ", ".join(f"{k} = ?" for k in allowed)
            with self._connect() as db:
                db.execute(
                    f"UPDATE positions SET {sets} WHERE id = ?", (*allowed.values(), position_id)
                )
        return self.position(position_id)

    def close_position(self, position_id: int, exit_price: float, now: int) -> PositionRow | None:
        with self._connect() as db:
            db.execute(
                "UPDATE positions SET exit_price = ?, closed_at = ? WHERE id = ?",
                (exit_price, now, position_id),
            )
        return self.position(position_id)

    def delete_position(self, position_id: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM positions WHERE id = ?", (position_id,))

    # Cambios del escáner

    def add_event(self, event: ScanEvent) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO scan_events (time, symbol, side, from_stage, to_stage, detail, price) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    event.time, event.symbol, event.side, event.from_stage, event.to_stage,
                    event.detail, event.price,
                ),
            )  # fmt: skip

    def events(self, limit: int = 100) -> list[ScanEvent]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT id, time, symbol, side, from_stage, to_stage, detail, price "
                "FROM scan_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [ScanEvent(**dict(r)) for r in rows]

    def last_stages(self) -> dict[str, str]:
        """La última etapa anotada de cada símbolo: de dónde arranca el escáner al reiniciar."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT symbol, to_stage FROM scan_events WHERE id IN "
                "(SELECT MAX(id) FROM scan_events GROUP BY symbol)"
            ).fetchall()
        return {r["symbol"]: r["to_stage"] for r in rows}
