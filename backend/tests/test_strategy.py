from datetime import datetime, timedelta, timezone

from app.models import AdvisoryAction, Candle, DataQuality, ManualPosition, Quote, RiskSettings
from app.strategy import MomentumStrategy, regular_market_open


NOW = datetime(2026, 7, 13, 14, 30, tzinfo=timezone.utc)


def make_candles():
    start = NOW - timedelta(minutes=5 * 29)
    values = []
    close = 100.0
    for index in range(29):
        close += 0.08 if index % 3 else -0.04
        values.append(Candle(symbol="SHOP.TO", timestamp=start + timedelta(minutes=5 * index), interval_minutes=5, open=close - 0.03, high=close + 0.40, low=close - 0.40, close=close, volume=1_000))
    breakout = max(item.high for item in values[-3:]) + 0.10
    values.append(Candle(symbol="SHOP.TO", timestamp=NOW, interval_minutes=5, open=breakout - 0.08, high=breakout + 0.40, low=breakout - 0.40, close=breakout, volume=2_000))
    return values


def make_quote(**changes):
    payload = dict(symbol_id=1, symbol="SHOP.TO", timestamp=NOW, received_at=NOW, last=101.5, bid=101.49, ask=101.51, volume=100_000)
    payload.update(changes)
    return Quote(**payload)


def test_market_hours_use_toronto_timezone():
    assert regular_market_open(NOW)
    assert not regular_market_open(datetime(2026, 7, 13, 22, 0, tzinfo=timezone.utc))


def test_delayed_data_is_always_hold():
    advisory = MomentumStrategy().evaluate(make_quote(delayed=True), make_candles(), RiskSettings(), now=NOW)
    assert advisory.action == AdvisoryAction.HOLD
    assert advisory.data_quality == DataQuality.DELAYED


def test_strategy_emits_complete_plan_or_explicit_risk_rejection():
    advisory = MomentumStrategy().evaluate(make_quote(), make_candles(), RiskSettings(account_value=25_000), now=NOW)
    assert advisory.setup_score >= 80
    assert advisory.action in {AdvisoryAction.BUY, AdvisoryAction.HOLD}
    if advisory.action == AdvisoryAction.BUY:
        assert advisory.entry_low < advisory.entry_high
        assert advisory.stop < advisory.entry_low
        assert advisory.target_two > advisory.target_one
        assert advisory.expires_at == NOW + timedelta(minutes=10)
    else:
        assert "STOP_DISTANCE_REJECTED" in advisory.reason_codes


def test_live_position_stop_has_exit_precedence():
    position = ManualPosition(symbol="SHOP.TO", entered_at=NOW, entry_price=101, quantity=10, stop=100, target_one=102, target_two=103)
    advisory = MomentumStrategy().evaluate_position_exit(make_quote(last=99.9, bid=99.89, ask=99.91), position, make_candles(), now=NOW)
    assert advisory.action == AdvisoryAction.SELL
    assert advisory.reason_codes == ["STOP_REACHED"]


def test_stale_position_quote_cannot_emit_sell():
    stale = NOW - timedelta(seconds=20)
    position = ManualPosition(symbol="SHOP.TO", entered_at=NOW, entry_price=101, quantity=10, stop=100, target_one=102, target_two=103)
    assert MomentumStrategy().evaluate_position_exit(make_quote(last=99.9, received_at=stale), position, make_candles(), now=NOW) is None
