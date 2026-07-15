# Northstar TSX Advisor

Northstar is a private-beta, local-first day-trading research application for TSX stocks and ETFs. It consumes the user's own Questrade Level 1 market-data feed, evaluates an explainable five-minute momentum strategy, and presents `BUY`, `SELL`, and `HOLD` plans. It has no account, order, or transaction capability.

> **Research software—not financial advice.** Day trading can cause rapid and substantial losses. Predictive BUY/SELL output may be regulated activity in Canada. Obtain qualified securities-law advice and confirm Questrade's API licence before distributing this application.

## What is included

- Questrade `read_md` integration with automatic access/refresh-token rotation.
- AES-256-GCM token vault protected by an Argon2id-derived user passphrase.
- TSX-only symbol search and a 20-symbol watchlist.
- One- and five-minute candle aggregation without retaining raw Level 1 ticks.
- VWAP, EMA 9/20, RSI 14, ATR 14, volume, breakout, spread, and risk gates.
- Long-only entry plans and manual position tracking for exit suggestions.
- Browser desktop alerts while the dashboard/PWA is open.
- Replay of locally stored five-minute candles through the identical strategy code.
- PostgreSQL persistence and a local-only Docker Compose deployment, plus a single-user SQLite launcher.

## Requirements

- Windows 10/11 with Docker Desktop for the supported private-beta path, or the included local Python runtime for single-user native mode.
- A Questrade account, personal API application/refresh token, and real-time market-data package.
- A modern Chromium, Firefox, or Safari browser.

Questrade states that using its Level 1 streaming service can freeze market data in another IQ platform session. Northstar shows this warning during onboarding.

## Start Northstar

### Single-user Windows mode (no Docker)

For one trusted household user, run:

```powershell
.\start-local.ps1
```

If PowerShell says script execution is disabled, double-click `start-local.cmd` instead. It bypasses the policy only for that one launcher process and does not change Windows-wide security settings.

This stores the encrypted vault and all local history in `data\` as a SQLite database. It binds only to `127.0.0.1`; no cloud service or database server is started. Keep regular backups of the `data\` folder and do not share it, as deleting it also deletes the encrypted token vault.

### Docker mode

Windows PowerShell:

```powershell
.\start.ps1
```

macOS/Linux:

```sh
chmod +x start.sh
./start.sh
```

Or run Compose directly:

```sh
docker compose up -d --build
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787). The database is not published to the host and the application port is bound only to loopback.

## First-run workflow

1. Read and accept the local risk disclosure.
2. Create a vault passphrase of at least 12 characters. Northstar cannot recover it.
3. Paste a Questrade personal refresh token. Northstar validates it before encrypting the rotated replacement.
4. Search and select up to 20 TSX stocks or ETFs.
5. Optionally enter a local account value and risk budget for share-sizing research.
6. Allow browser notifications if desired.

The vault locks whenever the application restarts. Unlocking derives the encryption key in memory; the passphrase is never stored. Replace an expired or revoked Questrade token from Settings.

## Strategy behaviour

Entries are evaluated only on closed five-minute candles during regular TSX hours in `America/Toronto`. Delayed, halted, stale, closed-market, invalid-spread, and insufficient-warmup data cannot produce a BUY. A setup needs at least 80 points from:

- Price above session VWAP: 20.
- Rising EMA 9 above rising EMA 20: 20.
- RSI 14 between 52 and 70: 15.
- Close above the previous three-bar high: 20.
- Volume at least 1.5× the rolling 20-bar median: 15.
- Bid/ask spread at or below 0.15%: 10.

`SELL` means exit a manually recorded long position; it never means open a short. Exit reasons are stop reached, target reached, VWAP lost, bearish EMA crossover, or the 15:50 end-of-day cutoff.

The setup score is rule confluence—not a probability. Replay output is research data and is not presented as an expected return.

## Development

Backend:

```powershell
cd backend
python -m pip install -r requirements-dev.txt
pytest -q
uvicorn main:app --host 127.0.0.1 --port 8787
```

Frontend:

```powershell
cd frontend
npm ci
npm run lint
npm run build
npm run dev
```

The Vite development server binds to `127.0.0.1` and proxies API/WebSocket traffic to FastAPI.

## Operations

```sh
docker compose ps
docker compose logs -f app
docker compose stop
docker compose down
```

Do not use `docker compose down -v` unless you intentionally want to delete the encrypted vault, local settings, candles, advisories, journal, and database.

No real Questrade token belongs in source control, fixtures, screenshots, bug reports, or logs. See [SECURITY.md](SECURITY.md).
