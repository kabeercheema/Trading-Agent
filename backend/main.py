from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.models import Candle, ConnectionState, ManualPosition, Quote, RiskSettings, WatchlistItem
from app.questrade import QuestradeError
from app.service import AdvisorService
from app.store import PostgresStore
from app.sqlite_store import SqliteStore
from app.strategy import MomentumStrategy
from app.vault import TokenVault, VaultError


class LocalOriginMiddleware(BaseHTTPMiddleware):
    allowed_origins = {
        "http://127.0.0.1:8787",
        "http://localhost:8787",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    }

    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in self.allowed_origins:
            return JSONResponse({"detail": "Origin is not allowed"}, status_code=403)
        return await call_next(request)


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = (
        SqliteStore(settings.sqlite_path)
        if settings.storage_backend.lower() == "sqlite"
        else PostgresStore(settings.database_url)
    )
    await store.start()
    vault = TokenVault(settings.vault_path)
    service = AdvisorService(store, vault)
    await service.initialize()
    app.state.service = service
    yield
    await service.shutdown()
    await store.close()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(LocalOriginMiddleware)


@app.exception_handler(RequestValidationError)
async def redacted_validation_error(_request: Request, exc: RequestValidationError):
    errors = [
        {key: value for key, value in error.items() if key in {"loc", "msg", "type"}}
        for error in exc.errors()
    ]
    return JSONResponse(
        {"detail": "Request validation failed", "errors": errors},
        status_code=422,
    )


def service(request: Request) -> AdvisorService:
    return request.app.state.service


def translate_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (VaultError, ValueError, QuestradeError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="Internal application error")


class PassphraseBody(BaseModel):
    passphrase: str = Field(min_length=12, max_length=512)


class TokenBody(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=4096)


class ConsentBody(BaseModel):
    accepted: bool


class WatchlistBody(BaseModel):
    items: list[WatchlistItem]


class EnterPositionBody(BaseModel):
    symbol: str
    entry_price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    stop: float = Field(gt=0)
    target_one: float = Field(gt=0)
    target_two: float = Field(gt=0)
    source_advisory_id: str | None = None


class ExitPositionBody(BaseModel):
    price: float = Field(gt=0)
    reason: str = Field(default="Manual exit", min_length=1, max_length=120)


class ReplayBody(BaseModel):
    symbol: str
    candles: list[Candle] = Field(min_length=21, max_length=5000)
    spread_bps: float = Field(default=10, ge=0, le=25)


@app.get("/api/v1/health")
async def health(request: Request):
    svc = service(request)
    return {
        "status": "ok",
        "version": settings.app_version,
        "database": "connected",
        "vault": svc.vault.status(),
        "connection": svc.connection.state,
    }


@app.get("/api/v1/bootstrap")
async def bootstrap(request: Request):
    return await service(request).bootstrap()


@app.get("/api/v1/vault")
async def vault_status(request: Request):
    return service(request).vault.status()


@app.post("/api/v1/vault")
async def create_vault(body: PassphraseBody, request: Request):
    try:
        service(request).vault.create(body.passphrase)
        return service(request).vault.status()
    except Exception as exc:
        raise translate_error(exc) from exc


@app.post("/api/v1/vault/unlock")
async def unlock_vault(body: PassphraseBody, request: Request):
    try:
        svc = service(request)
        svc.vault.unlock(body.passphrase)
        svc.connection.state = ConnectionState.DISCONNECTED
        svc.connection.message = "Vault unlocked"
        return svc.vault.status()
    except Exception as exc:
        raise translate_error(exc) from exc


@app.post("/api/v1/vault/lock")
async def lock_vault(request: Request):
    svc = service(request)
    await svc.disconnect()
    svc.vault.lock()
    return svc.vault.status()


@app.put("/api/v1/questrade/token")
async def replace_token(body: TokenBody, request: Request):
    try:
        await service(request).validate_and_store_token(body.refresh_token)
        return {"validated": True, "vault": service(request).vault.status()}
    except Exception as exc:
        raise translate_error(exc) from exc


@app.post("/api/v1/questrade/connect")
async def connect(request: Request):
    try:
        await service(request).connect()
        return {"started": True}
    except Exception as exc:
        raise translate_error(exc) from exc


@app.post("/api/v1/questrade/disconnect")
async def disconnect(request: Request):
    await service(request).disconnect()
    return {"disconnected": True}


@app.get("/api/v1/symbols/search")
async def search_symbols(request: Request, q: Annotated[str, Query(min_length=1, max_length=12)]):
    try:
        return await service(request).search_symbols(q)
    except Exception as exc:
        raise translate_error(exc) from exc


@app.put("/api/v1/watchlist")
async def update_watchlist(body: WatchlistBody, request: Request):
    try:
        return await service(request).set_watchlist(body.items)
    except Exception as exc:
        raise translate_error(exc) from exc


@app.put("/api/v1/settings/risk")
async def update_risk(body: RiskSettings, request: Request):
    return await service(request).set_risk(body)


@app.put("/api/v1/onboarding/consent")
async def update_consent(body: ConsentBody, request: Request):
    await service(request).set_consent(body.accepted)
    return {"accepted": body.accepted}


@app.get("/api/v1/advisories")
async def advisories(request: Request, limit: Annotated[int, Query(ge=1, le=200)] = 100):
    return [item.model_dump(mode="json") for item in list(service(request).advisories)[-limit:]]


@app.post("/api/v1/positions")
async def enter_position(body: EnterPositionBody, request: Request):
    try:
        payload = body.model_dump()
        source = payload.pop("source_advisory_id")
        if source:
            payload["source_advisory_id"] = source
        position = ManualPosition(entered_at=datetime.now(timezone.utc), **payload)
        return await service(request).enter_position(position)
    except Exception as exc:
        raise translate_error(exc) from exc


@app.post("/api/v1/positions/{symbol}/exit")
async def exit_position(symbol: str, body: ExitPositionBody, request: Request):
    try:
        return await service(request).exit_position(symbol, body.price, body.reason)
    except Exception as exc:
        raise translate_error(exc) from exc


@app.post("/api/v1/replay")
async def replay(body: ReplayBody, request: Request):
    strategy = MomentumStrategy()
    advisories = []
    ordered = sorted(body.candles, key=lambda candle: candle.timestamp)
    for index in range(20, len(ordered)):
        candle = ordered[index]
        half_spread = candle.close * (body.spread_bps / 20000)
        quote = {
            "symbol_id": 0,
            "symbol": body.symbol.upper(),
            "timestamp": candle.timestamp,
            "last": candle.close,
            "bid": candle.close - half_spread,
            "ask": candle.close + half_spread,
            "volume": candle.volume,
        }
        advisory = strategy.evaluate(
            Quote(**quote), ordered[: index + 1], service(request).risk, now=candle.timestamp, replay=True
        )
        if advisory.action != "HOLD":
            advisories.append(advisory.model_dump(mode="json"))
    return {
        "mode": "REPLAY",
        "strategy_version": strategy.version,
        "bars_processed": max(0, len(ordered) - 20),
        "signals": advisories,
        "notice": "Replay output is research data, not an expected return.",
    }


@app.websocket("/ws/v1/events")
async def events(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin and origin not in LocalOriginMiddleware.allowed_origins:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    svc: AdvisorService = websocket.app.state.service
    await svc.add_websocket(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        svc.remove_websocket(websocket)


static_dir = Path(__file__).resolve().parent / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
