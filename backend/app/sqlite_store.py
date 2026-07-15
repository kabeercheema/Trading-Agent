from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Advisory, Candle, ManualPosition, WatchlistItem


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY, symbol_id INTEGER NOT NULL, description TEXT NOT NULL DEFAULT '',
    security_type TEXT NOT NULL, listing_exchange TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL, time TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
    open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
    volume INTEGER NOT NULL, vwap REAL, PRIMARY KEY(symbol, time, interval_minutes)
);
CREATE INDEX IF NOT EXISTS candles_lookup ON candles(symbol, interval_minutes, time DESC);
CREATE TABLE IF NOT EXISTS advisories (
    id TEXT PRIMARY KEY, symbol TEXT NOT NULL, action TEXT NOT NULL, created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS advisories_recent ON advisories(created_at DESC);
CREATE TABLE IF NOT EXISTS manual_positions (
    id TEXT PRIMARY KEY, symbol TEXT NOT NULL, entered_at TEXT NOT NULL, exited_at TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS open_positions ON manual_positions(symbol) WHERE exited_at IS NULL;
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, event_type TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '{}'
);
"""


class SqliteStore:
    """Small local-only persistence adapter for the single-user native launcher."""

    def __init__(self, path: Path):
        self.path = path
        self.connection: sqlite3.Connection | None = None

    async def start(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    async def close(self) -> None:
        if self.connection:
            self.connection.close()
            self.connection = None

    def _db(self) -> sqlite3.Connection:
        if not self.connection:
            raise RuntimeError("Database is not connected")
        return self.connection

    @staticmethod
    def _time(value: datetime | None) -> str | None:
        return value.isoformat() if value else None

    async def get_setting(self, key: str, default: Any) -> Any:
        row = self._db().execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    async def set_setting(self, key: str, value: Any) -> None:
        self._db().execute(
            """INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
            (key, json.dumps(value), datetime.now().astimezone().isoformat()),
        )
        self._db().commit()

    async def get_watchlist(self) -> list[WatchlistItem]:
        rows = self._db().execute("SELECT * FROM watchlist ORDER BY created_at").fetchall()
        return [WatchlistItem(**dict(row)) for row in rows]

    async def replace_watchlist(self, items: list[WatchlistItem]) -> None:
        db = self._db()
        with db:
            db.execute("DELETE FROM watchlist")
            db.executemany(
                """INSERT INTO watchlist(symbol,symbol_id,description,security_type,listing_exchange,created_at)
                   VALUES(?,?,?,?,?,?)""",
                [
                    (item.symbol, item.symbol_id, item.description, item.security_type,
                     item.listing_exchange, datetime.now().astimezone().isoformat())
                    for item in items
                ],
            )

    async def save_candle(self, candle: Candle) -> None:
        self._db().execute(
            """INSERT INTO candles(symbol,time,interval_minutes,open,high,low,close,volume,vwap)
               VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(symbol,time,interval_minutes) DO UPDATE SET
               high=excluded.high, low=excluded.low, close=excluded.close, volume=excluded.volume, vwap=excluded.vwap""",
            (candle.symbol, self._time(candle.timestamp), candle.interval_minutes, candle.open,
             candle.high, candle.low, candle.close, candle.volume, candle.vwap),
        )
        self._db().commit()

    async def recent_candles(self, symbol: str, interval: int = 5, limit: int = 300) -> list[Candle]:
        rows = self._db().execute(
            """SELECT symbol,time AS timestamp,interval_minutes,open,high,low,close,volume,vwap
               FROM candles WHERE symbol=? AND interval_minutes=? ORDER BY time DESC LIMIT ?""",
            (symbol, interval, limit),
        ).fetchall()
        return [Candle(**dict(row)) for row in reversed(rows)]

    async def save_advisory(self, advisory: Advisory) -> None:
        self._db().execute(
            "INSERT OR IGNORE INTO advisories(id,symbol,action,created_at,payload) VALUES(?,?,?,?,?)",
            (str(advisory.id), advisory.symbol, advisory.action.value, self._time(advisory.created_at), advisory.model_dump_json()),
        )
        self._db().commit()

    async def recent_advisories(self, limit: int = 100) -> list[Advisory]:
        rows = self._db().execute(
            "SELECT payload FROM advisories ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [Advisory.model_validate_json(row["payload"]) for row in rows]

    async def save_position(self, position: ManualPosition) -> None:
        self._db().execute(
            """INSERT INTO manual_positions(id,symbol,entered_at,exited_at,payload) VALUES(?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET exited_at=excluded.exited_at,payload=excluded.payload""",
            (str(position.id), position.symbol, self._time(position.entered_at),
             self._time(position.exited_at), position.model_dump_json()),
        )
        self._db().commit()

    async def open_positions(self) -> list[ManualPosition]:
        rows = self._db().execute(
            "SELECT payload FROM manual_positions WHERE exited_at IS NULL ORDER BY entered_at DESC"
        ).fetchall()
        return [ManualPosition.model_validate_json(row["payload"]) for row in rows]

    async def audit(self, event_type: str, details: dict[str, Any] | None = None) -> None:
        self._db().execute(
            "INSERT INTO audit_log(created_at,event_type,details) VALUES(?,?,?)",
            (datetime.now().astimezone().isoformat(), event_type, json.dumps(details or {})),
        )
        self._db().commit()
