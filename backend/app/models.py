from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator


class AdvisoryAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class DataQuality(str, Enum):
    LIVE = "LIVE"
    DELAYED = "DELAYED"
    STALE = "STALE"
    REPLAY = "REPLAY"
    WARMING = "WARMING"
    CLOSED = "CLOSED"
    HALTED = "HALTED"


class ConnectionState(str, Enum):
    LOCKED = "LOCKED"
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    DEGRADED = "DEGRADED"
    ERROR = "ERROR"


class Quote(BaseModel):
    schema_version: str = "1.0"
    symbol_id: int
    symbol: str
    timestamp: datetime
    received_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    last: float = Field(gt=0)
    last_size: int = Field(default=0, ge=0)
    bid: float = Field(default=0, ge=0)
    bid_size: int = Field(default=0, ge=0)
    ask: float = Field(default=0, ge=0)
    ask_size: int = Field(default=0, ge=0)
    volume: int = Field(default=0, ge=0)
    trade_direction: str = "Equal"
    delayed: bool = False
    halted: bool = False

    @property
    def spread_fraction(self) -> float:
        midpoint = (self.bid + self.ask) / 2
        return (self.ask - self.bid) / midpoint if midpoint > 0 else 1.0


class Candle(BaseModel):
    symbol: str
    timestamp: datetime
    interval_minutes: int = Field(ge=1)
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: int = Field(default=0, ge=0)
    vwap: float | None = None


class IndicatorSnapshot(BaseModel):
    vwap: float
    ema9: float
    ema20: float
    ema9_previous: float
    ema20_previous: float
    rsi14: float
    atr14: float
    median_volume20: float
    prior_three_high: float
    prior_three_low: float
    swing_low5: float
    spread_fraction: float


class Advisory(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    schema_version: str = "1.0"
    strategy_version: str = "tsx-vwap-momentum-1.0"
    symbol: str
    action: AdvisoryAction
    reason: str
    reason_codes: list[str]
    explanations: list[str]
    created_at: datetime
    expires_at: datetime | None = None
    data_quality: DataQuality
    setup_score: int = Field(ge=0, le=100)
    entry_low: float | None = None
    entry_high: float | None = None
    stop: float | None = None
    target_one: float | None = None
    target_two: float | None = None
    risk_reward: float | None = None
    suggested_shares: int | None = None
    invalidation: str | None = None
    indicators: IndicatorSnapshot | None = None


class RiskSettings(BaseModel):
    account_value: float | None = Field(default=None, gt=0)
    risk_percent: float = Field(default=0.5, ge=0.1, le=2.0)
    sizing_enabled: bool = True
    slippage_bps: float = Field(default=5.0, ge=0, le=100)


class WatchlistItem(BaseModel):
    symbol: str
    symbol_id: int
    description: str = ""
    security_type: str = "Stock"
    listing_exchange: str = "TSX"

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()


class ManualPosition(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    symbol: str
    entered_at: datetime
    entry_price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    stop: float = Field(gt=0)
    target_one: float = Field(gt=0)
    target_two: float = Field(gt=0)
    source_advisory_id: UUID | None = None
    exited_at: datetime | None = None
    exit_price: float | None = None
    exit_reason: str | None = None


class ConnectionStatus(BaseModel):
    state: ConnectionState = ConnectionState.LOCKED
    message: str = "Vault is locked"
    connected_at: datetime | None = None
    last_quote_at: datetime | None = None
    api_server: str | None = None
    rate_limit_remaining: int | None = None


class EventEnvelope(BaseModel):
    schema_version: str = "1.0"
    type: str
    emitted_at: datetime
    data: dict[str, Any]
