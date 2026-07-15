from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

import asyncpg

from .models import Advisory, Candle, ManualPosition, RiskSettings, WatchlistItem


SCHEMA = """
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY,
    symbol_id BIGINT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    security_type TEXT NOT NULL,
    listing_exchange TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL,
    time TIMESTAMPTZ NOT NULL,
    interval_minutes SMALLINT NOT NULL,
    open DOUBLE PRECISION NOT NULL,
    high DOUBLE PRECISION NOT NULL,
    low DOUBLE PRECISION NOT NULL,
    close DOUBLE PRECISION NOT NULL,
    volume BIGINT NOT NULL,
    vwap DOUBLE PRECISION,
    PRIMARY KEY(symbol, time, interval_minutes)
);
CREATE INDEX IF NOT EXISTS candles_lookup ON candles(symbol, interval_minutes, time DESC);
CREATE TABLE IF NOT EXISTS advisories (
    id UUID PRIMARY KEY,
    symbol TEXT NOT NULL,
    action TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS advisories_recent ON advisories(created_at DESC);
CREATE TABLE IF NOT EXISTS manual_positions (
    id UUID PRIMARY KEY,
    symbol TEXT NOT NULL,
    entered_at TIMESTAMPTZ NOT NULL,
    exited_at TIMESTAMPTZ,
    payload JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS open_positions ON manual_positions(symbol) WHERE exited_at IS NULL;
CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb
);
"""


class PostgresStore:
    def __init__(self, database_url: str):
        self.database_url = database_url
        self.pool: asyncpg.Pool | None = None

    async def start(self) -> None:
        last_error: Exception | None = None
        for attempt in range(10):
            try:
                self.pool = await asyncpg.create_pool(self.database_url, min_size=1, max_size=5)
                async with self.pool.acquire() as connection:
                    await connection.execute(SCHEMA)
                return
            except Exception as exc:
                last_error = exc
                await asyncio.sleep(min(1 + attempt, 5))
        raise RuntimeError("Database did not become ready") from last_error

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    def _pool(self) -> asyncpg.Pool:
        if not self.pool:
            raise RuntimeError("Database is not connected")
        return self.pool

    async def get_setting(self, key: str, default: Any) -> Any:
        row = await self._pool().fetchrow("SELECT value FROM app_settings WHERE key=$1", key)
        if not row:
            return default
        value = row["value"]
        return json.loads(value) if isinstance(value, str) else value

    async def set_setting(self, key: str, value: Any) -> None:
        await self._pool().execute(
            """INSERT INTO app_settings(key, value, updated_at) VALUES($1,$2::jsonb,NOW())
               ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value, updated_at=NOW()""",
            key,
            json.dumps(value),
        )

    async def get_watchlist(self) -> list[WatchlistItem]:
        rows = await self._pool().fetch("SELECT * FROM watchlist ORDER BY created_at")
        return [WatchlistItem(**dict(row)) for row in rows]

    async def replace_watchlist(self, items: list[WatchlistItem]) -> None:
        async with self._pool().acquire() as connection:
            async with connection.transaction():
                await connection.execute("DELETE FROM watchlist")
                await connection.executemany(
                    """INSERT INTO watchlist(symbol,symbol_id,description,security_type,listing_exchange)
                       VALUES($1,$2,$3,$4,$5)""",
                    [
                        (item.symbol, item.symbol_id, item.description, item.security_type, item.listing_exchange)
                        for item in items
                    ],
                )

    async def save_candle(self, candle: Candle) -> None:
        await self._pool().execute(
            """INSERT INTO candles(symbol,time,interval_minutes,open,high,low,close,volume,vwap)
               VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)
               ON CONFLICT(symbol,time,interval_minutes) DO UPDATE SET
               high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,
               volume=EXCLUDED.volume, vwap=EXCLUDED.vwap""",
            candle.symbol,
            candle.timestamp,
            candle.interval_minutes,
            candle.open,
            candle.high,
            candle.low,
            candle.close,
            candle.volume,
            candle.vwap,
        )

    async def recent_candles(self, symbol: str, interval: int = 5, limit: int = 300) -> list[Candle]:
        rows = await self._pool().fetch(
            """SELECT symbol,time AS timestamp,interval_minutes,open,high,low,close,volume,vwap
               FROM candles WHERE symbol=$1 AND interval_minutes=$2
               ORDER BY time DESC LIMIT $3""",
            symbol,
            interval,
            limit,
        )
        return [Candle(**dict(row)) for row in reversed(rows)]

    async def save_advisory(self, advisory: Advisory) -> None:
        await self._pool().execute(
            """INSERT INTO advisories(id,symbol,action,created_at,payload)
               VALUES($1,$2,$3,$4,$5::jsonb) ON CONFLICT(id) DO NOTHING""",
            advisory.id,
            advisory.symbol,
            advisory.action.value,
            advisory.created_at,
            advisory.model_dump_json(),
        )

    async def recent_advisories(self, limit: int = 100) -> list[Advisory]:
        rows = await self._pool().fetch(
            "SELECT payload FROM advisories ORDER BY created_at DESC LIMIT $1", limit
        )
        return [
            Advisory.model_validate_json(row["payload"])
            if isinstance(row["payload"], str)
            else Advisory.model_validate(row["payload"])
            for row in rows
        ]

    async def save_position(self, position: ManualPosition) -> None:
        await self._pool().execute(
            """INSERT INTO manual_positions(id,symbol,entered_at,exited_at,payload)
               VALUES($1,$2,$3,$4,$5::jsonb)
               ON CONFLICT(id) DO UPDATE SET exited_at=EXCLUDED.exited_at,payload=EXCLUDED.payload""",
            position.id,
            position.symbol,
            position.entered_at,
            position.exited_at,
            position.model_dump_json(),
        )

    async def open_positions(self) -> list[ManualPosition]:
        rows = await self._pool().fetch(
            "SELECT payload FROM manual_positions WHERE exited_at IS NULL ORDER BY entered_at DESC"
        )
        return [
            ManualPosition.model_validate_json(row["payload"])
            if isinstance(row["payload"], str)
            else ManualPosition.model_validate(row["payload"])
            for row in rows
        ]

    async def audit(self, event_type: str, details: dict[str, Any] | None = None) -> None:
        safe_details = details or {}
        await self._pool().execute(
            "INSERT INTO audit_log(event_type,details) VALUES($1,$2::jsonb)",
            event_type,
            json.dumps(safe_details),
        )
