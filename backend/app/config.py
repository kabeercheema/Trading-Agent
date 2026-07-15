from pathlib import Path
import os


class Settings:
    app_name = "Northstar TSX Advisor"
    app_version = "0.1.0"
    database_url = os.getenv(
        "DATABASE_URL", "postgresql://advisor:advisor@database:5432/advisor"
    )
    storage_backend = os.getenv("STORAGE_BACKEND", "postgres")
    sqlite_path = Path(os.getenv("SQLITE_PATH", "/data/northstar.db"))
    vault_path = Path(os.getenv("VAULT_PATH", "/data/questrade-vault.json"))
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8787"))
    questrade_token_url = "https://login.questrade.com/oauth2/token"
    max_watchlist_symbols = 20
    stale_quote_seconds = 10


settings = Settings()
