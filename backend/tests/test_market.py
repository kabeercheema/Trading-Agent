from datetime import datetime, timedelta, timezone

from app.market import CandleAggregator, floor_interval
from app.models import Quote


def quote(at, price, volume):
    return Quote(
        symbol_id=1,
        symbol="SHOP.TO",
        timestamp=at,
        received_at=at,
        last=price,
        bid=price - 0.01,
        ask=price + 0.01,
        volume=volume,
    )


def test_floor_interval_uses_utc_buckets():
    at = datetime(2026, 7, 13, 14, 7, 32, tzinfo=timezone.utc)
    assert floor_interval(at, 5) == datetime(2026, 7, 13, 14, 5, tzinfo=timezone.utc)


def test_aggregator_closes_one_and_five_minute_bars():
    aggregator = CandleAggregator()
    start = datetime(2026, 7, 13, 14, 0, tzinfo=timezone.utc)
    assert aggregator.add(quote(start, 100, 1_000)) == []
    aggregator.add(quote(start + timedelta(seconds=30), 101, 1_025))
    closed = aggregator.add(quote(start + timedelta(minutes=1), 102, 1_050))
    one_minute = next(candle for candle in closed if candle.interval_minutes == 1)
    assert (one_minute.open, one_minute.high, one_minute.close, one_minute.volume) == (100, 101, 101, 25)

    closed = aggregator.add(quote(start + timedelta(minutes=5), 103, 1_100))
    five_minute = next(candle for candle in closed if candle.interval_minutes == 5)
    assert five_minute.open == 100
    assert five_minute.close == 102
    assert five_minute.volume == 50


def test_out_of_order_quote_does_not_corrupt_volume_baseline():
    aggregator = CandleAggregator()
    start = datetime(2026, 7, 13, 14, 0, tzinfo=timezone.utc)
    aggregator.add(quote(start, 100, 1_000))
    aggregator.add(quote(start + timedelta(seconds=20), 101, 1_020))
    assert aggregator.add(quote(start + timedelta(seconds=10), 99, 900)) == []
    aggregator.add(quote(start + timedelta(seconds=40), 102, 1_030))
    closed = aggregator.add(quote(start + timedelta(minutes=1), 102, 1_040))
    assert next(candle for candle in closed if candle.interval_minutes == 1).volume == 30
