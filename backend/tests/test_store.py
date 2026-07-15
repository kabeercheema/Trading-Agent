from datetime import datetime, timezone

import pytest

from app.models import Advisory, AdvisoryAction, DataQuality, ManualPosition
from app.store import PostgresStore


class FakePool:
    def __init__(self, advisory, position):
        self.advisory = advisory
        self.position = position

    async def fetch(self, query, *args):
        if "FROM advisories" in query:
            return [{"payload": self.advisory.model_dump_json()}]
        return [{"payload": self.position.model_dump_json()}]

    async def fetchrow(self, query, *args):
        return {"value": '{"risk_percent": 0.5}'}


@pytest.mark.asyncio
async def test_jsonb_strings_hydrate_after_restart():
    now = datetime.now(timezone.utc)
    advisory = Advisory(symbol="RY.TO", action=AdvisoryAction.HOLD, reason="test", reason_codes=[], explanations=[], created_at=now, data_quality=DataQuality.REPLAY, setup_score=0)
    position = ManualPosition(symbol="RY.TO", entered_at=now, entry_price=100, quantity=1, stop=99, target_one=101, target_two=102)
    store = PostgresStore("unused")
    store.pool = FakePool(advisory, position)
    assert (await store.recent_advisories())[0] == advisory
    assert (await store.open_positions())[0] == position
    assert await store.get_setting("risk", {}) == {"risk_percent": 0.5}

