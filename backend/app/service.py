from __future__ import annotations

import asyncio
import random
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import WebSocket

from .config import settings
from .market import CandleAggregator
from .models import (
    Advisory,
    AdvisoryAction,
    Candle,
    ConnectionState,
    ConnectionStatus,
    EventEnvelope,
    ManualPosition,
    Quote,
    RiskSettings,
    WatchlistItem,
)
from .questrade import QuestradeClient, QuestradeError
from .store import PostgresStore
from .strategy import MomentumStrategy
from .strategy import regular_market_open
from .indicators import session_vwap
from .vault import TokenVault, VaultError


class AdvisorService:
    def __init__(self, store: PostgresStore, vault: TokenVault):
        self.store = store
        self.vault = vault
        self.strategy = MomentumStrategy()
        self.aggregator = CandleAggregator()
        self.watchlist: list[WatchlistItem] = []
        self.risk = RiskSettings()
        self.consent_accepted = False
        self.quotes: dict[str, Quote] = {}
        self.candles: dict[str, deque[Candle]] = defaultdict(lambda: deque(maxlen=500))
        self.advisories: deque[Advisory] = deque(maxlen=200)
        self.positions: dict[str, ManualPosition] = {}
        self.connection = ConnectionStatus()
        self._websockets: set[WebSocket] = set()
        self._market_task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._client: QuestradeClient | None = None
        self._exit_alerts: set[tuple[str, str]] = set()
        self._auth_lock = asyncio.Lock()
        self._live_bar_ready: set[str] = set()

    async def initialize(self) -> None:
        self.watchlist = await self.store.get_watchlist()
        self.risk = RiskSettings.model_validate(
            await self.store.get_setting("risk", RiskSettings().model_dump())
        )
        self.consent_accepted = bool(await self.store.get_setting("consent_accepted", False))
        for item in self.watchlist:
            self.candles[item.symbol].extend(await self.store.recent_candles(item.symbol))
        self.advisories.extend(reversed(await self.store.recent_advisories()))
        self.positions = {position.symbol: position for position in await self.store.open_positions()}
        self.connection = ConnectionStatus(
            state=ConnectionState.DISCONNECTED if self.vault.unlocked else ConnectionState.LOCKED,
            message="Ready to connect" if self.vault.unlocked else "Vault is locked",
        )

    async def shutdown(self) -> None:
        await self.disconnect()

    async def bootstrap(self) -> dict[str, Any]:
        return {
            "app": {"name": settings.app_name, "version": settings.app_version},
            "vault": self.vault.status(),
            "consent_accepted": self.consent_accepted,
            "connection": self.connection.model_dump(mode="json"),
            "watchlist": [item.model_dump(mode="json") for item in self.watchlist],
            "risk": self.risk.model_dump(mode="json"),
            "quotes": {key: value.model_dump(mode="json") for key, value in self.quotes.items()},
            "candles": {
                key: [candle.model_dump(mode="json") for candle in list(value)[-100:]]
                for key, value in self.candles.items()
            },
            "advisories": [item.model_dump(mode="json") for item in list(self.advisories)[-100:]],
            "positions": [item.model_dump(mode="json") for item in self.positions.values()],
        }

    async def set_consent(self, accepted: bool) -> None:
        self.consent_accepted = accepted
        await self.store.set_setting("consent_accepted", accepted)
        await self.store.audit("consent_updated", {"accepted": accepted})

    async def set_risk(self, risk: RiskSettings) -> RiskSettings:
        self.risk = risk
        await self.store.set_setting("risk", risk.model_dump(mode="json"))
        await self._emit("risk.updated", risk.model_dump(mode="json"))
        return risk

    async def set_watchlist(self, items: list[WatchlistItem]) -> list[WatchlistItem]:
        if not items:
            raise ValueError("Watchlist must contain at least one symbol")
        if len(items) > settings.max_watchlist_symbols:
            raise ValueError("Watchlist is limited to 20 symbols")
        if any(item.listing_exchange != "TSX" or item.security_type not in {"Stock", "ETF"} for item in items):
            raise ValueError("Only TSX stocks and ETFs are supported")
        if len({item.symbol for item in items}) != len(items):
            raise ValueError("Watchlist contains duplicate symbols")
        selected_symbols = {item.symbol for item in items}
        monitored_symbols = set(self.positions)
        if not monitored_symbols.issubset(selected_symbols):
            missing = ", ".join(sorted(monitored_symbols - selected_symbols))
            raise ValueError(f"Exit the open position before removing {missing} from the watchlist")
        self.watchlist = items
        await self.store.replace_watchlist(items)
        for item in items:
            if not self.candles[item.symbol]:
                self.candles[item.symbol].extend(await self.store.recent_candles(item.symbol))
        await self.store.audit("watchlist_updated", {"symbols": [item.symbol for item in items]})
        await self._emit("watchlist.updated", {"items": [item.model_dump(mode="json") for item in items]})
        if self._market_task and not self._market_task.done():
            await self.disconnect()
            await self.connect()
        return items

    async def validate_and_store_token(self, refresh_token: str) -> None:
        if not self.vault.unlocked:
            raise VaultError("Vault is locked")
        client = QuestradeClient(settings.questrade_token_url)
        try:
            await self._authenticate_and_rotate(client, refresh_token)
            await self.store.audit("questrade_token_validated")
        finally:
            await client.close()

    async def connect(self) -> None:
        if not self.consent_accepted:
            raise ValueError("Risk disclosure must be accepted first")
        self.vault.get_refresh_token()
        if not self.watchlist:
            raise ValueError("Add at least one TSX symbol before connecting")
        if self._market_task and not self._market_task.done():
            return
        self._stop = asyncio.Event()
        self._market_task = asyncio.create_task(self._market_loop(), name="questrade-market-loop")

    async def disconnect(self) -> None:
        self._stop.set()
        if self._market_task and not self._market_task.done():
            self._market_task.cancel()
            try:
                await self._market_task
            except asyncio.CancelledError:
                pass
        self._market_task = None
        if self._client:
            await self._client.close()
            self._client = None
        self.connection = ConnectionStatus(
            state=ConnectionState.DISCONNECTED if self.vault.unlocked else ConnectionState.LOCKED,
            message="Disconnected" if self.vault.unlocked else "Vault is locked",
        )
        await self._emit("connection.status", self.connection.model_dump(mode="json"))

    async def _market_loop(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            try:
                if not regular_market_open(datetime.now(timezone.utc)):
                    self.connection = ConnectionStatus(
                        state=ConnectionState.DISCONNECTED,
                        message="TSX regular market is closed; connection will resume automatically",
                    )
                    await self._emit("connection.status", self.connection.model_dump(mode="json"))
                    try:
                        await asyncio.wait_for(self._stop.wait(), timeout=60)
                    except asyncio.TimeoutError:
                        continue
                    return
                self.connection = ConnectionStatus(
                    state=ConnectionState.CONNECTING, message="Authenticating with Questrade"
                )
                await self._emit("connection.status", self.connection.model_dump(mode="json"))
                self._client = QuestradeClient(settings.questrade_token_url)
                session = await self._authenticate_and_rotate(self._client)
                await self._warm_history(self._client)
                self.connection = ConnectionStatus(
                    state=ConnectionState.CONNECTED,
                    message="Live Questrade stream connected",
                    connected_at=datetime.now(timezone.utc),
                    api_server=session.api_server,
                    rate_limit_remaining=self._client.rate_limit_remaining,
                )
                await self._emit("connection.status", self.connection.model_dump(mode="json"))
                lifetime = (session.expires_at - datetime.now(timezone.utc)).total_seconds()
                if lifetime <= 2:
                    raise QuestradeError("Questrade issued an already-expired session")
                lead_time = max(5, min(300, lifetime * 0.2))
                refresh_in = max(1, lifetime - lead_time)
                stream = self._client.stream_quotes(self.watchlist).__aiter__()
                self._live_bar_ready.clear()
                started = asyncio.get_running_loop().time()
                while True:
                    remaining = refresh_in - (asyncio.get_running_loop().time() - started)
                    if remaining <= 0:
                        break
                    timeout = min(11, remaining)
                    try:
                        quote = await asyncio.wait_for(anext(stream), timeout=timeout)
                    except asyncio.TimeoutError as exc:
                        if remaining <= 11:
                            break
                        raise QuestradeError("Market stream is stale; reconnecting") from exc
                    if self._stop.is_set():
                        return
                    if asyncio.get_running_loop().time() - started >= 30:
                        attempt = 0
                    await self._on_quote(quote)
                await self.store.audit("questrade_session_refresh")
            except asyncio.CancelledError:
                raise
            except (QuestradeError, VaultError, OSError, ValueError) as exc:
                attempt += 1
                self.connection = ConnectionStatus(
                    state=ConnectionState.ERROR if attempt >= 3 else ConnectionState.DEGRADED,
                    message=str(exc),
                )
                await self._emit("connection.status", self.connection.model_dump(mode="json"))
                await self.store.audit("questrade_connection_error", {"attempt": attempt, "type": type(exc).__name__})
                await asyncio.sleep(min(30, (2 ** min(attempt, 5)) + random.random()))
            finally:
                if self._client:
                    await self._client.close()
                    self._client = None

    async def _warm_history(self, client: QuestradeClient) -> None:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=7)
        for item in self.watchlist:
            history = await client.fetch_candles(item, start, end)
            merged = {
                candle.timestamp: candle
                for candle in (*self.candles[item.symbol], *history)
                if candle.interval_minutes == 5
            }
            self.candles[item.symbol].clear()
            self.candles[item.symbol].extend(merged[key] for key in sorted(merged)[-500:])
            for candle in history:
                await self.store.save_candle(candle)

    async def _on_quote(self, quote: Quote) -> None:
        self.quotes[quote.symbol] = quote
        self.connection.last_quote_at = quote.received_at
        if self._client:
            self.connection.rate_limit_remaining = self._client.rate_limit_remaining
        await self._emit("quote.updated", quote.model_dump(mode="json"))

        position = self.positions.get(quote.symbol)
        if position:
            exit_advisory = self.strategy.evaluate_position_exit(
                quote, position, list(self.candles[quote.symbol])
            )
            if exit_advisory:
                alert_key = (str(position.id), exit_advisory.reason_codes[0])
                if alert_key not in self._exit_alerts:
                    self._exit_alerts.add(alert_key)
                    await self._record_advisory(exit_advisory)

        for candle in self.aggregator.add(quote):
            if candle.interval_minutes == 5:
                series = self.candles[candle.symbol]
                if series and series[-1].timestamp == candle.timestamp:
                    series.pop()
                series.append(candle)
                candle.vwap = session_vwap(list(self.candles[candle.symbol]))
            await self.store.save_candle(candle)
            await self._emit("candle.closed", candle.model_dump(mode="json"))
            if candle.interval_minutes == 5:
                if candle.symbol not in self._live_bar_ready:
                    self._live_bar_ready.add(candle.symbol)
                    continue
                advisory = self.strategy.evaluate(
                    quote, list(self.candles[candle.symbol]), self.risk
                )
                await self._record_advisory(advisory)

    async def _record_advisory(self, advisory: Advisory) -> None:
        self.advisories.append(advisory)
        await self.store.save_advisory(advisory)
        await self._emit("advisory.created", advisory.model_dump(mode="json"))

    async def search_symbols(self, prefix: str) -> list[WatchlistItem]:
        if len(prefix.strip()) < 1:
            return []
        client = QuestradeClient(settings.questrade_token_url)
        try:
            await self._authenticate_and_rotate(client)
            return await client.search_symbols(prefix.strip().upper())
        finally:
            await client.close()

    async def _authenticate_and_rotate(
        self, client: QuestradeClient, supplied_refresh_token: str | None = None
    ):
        """Serialize Questrade's one-time refresh-token rotation across all callers."""
        async with self._auth_lock:
            token = supplied_refresh_token or self.vault.get_refresh_token()
            session = await client.authenticate(token)
            self.vault.replace_refresh_token(session.refresh_token)
            return session

    async def enter_position(self, position: ManualPosition) -> ManualPosition:
        if position.symbol in self.positions:
            raise ValueError("An open position already exists for this symbol")
        if position.stop >= position.entry_price:
            raise ValueError("Stop must be below entry for a long position")
        if not (position.target_one > position.entry_price and position.target_two > position.target_one):
            raise ValueError("Targets must be above entry and ordered")
        self.positions[position.symbol] = position
        await self.store.save_position(position)
        await self.store.audit("manual_position_entered", {"symbol": position.symbol})
        await self._emit("position.updated", position.model_dump(mode="json"))
        return position

    async def exit_position(self, symbol: str, price: float, reason: str) -> ManualPosition:
        position = self.positions.get(symbol.upper())
        if not position:
            raise ValueError("No open position exists for this symbol")
        position.exited_at = datetime.now(timezone.utc)
        position.exit_price = price
        position.exit_reason = reason
        await self.store.save_position(position)
        self.positions.pop(position.symbol, None)
        self._exit_alerts = {item for item in self._exit_alerts if item[0] != str(position.id)}
        await self.store.audit("manual_position_exited", {"symbol": position.symbol, "reason": reason})
        await self._emit("position.updated", position.model_dump(mode="json"))
        return position

    async def add_websocket(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._websockets.add(websocket)
        await websocket.send_json(
            EventEnvelope(
                type="snapshot",
                emitted_at=datetime.now(timezone.utc),
                data=await self.bootstrap(),
            ).model_dump(mode="json")
        )

    def remove_websocket(self, websocket: WebSocket) -> None:
        self._websockets.discard(websocket)

    async def _emit(self, event_type: str, data: dict[str, Any]) -> None:
        envelope = EventEnvelope(
            type=event_type,
            emitted_at=datetime.now(timezone.utc),
            data=data,
        ).model_dump(mode="json")
        dead: list[WebSocket] = []
        for websocket in tuple(self._websockets):
            try:
                await websocket.send_json(envelope)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.remove_websocket(websocket)
