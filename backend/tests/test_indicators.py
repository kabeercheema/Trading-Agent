from datetime import datetime, timedelta, timezone

import pytest

from app.indicators import atr, ema, rsi, session_vwap
from app.models import Candle


def candles(count=22):
    start = datetime(2026, 7, 13, 13, 30, tzinfo=timezone.utc)
    return [
        Candle(
            symbol="SHOP.TO",
            timestamp=start + timedelta(minutes=5 * index),
            interval_minutes=5,
            open=100 + index * 0.1,
            high=100.5 + index * 0.1,
            low=99.5 + index * 0.1,
            close=100.2 + index * 0.1,
            volume=100 + index,
        )
        for index in range(count)
    ]


def test_indicator_primitives_are_deterministic():
    assert ema([1, 2, 3], 2) == pytest.approx(2.5555555)
    assert rsi([1, 2, 1, 2, 1, 2], 5) == pytest.approx(60)
    assert atr(candles(), 14) == pytest.approx(1.0)


def test_session_vwap_uses_toronto_session_date():
    data = candles()
    result = session_vwap(data)
    expected = sum(((item.high + item.low + item.close) / 3) * item.volume for item in data) / sum(item.volume for item in data)
    assert result == pytest.approx(expected)
