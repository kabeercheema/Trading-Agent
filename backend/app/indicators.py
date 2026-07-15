from __future__ import annotations

from statistics import median
from zoneinfo import ZoneInfo

from .models import Candle, IndicatorSnapshot


def ema(values: list[float], period: int) -> float:
    if not values:
        raise ValueError("EMA requires at least one value")
    multiplier = 2 / (period + 1)
    result = values[0]
    for value in values[1:]:
        result = value * multiplier + result * (1 - multiplier)
    return result


def rsi(values: list[float], period: int = 14) -> float:
    if len(values) < period + 1:
        raise ValueError("RSI requires period + 1 values")
    changes = [values[index] - values[index - 1] for index in range(1, len(values))]
    seed = changes[-period:]
    gains = sum(max(change, 0) for change in seed) / period
    losses = sum(max(-change, 0) for change in seed) / period
    if losses == 0:
        return 100.0
    return 100 - (100 / (1 + gains / losses))


def atr(candles: list[Candle], period: int = 14) -> float:
    if len(candles) < period + 1:
        raise ValueError("ATR requires period + 1 candles")
    ranges: list[float] = []
    for index in range(1, len(candles)):
        candle = candles[index]
        previous_close = candles[index - 1].close
        ranges.append(
            max(
                candle.high - candle.low,
                abs(candle.high - previous_close),
                abs(candle.low - previous_close),
            )
        )
    return sum(ranges[-period:]) / period


def session_vwap(candles: list[Candle]) -> float:
    toronto = ZoneInfo("America/Toronto")
    current_date = candles[-1].timestamp.astimezone(toronto).date()
    session = [
        candle
        for candle in candles
        if candle.timestamp.astimezone(toronto).date() == current_date
    ]
    volume = sum(candle.volume for candle in session)
    if volume <= 0:
        return session[-1].close
    weighted = sum(
        ((candle.high + candle.low + candle.close) / 3) * candle.volume
        for candle in session
    )
    return weighted / volume


def build_snapshot(candles: list[Candle], spread_fraction: float) -> IndicatorSnapshot:
    if len(candles) < 21:
        raise ValueError("At least 21 candles are required")
    closes = [candle.close for candle in candles]
    completed_before_latest = closes[:-1]
    return IndicatorSnapshot(
        vwap=session_vwap(candles),
        ema9=ema(closes, 9),
        ema20=ema(closes, 20),
        ema9_previous=ema(completed_before_latest, 9),
        ema20_previous=ema(completed_before_latest, 20),
        rsi14=rsi(closes, 14),
        atr14=atr(candles, 14),
        median_volume20=float(median(candle.volume for candle in candles[-21:-1])),
        prior_three_high=max(candle.high for candle in candles[-4:-1]),
        prior_three_low=min(candle.low for candle in candles[-4:-1]),
        swing_low5=min(candle.low for candle in candles[-5:]),
        spread_fraction=spread_fraction,
    )
