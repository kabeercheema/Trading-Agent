import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.models import Advisory, AdvisoryAction, Candle, DataQuality, ManualPosition, Quote, WatchlistItem
from app.questrade import AuthSession
from app.service import AdvisorService


class FakeVault:
    def __init__(self):
        self.token = "seed-refresh-token-value"
        self.unlocked = True

    def get_refresh_token(self):
        return self.token

    def replace_refresh_token(self, token):
        self.token = token


class RotatingClient:
    def __init__(self):
        self.seen = []

    async def authenticate(self, token):
        self.seen.append(token)
        await asyncio.sleep(0.01)
        return AuthSession(access_token="access", refresh_token=f"rotated-{token}", api_server="https://api01.iq.questrade.com/v1", expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))


class FakeStore:
    def __init__(self):
        self.candles = []
        self.advisories = []

    async def save_candle(self, candle):
        self.candles.append(candle)

    async def save_advisory(self, advisory):
        self.advisories.append(advisory)

    async def replace_watchlist(self, items):
        self.watchlist = items

    async def audit(self, *args, **kwargs):
        return None


@pytest.mark.asyncio
async def test_refresh_token_rotations_are_serialized():
    service = AdvisorService(FakeStore(), FakeVault())
    first = RotatingClient()
    second = RotatingClient()
    await asyncio.gather(
        service._authenticate_and_rotate(first),
        service._authenticate_and_rotate(second),
    )
    observed = first.seen + second.seen
    assert "seed-refresh-token-value" in observed
    assert "rotated-seed-refresh-token-value" in observed
    assert service.vault.token == "rotated-rotated-seed-refresh-token-value"


@pytest.mark.asyncio
async def test_watchlist_cannot_be_emptied_or_drop_monitored_position():
    service = AdvisorService(FakeStore(), FakeVault())
    now = datetime.now(timezone.utc)
    service.positions["RY.TO"] = ManualPosition(symbol="RY.TO", entered_at=now, entry_price=100, quantity=1, stop=99, target_one=101, target_two=102)
    with pytest.raises(ValueError, match="at least one"):
        await service.set_watchlist([])
    with pytest.raises(ValueError, match="Exit the open position"):
        await service.set_watchlist([WatchlistItem(symbol="BNS.TO", symbol_id=2)])


@pytest.mark.asyncio
async def test_first_partial_live_bucket_is_not_evaluated():
    store = FakeStore()
    service = AdvisorService(store, FakeVault())
    calls = []

    class RecordingStrategy:
        def evaluate(self, quote, candles, risk):
            calls.append(candles[-1].timestamp)
            return Advisory(symbol=quote.symbol, action=AdvisoryAction.HOLD, reason="test", reason_codes=[], explanations=[], created_at=quote.received_at, data_quality=DataQuality.LIVE, setup_score=0)

        def evaluate_position_exit(self, *args, **kwargs):
            return None

    service.strategy = RecordingStrategy()

    async def no_emit(*args, **kwargs):
        return None

    service._emit = no_emit
    start = datetime(2026, 7, 13, 14, 1, tzinfo=timezone.utc)
    for offset, price, volume in [(0, 100, 1000), (4, 101, 1020), (9, 102, 1040)]:
        at = start + timedelta(minutes=offset)
        await service._on_quote(Quote(symbol_id=1, symbol="RY.TO", timestamp=at, received_at=at, last=price, bid=price-.01, ask=price+.01, volume=volume))
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_warm_history_refreshes_and_merges_even_with_100_persisted_bars():
    store = FakeStore()
    service = AdvisorService(store, FakeVault())
    item = WatchlistItem(symbol="RY.TO", symbol_id=1)
    service.watchlist = [item]
    stale_start = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    service.candles[item.symbol].extend(
        Candle(symbol=item.symbol, timestamp=stale_start + timedelta(minutes=5 * index), interval_minutes=5, open=100, high=101, low=99, close=100, volume=10)
        for index in range(100)
    )
    recent = Candle(symbol=item.symbol, timestamp=datetime.now(timezone.utc) - timedelta(minutes=10), interval_minutes=5, open=101, high=102, low=100, close=101.5, volume=20)

    class HistoryClient:
        called = False

        async def fetch_candles(self, requested_item, start, end):
            self.called = True
            assert requested_item == item
            return [recent]

    client = HistoryClient()
    await service._warm_history(client)
    assert client.called
    assert service.candles[item.symbol][-1] == recent
    assert recent in store.candles


@pytest.mark.asyncio
async def test_websocket_disconnect_during_emit_does_not_mutate_iteration():
    service = AdvisorService(FakeStore(), FakeVault())

    class SelfRemovingSocket:
        async def send_json(self, payload):
            service.remove_websocket(self)

    class RecordingSocket:
        sent = 0

        async def send_json(self, payload):
            self.sent += 1

    removing = SelfRemovingSocket()
    recording = RecordingSocket()
    service._websockets = {removing, recording}
    await service._emit("test.event", {"ok": True})
    assert recording.sent == 1
