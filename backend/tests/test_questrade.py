from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

import httpx
import pytest

from app.models import WatchlistItem
from app.questrade import AuthSession, QuestradeClient, QuestradeError


async def client_with_transport(handler):
    client = QuestradeClient("https://login.questrade.com/oauth2/token")
    await client.http.aclose()
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


@pytest.mark.asyncio
async def test_authentication_posts_form_and_accepts_dynamic_questrade_server():
    captured = {}

    def handler(request):
        captured["method"] = request.method
        captured["form"] = parse_qs(request.content.decode())
        return httpx.Response(200, json={
            "access_token": "access-value",
            "refresh_token": "rotated-refresh-value",
            "api_server": "https://api01.iq.questrade.com/v1",
            "expires_in": 1800,
        })

    client = await client_with_transport(handler)
    session = await client.authenticate("original-refresh-value")
    assert captured == {
        "method": "POST",
        "form": {"grant_type": ["refresh_token"], "refresh_token": ["original-refresh-value"]},
    }
    assert session.refresh_token == "rotated-refresh-value"
    assert session.api_server == "https://api01.iq.questrade.com/v1"
    await client.close()


@pytest.mark.asyncio
async def test_authentication_rejects_untrusted_api_server():
    client = await client_with_transport(lambda request: httpx.Response(200, json={
        "access_token": "access-value",
        "refresh_token": "rotated-refresh-value",
        "api_server": "https://attacker.example/v1",
        "expires_in": 1800,
    }))
    with pytest.raises(QuestradeError, match="invalid API server"):
        await client.authenticate("original-refresh-value")
    await client.close()


@pytest.mark.asyncio
async def test_authentication_rejects_null_rotated_credentials():
    client = await client_with_transport(lambda request: httpx.Response(200, json={
        "access_token": "access-value",
        "refresh_token": None,
        "api_server": "https://api01.iq.questrade.com/v1",
        "expires_in": 1800,
    }))
    with pytest.raises(QuestradeError, match="incomplete"):
        await client.authenticate("original-refresh-value")
    await client.close()


@pytest.mark.asyncio
async def test_rate_limit_error_is_redacted(monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr("app.questrade.asyncio.sleep", no_sleep)
    client = await client_with_transport(lambda request: httpx.Response(
        429,
        headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "0"},
        json={"access_token": "must-not-leak"},
    ))
    client.auth = AuthSession(
        access_token="private-access-token",
        refresh_token="private-refresh-token",
        api_server="https://api01.iq.questrade.com/v1",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    with pytest.raises(QuestradeError) as error:
        await client._request("GET", "markets")
    assert "token" not in str(error.value).lower()
    await client.close()


def test_sparse_quote_updates_are_merged_and_malformed_rows_are_skipped():
    client = QuestradeClient("https://login.questrade.com/oauth2/token")
    item = WatchlistItem(symbol="SHOP.TO", symbol_id=123, description="Shopify")
    by_id = {123: item}
    initial = client._normalize_quote({
        "symbolId": 123,
        "lastTradePrice": 150.25,
        "lastTradeTime": "2026-07-13T10:30:00-04:00",
        "bidPrice": 150.24,
        "askPrice": 150.26,
        "volume": 10000,
        "delay": 0,
        "isHalted": False,
    }, by_id)
    sparse = client._normalize_quote({"symbolId": 123, "askPrice": 150.27}, by_id)
    assert initial.delayed is False and initial.halted is False
    assert sparse.last == 150.25 and sparse.bid == 150.24 and sparse.ask == 150.27
    assert client._normalize_quote({"symbolId": "broken"}, by_id) is None
    assert client._normalize_quote(None, by_id) is None
    assert client._normalize_quote("malformed", by_id) is None


@pytest.mark.asyncio
async def test_non_object_rest_payload_is_rejected_as_malformed():
    client = await client_with_transport(lambda request: httpx.Response(200, json=[None]))
    client.auth = AuthSession(access_token="access", refresh_token="refresh", api_server="https://api01.iq.questrade.com/v1", expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))
    with pytest.raises(QuestradeError, match="invalid response payload"):
        await client._request("GET", "markets/quotes")
    await client.close()


@pytest.mark.asyncio
async def test_symbol_search_excludes_nonquotable_and_non_tsx_records():
    client = await client_with_transport(lambda request: httpx.Response(200, json={"symbols": [
        {"symbol": "RY.TO", "symbolId": 1, "description": "Royal Bank", "listingExchange": "TSX", "securityType": "Stock", "isQuotable": True, "currency": "CAD"},
        {"symbol": "OLD.TO", "symbolId": 2, "description": "Delisted", "listingExchange": "TSX", "securityType": "Stock", "isQuotable": False, "currency": "CAD"},
        {"symbol": "ABC.V", "symbolId": 3, "description": "Venture", "listingExchange": "TSXV", "securityType": "Stock", "isQuotable": True, "currency": "CAD"},
    ]}))
    client.auth = AuthSession(access_token="access", refresh_token="refresh", api_server="https://api01.iq.questrade.com/v1", expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))
    results = await client.search_symbols("R")
    assert [item.symbol for item in results] == ["RY.TO"]
    await client.close()


@pytest.mark.asyncio
async def test_historical_candles_are_closed_sorted_and_deduplicated():
    rows = [
        {"open": 1},
        {"start": "2026-07-13T09:55:00-04:00", "open": "bad"},
        {"start": "2026-07-13T10:00:00-04:00", "end": "2026-07-13T10:05:00-04:00", "open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 10},
        {"start": "2026-07-13T10:00:00-04:00", "end": "2026-07-13T10:05:00-04:00", "open": 100, "high": 102, "low": 99, "close": 101, "volume": 20},
        {"start": "2026-07-13T10:05:00-04:00", "end": "2026-07-13T10:10:00-04:00", "open": 101, "high": 102, "low": 100, "close": 101.5, "volume": 5},
    ]
    client = await client_with_transport(lambda request: httpx.Response(200, json={"candles": rows}))
    client.auth = AuthSession(access_token="access", refresh_token="refresh", api_server="https://api01.iq.questrade.com/v1", expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))
    item = WatchlistItem(symbol="RY.TO", symbol_id=1)
    end = datetime.fromisoformat("2026-07-13T10:07:00-04:00")
    result = await client.fetch_candles(item, end - timedelta(days=1), end)
    assert len(result) == 1
    assert result[0].close == 101 and result[0].volume == 20
    await client.close()
