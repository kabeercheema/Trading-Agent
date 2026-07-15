from datetime import datetime, timezone

import pytest

from app.models import Advisory, AdvisoryAction, Candle, DataQuality, ManualPosition, WatchlistItem
from app.sqlite_store import SqliteStore


@pytest.mark.asyncio
async def test_sqlite_store_persists_single_user_records(tmp_path):
    store = SqliteStore(tmp_path / "northstar.db")
    await store.start()
    now = datetime.now(timezone.utc)
    item = WatchlistItem(symbol="RY.TO", symbol_id=1)
    candle = Candle(symbol="RY.TO", timestamp=now, interval_minutes=5, open=100, high=101, low=99, close=100.5, volume=10)
    advisory = Advisory(symbol="RY.TO", action=AdvisoryAction.HOLD, reason="test", reason_codes=[], explanations=[], created_at=now, data_quality=DataQuality.REPLAY, setup_score=0)
    position = ManualPosition(symbol="RY.TO", entered_at=now, entry_price=100, quantity=1, stop=99, target_one=101, target_two=102)

    await store.set_setting("risk", {"risk_percent": 0.5})
    await store.replace_watchlist([item])
    await store.save_candle(candle)
    await store.save_advisory(advisory)
    await store.save_position(position)
    await store.audit("tested")

    assert await store.get_setting("risk", {}) == {"risk_percent": 0.5}
    assert await store.get_watchlist() == [item]
    assert (await store.recent_candles("RY.TO"))[0] == candle
    assert (await store.recent_advisories())[0] == advisory
    assert (await store.open_positions())[0] == position
    await store.close()
