from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.models import ConnectionState, ConnectionStatus, RiskSettings
from main import app


class FakeVault:
    def status(self):
        return {"exists": True, "unlocked": True, "has_token": True}


class FakeService:
    def __init__(self):
        self.vault = FakeVault()
        self.connection = ConnectionStatus(state=ConnectionState.CONNECTED, message="test")
        self.risk = RiskSettings()

    async def bootstrap(self):
        return {"app": {"name": "Northstar", "version": "test"}, "vault": self.vault.status(), "watchlist": [], "risk": self.risk.model_dump(), "quotes": {}, "candles": {}, "advisories": [], "positions": []}

    async def enter_position(self, position):
        return position

    async def add_websocket(self, websocket):
        await websocket.accept()
        await websocket.send_json({"schema_version": "1.0", "type": "snapshot", "data": await self.bootstrap()})

    def remove_websocket(self, websocket):
        return None


@pytest.fixture
def client():
    original = app.router.lifespan_context

    @asynccontextmanager
    async def fake_lifespan(application):
        application.state.service = FakeService()
        yield

    app.router.lifespan_context = fake_lifespan
    with TestClient(app) as test_client:
        yield test_client
    app.router.lifespan_context = original


def test_bootstrap_contract_and_invalid_position_uuid(client):
    response = client.get("/api/v1/bootstrap")
    assert response.status_code == 200
    assert response.json()["app"]["name"] == "Northstar"
    invalid = client.post("/api/v1/positions", json={"symbol": "RY.TO", "entry_price": 100, "quantity": 1, "stop": 99, "target_one": 101, "target_two": 102, "source_advisory_id": "not-a-uuid"})
    assert invalid.status_code == 400


def test_replay_is_prefix_deterministic(client):
    start = datetime(2026, 7, 13, 13, 30, tzinfo=timezone.utc)
    candles = [{"symbol": "RY.TO", "timestamp": (start + timedelta(minutes=5 * index)).isoformat(), "interval_minutes": 5, "open": 100, "high": 100.5, "low": 99.5, "close": 100 + index * .01, "volume": 1000} for index in range(25)]
    first = client.post("/api/v1/replay", json={"symbol": "RY.TO", "candles": candles[:24]}).json()
    extended = client.post("/api/v1/replay", json={"symbol": "RY.TO", "candles": candles}).json()
    assert first["bars_processed"] == 4
    assert extended["bars_processed"] == 5
    assert first["signals"] == extended["signals"][:len(first["signals"])]


def test_websocket_rejects_cross_site_origin(client):
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws/v1/events", headers={"origin": "https://malicious.example"}):
            pass
    assert error.value.code == 1008


def test_validation_errors_never_echo_secrets(client):
    sentinel = "secret123"
    response = client.put("/api/v1/questrade/token", json={"refresh_token": sentinel})
    assert response.status_code == 422
    assert sentinel not in response.text
    assert "input" not in response.text
