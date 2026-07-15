from datetime import datetime, timedelta, timezone

import pytest

from app.models import Candle, IndicatorSnapshot, ManualPosition, Quote, RiskSettings
from app.strategy import MomentumStrategy, market_close_time, regular_market_open, tsx_holidays


SUMMER = datetime(2026, 7, 13, 14, 30, tzinfo=timezone.utc)


def candles(close=101.0, volume=1000):
    start = SUMMER - timedelta(minutes=5 * 20)
    return [Candle(symbol="BNS.TO", timestamp=start + timedelta(minutes=5 * index), interval_minutes=5, open=close, high=close + .5, low=close - .5, close=close, volume=volume) for index in range(21)]


def quote(now=SUMMER, **changes):
    values = dict(symbol_id=1, symbol="BNS.TO", timestamp=now, received_at=now, last=101, bid=100.99, ask=101.01, volume=100000)
    values.update(changes)
    return Quote(**values)


def snapshot(**changes):
    values = dict(vwap=100, ema9=101, ema20=100, ema9_previous=100.9, ema20_previous=99.9, rsi14=60, atr14=1, median_volume20=1000, prior_three_high=102, prior_three_low=99, swing_low5=100, spread_fraction=.0002)
    values.update(changes)
    return IndicatorSnapshot(**values)


def test_score_threshold_accepts_80_and_rejects_below(monkeypatch):
    # 80 = VWAP 20 + EMA 20 + RSI 15 + volume 15 + spread 10, without breakout.
    monkeypatch.setattr("app.strategy.build_snapshot", lambda *args: snapshot())
    eighty = MomentumStrategy().evaluate(quote(), candles(volume=2000), RiskSettings(), now=SUMMER)
    assert eighty.setup_score == 80

    monkeypatch.setattr("app.strategy.build_snapshot", lambda *args: snapshot(rsi14=80))
    below = MomentumStrategy().evaluate(quote(), candles(volume=2000), RiskSettings(), now=SUMMER)
    assert below.setup_score == 65
    assert below.action == "HOLD"


def test_position_sizing_applies_risk_allocation_and_liquidity_caps():
    risk = RiskSettings(account_value=10_000, risk_percent=1)
    assert MomentumStrategy._position_size(risk, entry=100, stop=99, median_five_minute_volume=100_000) == 10
    assert MomentumStrategy._position_size(risk, entry=10, stop=9.99, median_five_minute_volume=500) == 5
    assert MomentumStrategy._position_size(RiskSettings(sizing_enabled=False), 100, 99, 100_000) is None


def test_old_and_future_receipt_times_are_stale():
    strategy = MomentumStrategy()
    assert strategy.evaluate(quote(received_at=SUMMER - timedelta(seconds=11)), candles(), RiskSettings(), now=SUMMER).data_quality == "STALE"
    assert strategy.evaluate(quote(received_at=SUMMER + timedelta(seconds=3)), candles(), RiskSettings(), now=SUMMER).data_quality == "STALE"


def test_true_ema_cross_and_exit_precedence(monkeypatch):
    strategy = MomentumStrategy()
    position = ManualPosition(symbol="BNS.TO", entered_at=SUMMER, entry_price=101, quantity=1, stop=99, target_one=102, target_two=103)
    # Target two is checked before target one when both are exceeded.
    exit_plan = strategy.evaluate_position_exit(quote(last=104, bid=103.99, ask=104.01), position, candles(), now=SUMMER)
    assert exit_plan.reason_codes == ["TARGET_TWO_REACHED"]

    monkeypatch.setattr("app.strategy.build_snapshot", lambda *args: snapshot(vwap=99, ema9_previous=101, ema20_previous=100, ema9=99, ema20=100))
    crossed = strategy.evaluate_position_exit(quote(), position, candles(), now=SUMMER)
    assert crossed.reason_codes == ["EMA_BEARISH_CROSS"]


def test_toronto_market_hours_handle_dst_and_end_of_day():
    assert regular_market_open(datetime(2026, 1, 12, 15, 0, tzinfo=timezone.utc))  # 10:00 EST
    assert regular_market_open(datetime(2026, 7, 13, 14, 0, tzinfo=timezone.utc))  # 10:00 EDT
    position = ManualPosition(symbol="BNS.TO", entered_at=SUMMER, entry_price=101, quantity=1, stop=99, target_one=102, target_two=103)
    at_cutoff = datetime(2026, 7, 13, 19, 50, tzinfo=timezone.utc)
    plan = MomentumStrategy().evaluate_position_exit(quote(now=at_cutoff, received_at=at_cutoff), position, candles(), now=at_cutoff)
    assert plan.reason_codes == ["END_OF_DAY_EXIT"]


def test_tsx_holidays_suspend_regular_market_gate():
    holidays = tsx_holidays(2026)
    assert datetime(2026, 4, 3).date() in holidays  # Good Friday
    assert datetime(2026, 8, 3).date() in holidays  # Civic Holiday
    assert datetime(2026, 12, 28).date() in holidays  # Boxing Day observed
    assert not regular_market_open(datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc))


def test_christmas_eve_early_close_and_exit_cutoff():
    assert market_close_time(datetime(2026, 12, 24).date()).isoformat() == "13:00:00"
    assert regular_market_open(datetime(2026, 12, 24, 17, 30, tzinfo=timezone.utc))
    assert not regular_market_open(datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc))
    position = ManualPosition(symbol="BNS.TO", entered_at=SUMMER, entry_price=101, quantity=1, stop=99, target_one=102, target_two=103)
    cutoff = datetime(2026, 12, 24, 17, 50, tzinfo=timezone.utc)
    plan = MomentumStrategy().evaluate_position_exit(quote(now=cutoff, received_at=cutoff), position, candles(), now=cutoff)
    assert plan.reason_codes == ["END_OF_DAY_EXIT"]
