"""Local visual-regression fixture. Not imported by the production application."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import FastAPI, WebSocket


app = FastAPI()


def snapshot():
    now = datetime.now(timezone.utc)
    candles = []
    price = 148.0
    for index in range(48):
        price += 0.16 if index % 4 else -0.11
        candles.append({
            "symbol": "SHOP.TO", "timestamp": (now - timedelta(minutes=5 * (47-index))).isoformat(),
            "interval_minutes": 5, "open": price-.08, "high": price+.24, "low": price-.21,
            "close": price, "volume": 18000 + (index % 8) * 3200, "vwap": 148.8 + index*.04,
        })
    advisory = {
        "id": str(uuid4()), "schema_version": "1.0", "strategy_version": "tsx-vwap-momentum-1.0",
        "symbol": "SHOP.TO", "action": "BUY", "reason": "VWAP momentum breakout",
        "reason_codes": ["ABOVE_VWAP", "EMA_TREND_UP", "RSI_MOMENTUM", "THREE_BAR_BREAKOUT", "VOLUME_EXPANSION", "TIGHT_SPREAD"],
        "explanations": ["Price is trading above session VWAP."], "created_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=10)).isoformat(), "data_quality": "LIVE", "setup_score": 90,
        "entry_low": 151.21, "entry_high": 151.39, "stop": 150.48, "target_one": 152.12,
        "target_two": 152.94, "risk_reward": 2.0, "suggested_shares": 42,
        "invalidation": "A close below VWAP or a bearish EMA 9/20 crossover.",
        "indicators": {"vwap": 149.92, "ema9": 150.83, "ema20": 150.31, "ema9_previous": 150.72,
            "ema20_previous": 150.25, "rsi14": 61.8, "atr14": .9, "median_volume20": 21000,
            "prior_three_high": 151.1, "prior_three_low": 150.2, "swing_low5": 150.7, "spread_fraction": .0002},
    }
    return {
        "app": {"name": "Northstar TSX Advisor", "version": "preview"},
        "vault": {"exists": True, "unlocked": True, "has_token": True}, "consent_accepted": True,
        "connection": {"state": "CONNECTED", "message": "Live Questrade stream connected", "connected_at": now.isoformat(), "last_quote_at": now.isoformat(), "api_server": "https://api01.iq.questrade.com/v1", "rate_limit_remaining": 14980},
        "watchlist": [
            {"symbol": "SHOP.TO", "symbol_id": 1, "description": "Shopify Inc.", "security_type": "Stock", "listing_exchange": "TSX"},
            {"symbol": "RY.TO", "symbol_id": 2, "description": "Royal Bank of Canada", "security_type": "Stock", "listing_exchange": "TSX"},
            {"symbol": "CNQ.TO", "symbol_id": 3, "description": "Canadian Natural Resources", "security_type": "Stock", "listing_exchange": "TSX"},
        ],
        "risk": {"account_value": 25000, "risk_percent": .5, "sizing_enabled": True, "slippage_bps": 5},
        "quotes": {"SHOP.TO": {"schema_version": "1.0", "symbol_id": 1, "symbol": "SHOP.TO", "timestamp": now.isoformat(), "received_at": now.isoformat(), "last": 151.30, "last_size": 100, "bid": 151.29, "bid_size": 700, "ask": 151.31, "ask_size": 800, "volume": 2834500, "trade_direction": "Up", "delayed": False, "halted": False}},
        "candles": {"SHOP.TO": candles}, "advisories": [advisory], "positions": [],
    }


@app.get("/api/v1/bootstrap")
async def bootstrap():
    return snapshot()


@app.websocket("/ws/v1/events")
async def events(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_json({"schema_version": "1.0", "type": "snapshot", "emitted_at": datetime.now(timezone.utc).isoformat(), "data": snapshot()})
    while True:
        await websocket.receive_text()
