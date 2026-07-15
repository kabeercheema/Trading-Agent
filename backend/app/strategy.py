from __future__ import annotations

from datetime import date, datetime, time, timedelta
from math import floor
from zoneinfo import ZoneInfo

from .indicators import build_snapshot
from .models import (
    Advisory,
    AdvisoryAction,
    Candle,
    DataQuality,
    ManualPosition,
    Quote,
    RiskSettings,
)

TORONTO = ZoneInfo("America/Toronto")


def _easter_sunday(year: int) -> date:
    """Return Gregorian Easter using the Meeus/Jones/Butcher algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    month_seed = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * month_seed) // 451
    month = (h + month_seed - 7 * m + 114) // 31
    day = ((h + month_seed - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, occurrence: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (occurrence - 1))


def _observed_days(days: list[date]) -> set[date]:
    occupied = set(days)
    observed: set[date] = set()
    for day in sorted(days):
        if day.weekday() < 5:
            continue
        candidate = day + timedelta(days=1)
        while candidate.weekday() >= 5 or candidate in occupied or candidate in observed:
            candidate += timedelta(days=1)
        observed.add(candidate)
    return occupied | observed


def tsx_holidays(year: int) -> set[date]:
    victoria_day = date(year, 5, 24)
    victoria_day -= timedelta(days=(victoria_day.weekday() - 0) % 7)
    fixed = _observed_days(
        [date(year, 1, 1), date(year, 7, 1), date(year, 12, 25), date(year, 12, 26)]
    )
    return fixed | {
        _nth_weekday(year, 2, 0, 3),
        _easter_sunday(year) - timedelta(days=2),
        victoria_day,
        _nth_weekday(year, 8, 0, 1),
        _nth_weekday(year, 9, 0, 1),
        _nth_weekday(year, 10, 0, 2),
    }


def market_close_time(day: date) -> time:
    # TMX's published calendar uses a 13:00 ET close on the last session before Christmas.
    if day.month == 12 and day.day == 24 and day.weekday() < 5:
        return time(13, 0)
    return time(16, 0)


def regular_market_open(at: datetime) -> bool:
    local = at.astimezone(TORONTO)
    return (
        local.weekday() < 5
        and local.date() not in tsx_holidays(local.year)
        and time(9, 30) <= local.time() < market_close_time(local.date())
    )


class MomentumStrategy:
    version = "tsx-vwap-momentum-1.0"

    def _quality(self, quote: Quote, now: datetime, replay: bool) -> DataQuality:
        if replay:
            return DataQuality.REPLAY
        if quote.delayed:
            return DataQuality.DELAYED
        if quote.halted:
            return DataQuality.HALTED
        quote_age = (now - quote.received_at).total_seconds()
        if quote_age < -2 or quote_age > 10:
            return DataQuality.STALE
        if not regular_market_open(now):
            return DataQuality.CLOSED
        return DataQuality.LIVE

    def evaluate(
        self,
        quote: Quote,
        candles: list[Candle],
        risk: RiskSettings,
        now: datetime | None = None,
        replay: bool = False,
    ) -> Advisory:
        now = now or datetime.now(tz=TORONTO)
        quality = self._quality(quote, now, replay)
        if quality not in (DataQuality.LIVE, DataQuality.REPLAY):
            return self._hold(quote.symbol, now, quality, f"Advisories paused: {quality.value.lower()} data")
        if len(candles) < 21:
            return self._hold(quote.symbol, now, DataQuality.WARMING, "Warming up indicators")
        if quote.bid <= 0 or quote.ask <= 0 or quote.spread_fraction > 0.0025:
            return self._hold(quote.symbol, now, quality, "Liquidity gate not met")

        snapshot = build_snapshot(candles, quote.spread_fraction)
        latest = candles[-1]
        reasons: list[str] = []
        explanations: list[str] = []
        score = 0

        if latest.close > snapshot.vwap:
            score += 20
            reasons.append("ABOVE_VWAP")
            explanations.append("Price is trading above the session VWAP.")
        if (
            snapshot.ema9 > snapshot.ema20
            and snapshot.ema9 > snapshot.ema9_previous
            and snapshot.ema20 > snapshot.ema20_previous
        ):
            score += 20
            reasons.append("EMA_TREND_UP")
            explanations.append("The 9- and 20-period averages are aligned and rising.")
        if 52 <= snapshot.rsi14 <= 70:
            score += 15
            reasons.append("RSI_MOMENTUM")
            explanations.append("RSI confirms momentum without reaching the strategy's overextended zone.")
        if latest.close > snapshot.prior_three_high:
            score += 20
            reasons.append("THREE_BAR_BREAKOUT")
            explanations.append("The candle closed above the prior three-bar high.")
        if snapshot.median_volume20 > 0 and latest.volume >= 1.5 * snapshot.median_volume20:
            score += 15
            reasons.append("VOLUME_EXPANSION")
            explanations.append("Five-minute volume is at least 1.5× its recent median.")
        if quote.spread_fraction <= 0.0015:
            score += 10
            reasons.append("TIGHT_SPREAD")
            explanations.append("The current bid/ask spread is within the preferred liquidity range.")

        if score < 80:
            return Advisory(
                symbol=quote.symbol,
                action=AdvisoryAction.HOLD,
                reason="Setup score is below the BUY threshold",
                reason_codes=reasons,
                explanations=explanations,
                created_at=now,
                data_quality=quality,
                setup_score=score,
                indicators=snapshot,
            )

        entry_low = latest.close - 0.1 * snapshot.atr14
        entry_high = latest.close + 0.1 * snapshot.atr14
        entry_mid = (entry_low + entry_high) / 2
        stop = min(snapshot.vwap, snapshot.swing_low5) - 0.25 * snapshot.atr14
        risk_distance = entry_mid - stop
        if risk_distance < 0.25 * snapshot.atr14 or risk_distance > 1.5 * snapshot.atr14:
            return Advisory(
                symbol=quote.symbol,
                action=AdvisoryAction.HOLD,
                reason="The required stop distance is outside the strategy risk limits",
                reason_codes=reasons + ["STOP_DISTANCE_REJECTED"],
                explanations=explanations,
                created_at=now,
                data_quality=quality,
                setup_score=score,
                indicators=snapshot,
            )

        target_one = entry_mid + risk_distance
        target_two = entry_mid + 2 * risk_distance
        shares = self._position_size(risk, entry_mid, stop, snapshot.median_volume20)
        if risk.sizing_enabled and risk.account_value and shares == 0:
            return Advisory(
                symbol=quote.symbol,
                action=AdvisoryAction.HOLD,
                reason="The risk and liquidity caps do not permit a one-share position",
                reason_codes=reasons + ["POSITION_SIZE_ZERO"],
                explanations=explanations,
                created_at=now,
                data_quality=quality,
                setup_score=score,
                indicators=snapshot,
            )
        return Advisory(
            symbol=quote.symbol,
            action=AdvisoryAction.BUY,
            reason="VWAP momentum breakout",
            reason_codes=reasons,
            explanations=explanations,
            created_at=now,
            expires_at=now + timedelta(minutes=10),
            data_quality=quality,
            setup_score=score,
            entry_low=round(entry_low, 4),
            entry_high=round(entry_high, 4),
            stop=round(stop, 4),
            target_one=round(target_one, 4),
            target_two=round(target_two, 4),
            risk_reward=2.0,
            suggested_shares=shares,
            invalidation="A close below VWAP or a bearish EMA 9/20 crossover.",
            indicators=snapshot,
        )

    def evaluate_position_exit(
        self,
        quote: Quote,
        position: ManualPosition,
        candles: list[Candle],
        now: datetime | None = None,
    ) -> Advisory | None:
        now = now or datetime.now(tz=TORONTO)
        quality = self._quality(quote, now, False)
        if quality != DataQuality.LIVE:
            return None
        code = ""
        explanation = ""
        if quote.last <= position.stop:
            code, explanation = "STOP_REACHED", "Price reached the recorded protective stop."
        elif quote.last >= position.target_two:
            code, explanation = "TARGET_TWO_REACHED", "Price reached the second profit target."
        elif quote.last >= position.target_one:
            code, explanation = "TARGET_ONE_REACHED", "Price reached the first profit target."
        elif now.astimezone(TORONTO).time() >= (
            datetime.combine(
                now.astimezone(TORONTO).date(),
                market_close_time(now.astimezone(TORONTO).date()),
            ) - timedelta(minutes=10)
        ).time():
            code, explanation = "END_OF_DAY_EXIT", "The strategy does not carry positions overnight."
        elif len(candles) >= 21:
            snapshot = build_snapshot(candles, quote.spread_fraction)
            if candles[-1].close < snapshot.vwap:
                code, explanation = "VWAP_LOST", "The closed candle fell below session VWAP."
            elif (
                snapshot.ema9_previous >= snapshot.ema20_previous
                and snapshot.ema9 < snapshot.ema20
            ):
                code, explanation = "EMA_BEARISH_CROSS", "EMA 9 crossed below EMA 20."
        if not code:
            return None
        return Advisory(
            symbol=quote.symbol,
            action=AdvisoryAction.SELL,
            reason=explanation,
            reason_codes=[code],
            explanations=[explanation],
            created_at=now,
            data_quality=quality,
            setup_score=0,
        )

    @staticmethod
    def _position_size(
        risk: RiskSettings, entry: float, stop: float, median_five_minute_volume: float
    ) -> int | None:
        if not risk.sizing_enabled or not risk.account_value or entry <= stop:
            return None
        risk_budget = risk.account_value * (risk.risk_percent / 100)
        by_risk = floor(risk_budget / (entry - stop))
        by_allocation = floor((risk.account_value * 0.10) / entry)
        by_liquidity = floor(median_five_minute_volume * 0.01)
        return max(0, min(by_risk, by_allocation, by_liquidity))

    def _hold(
        self, symbol: str, now: datetime, quality: DataQuality, reason: str
    ) -> Advisory:
        return Advisory(
            symbol=symbol,
            action=AdvisoryAction.HOLD,
            reason=reason,
            reason_codes=[quality.value],
            explanations=[reason],
            created_at=now,
            data_quality=quality,
            setup_score=0,
        )
