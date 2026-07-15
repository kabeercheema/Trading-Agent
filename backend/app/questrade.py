from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator
from urllib.parse import urlparse

import httpx
import websockets

from .models import Candle, Quote, WatchlistItem


class QuestradeError(Exception):
    pass


@dataclass
class AuthSession:
    access_token: str
    refresh_token: str
    api_server: str
    expires_at: datetime


class QuestradeClient:
    def __init__(self, token_url: str):
        self.token_url = token_url
        self.auth: AuthSession | None = None
        self.rate_limit_remaining: int | None = None
        self.http = httpx.AsyncClient(timeout=20, follow_redirects=False)
        self._quote_state: dict[int, dict] = {}

    async def close(self) -> None:
        await self.http.aclose()

    async def authenticate(self, refresh_token: str) -> AuthSession:
        try:
            response = await self.http.post(
                self.token_url,
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            )
        except httpx.HTTPError as exc:
            raise QuestradeError("Questrade authentication is unavailable") from exc
        if response.status_code != 200:
            raise QuestradeError(f"Questrade authentication failed ({response.status_code})")
        try:
            payload = response.json()
        except ValueError as exc:
            raise QuestradeError("Questrade authentication returned malformed JSON") from exc
        if not isinstance(payload, dict):
            raise QuestradeError("Questrade authentication response was incomplete")
        required = {"access_token", "refresh_token", "api_server", "expires_in"}
        if not required.issubset(payload):
            raise QuestradeError("Questrade authentication response was incomplete")
        if any(
            not isinstance(payload[key], str) or not payload[key].strip()
            for key in ("access_token", "refresh_token", "api_server")
        ):
            raise QuestradeError("Questrade authentication response was incomplete")
        try:
            expires_in = int(payload["expires_in"])
        except (TypeError, ValueError) as exc:
            raise QuestradeError("Questrade authentication response was incomplete") from exc
        if expires_in <= 0:
            raise QuestradeError("Questrade authentication response was incomplete")
        api_server = payload["api_server"].rstrip("/")
        parsed_server = urlparse(api_server)
        if (
            parsed_server.scheme != "https"
            or not parsed_server.hostname
            or not parsed_server.hostname.lower().endswith(".questrade.com")
        ):
            raise QuestradeError("Questrade returned an invalid API server")
        self.auth = AuthSession(
            access_token=payload["access_token"],
            refresh_token=payload["refresh_token"],
            api_server=api_server,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        )
        return self.auth

    async def _request(self, method: str, path: str, **kwargs) -> dict:
        if not self.auth:
            raise QuestradeError("Questrade session is not authenticated")
        try:
            response = await self.http.request(
                method,
                f"{self.auth.api_server}/{path.lstrip('/')}",
                headers={"Authorization": f"Bearer {self.auth.access_token}"},
                **kwargs,
            )
        except httpx.HTTPError as exc:
            raise QuestradeError("Questrade market data is unavailable") from exc
        if "X-RateLimit-Remaining" in response.headers:
            self.rate_limit_remaining = int(response.headers["X-RateLimit-Remaining"])
        if response.status_code == 429:
            reset = int(response.headers.get("X-RateLimit-Reset", "0"))
            wait = max(1, reset - int(datetime.now(timezone.utc).timestamp()))
            await asyncio.sleep(min(wait, 60))
            raise QuestradeError("Questrade rate limit reached")
        if response.status_code != 200:
            raise QuestradeError(f"Questrade request failed ({response.status_code})")
        try:
            payload = response.json()
        except ValueError as exc:
            raise QuestradeError("Questrade returned malformed JSON") from exc
        if not isinstance(payload, dict):
            raise QuestradeError("Questrade returned an invalid response payload")
        return payload

    async def search_symbols(self, prefix: str) -> list[WatchlistItem]:
        payload = await self._request("GET", "symbols/search", params={"prefix": prefix})
        items: list[WatchlistItem] = []
        symbols = payload.get("symbols", [])
        if not isinstance(symbols, list):
            raise QuestradeError("Questrade returned invalid symbol-search data")
        for symbol in symbols:
            if not isinstance(symbol, dict):
                continue
            exchange = str(symbol.get("listingExchange", ""))
            security_type = str(symbol.get("securityType", ""))
            if (
                exchange == "TSX"
                and security_type in {"Stock", "ETF"}
                and symbol.get("isQuotable") is True
                and symbol.get("currency", "CAD") == "CAD"
            ):
                items.append(
                    WatchlistItem(
                        symbol=symbol["symbol"],
                        symbol_id=int(symbol["symbolId"]),
                        description=symbol.get("description", ""),
                        security_type=security_type,
                        listing_exchange=exchange,
                    )
                )
        return items[:20]

    async def fetch_candles(
        self, item: WatchlistItem, start: datetime, end: datetime
    ) -> list[Candle]:
        payload = await self._request(
            "GET",
            f"markets/candles/{item.symbol_id}",
            params={
                "startTime": start.isoformat(),
                "endTime": end.isoformat(),
                "interval": "FiveMinutes",
            },
        )
        unique: dict[datetime, Candle] = {}
        rows = payload.get("candles", [])
        if not isinstance(rows, list):
            raise QuestradeError("Questrade returned invalid candle data")
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                if float(row.get("open", 0)) <= 0:
                    continue
                candle_start = datetime.fromisoformat(str(row["start"]).replace("Z", "+00:00"))
                candle_end_raw = row.get("end")
                candle_end = (
                    datetime.fromisoformat(str(candle_end_raw).replace("Z", "+00:00"))
                    if candle_end_raw
                    else candle_start + timedelta(minutes=5)
                )
                if candle_end > end:
                    continue
                unique[candle_start] = Candle(
                    symbol=item.symbol,
                    timestamp=candle_start,
                    interval_minutes=5,
                    open=row["open"],
                    high=row["high"],
                    low=row["low"],
                    close=row["close"],
                    volume=row.get("volume", 0),
                )
            except (KeyError, TypeError, ValueError):
                continue
        return [unique[key] for key in sorted(unique)]

    async def stream_quotes(self, items: list[WatchlistItem]) -> AsyncIterator[Quote]:
        if not self.auth or not items:
            return
        ids = ",".join(str(item.symbol_id) for item in items)
        initial = await self._request(
            "GET",
            "markets/quotes",
            params={"ids": ids, "stream": "true", "mode": "WebSocket"},
        )
        by_id = {item.symbol_id: item for item in items}
        initial_rows = initial.get("quotes", [])
        if not isinstance(initial_rows, list):
            raise QuestradeError("Questrade returned invalid initial quote data")
        for raw in initial_rows:
            quote = self._normalize_quote(raw, by_id)
            if quote:
                yield quote
        stream_port = initial.get("streamPort")
        if not stream_port:
            raise QuestradeError("Questrade did not provide a WebSocket stream port")
        hostname = urlparse(self.auth.api_server).hostname
        stream_url = f"wss://{hostname}:{int(stream_port)}"
        try:
            async with websockets.connect(stream_url, open_timeout=15, ping_interval=20) as websocket:
                await websocket.send(self.auth.access_token)
                try:
                    acknowledgement = json.loads(await asyncio.wait_for(websocket.recv(), timeout=10))
                except (json.JSONDecodeError, TypeError) as exc:
                    raise QuestradeError("Questrade returned an invalid stream acknowledgement") from exc
                if not isinstance(acknowledgement, dict) or not acknowledgement.get("success"):
                    raise QuestradeError("Questrade rejected the streaming session")
                while True:
                    message = await websocket.recv()
                    try:
                        payload = json.loads(message)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if not isinstance(payload, dict):
                        continue
                    rows = payload.get("quotes", [payload] if "symbolId" in payload else [])
                    if not isinstance(rows, list):
                        continue
                    for raw in rows:
                        quote = self._normalize_quote(raw, by_id)
                        if quote:
                            yield quote
        except QuestradeError:
            raise
        except (OSError, asyncio.TimeoutError, websockets.WebSocketException) as exc:
            raise QuestradeError("Questrade streaming connection was interrupted") from exc

    def _normalize_quote(
        self, raw: Any, by_id: dict[int, WatchlistItem]
    ) -> Quote | None:
        if not isinstance(raw, dict):
            return None
        try:
            symbol_id = int(raw.get("symbolId", -1))
            item = by_id.get(symbol_id)
            if not item:
                return None
            state = self._quote_state.setdefault(symbol_id, {})
            state.update({key: value for key, value in raw.items() if value is not None})
            last = float(state.get("lastTradePrice") or state.get("lastTradePriceTrHrs") or 0)
            if last <= 0:
                return None
            raw_time = state.get("lastTradeTime") or datetime.now(timezone.utc).isoformat()
            timestamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
            return Quote(
                symbol_id=symbol_id,
                symbol=item.symbol,
                timestamp=timestamp,
                received_at=datetime.now(timezone.utc),
                last=last,
                last_size=int(state.get("lastTradeSize") or 0),
                bid=float(state.get("bidPrice") or 0),
                bid_size=int(state.get("bidSize") or 0),
                ask=float(state.get("askPrice") or 0),
                ask_size=int(state.get("askSize") or 0),
                volume=int(state.get("volume") or 0),
                trade_direction=str(state.get("lastTradeTick") or "Equal"),
                delayed=bool(state.get("delay", True)),
                halted=bool(state.get("isHalted", False)),
            )
        except (KeyError, TypeError, ValueError):
            return None
