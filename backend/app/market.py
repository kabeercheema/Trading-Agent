from __future__ import annotations

from datetime import datetime, timezone

from .models import Candle, Quote


def floor_interval(timestamp: datetime, minutes: int) -> datetime:
    utc = timestamp.astimezone(timezone.utc)
    minute = utc.minute - (utc.minute % minutes)
    return utc.replace(minute=minute, second=0, microsecond=0)


class CandleAggregator:
    """Aggregates cumulative-volume Level 1 quotes without retaining raw ticks."""

    def __init__(self):
        self._active: dict[tuple[str, int], Candle] = {}
        self._last_volume: dict[str, int] = {}
        self._last_timestamp: dict[str, datetime] = {}

    def add(self, quote: Quote) -> list[Candle]:
        last_timestamp = self._last_timestamp.get(quote.symbol)
        if last_timestamp and quote.timestamp < last_timestamp:
            return []
        self._last_timestamp[quote.symbol] = quote.timestamp
        previous_volume = self._last_volume.get(quote.symbol, quote.volume)
        volume_delta = max(0, quote.volume - previous_volume)
        self._last_volume[quote.symbol] = quote.volume
        closed: list[Candle] = []
        for interval in (1, 5):
            key = (quote.symbol, interval)
            bucket = floor_interval(quote.timestamp, interval)
            active = self._active.get(key)
            if active and bucket < active.timestamp:
                continue
            if active and bucket > active.timestamp:
                closed.append(active)
                active = None
            if active is None:
                active = Candle(
                    symbol=quote.symbol,
                    timestamp=bucket,
                    interval_minutes=interval,
                    open=quote.last,
                    high=quote.last,
                    low=quote.last,
                    close=quote.last,
                    volume=volume_delta,
                )
                self._active[key] = active
            else:
                active.high = max(active.high, quote.last)
                active.low = min(active.low, quote.last)
                active.close = quote.last
                active.volume += volume_delta
        return closed

    def seed_volume(self, symbol: str, cumulative_volume: int) -> None:
        self._last_volume[symbol] = cumulative_volume
